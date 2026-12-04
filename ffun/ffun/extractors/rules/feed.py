import datetime
import io
import time
from abc import abstractmethod
from collections.abc import Iterable, Mapping
from itertools import chain
from typing import Literal, Protocol, cast

import feedparser
from feedparser.sanitizer import _HTMLSanitizer

from ffun.core import logging, utils
from ffun.domain import urls
from ffun.domain.entities import AbsoluteUrl, EntryExternalId, UnknownUrl
from ffun.extractors import errors
from ffun.extractors.builder import FeedBuilder
from ffun.extractors.entities import (
    ContentPiece,
    DataPiece,
    EntryBodyPiece,
    EntryExternalTagsPiece,
    EntryOrderPiece,
    EntryPublishedAtPiece,
    EntryReferencesPiece,
    EntryTitlePiece,
    ExtractionTag,
    FeedChannelPiece,
    FeedDescriptionPiece,
    FeedEntryPiece,
    FeedSiteUrlPiece,
    FeedTitlePiece,
)
from ffun.extractors.rules.assembly import AddToFeed
from ffun.extractors.rules.base import ExtractionRule, TransformRule
from ffun.library.entities import Reference, ReferenceKind

logger = logging.get_module_logger()

# The frontend sanitizes iframe embeds. Keep feedparser's filtering of attributes and other elements.
_HTMLSanitizer.acceptable_elements.add("iframe")  # type: ignore[misc]


class _Channel(Protocol):
    feed: Mapping[str, object]
    entries: list[Mapping[str, object]]


def _parse_channel(piece: ContentPiece) -> _Channel:
    content = piece.content
    encoding = piece.encoding
    if isinstance(content, str):
        content = content.encode("utf-8")
        encoding = None

    # A stream ensures feedparser never interprets the content as a URL or path.
    stream = io.BytesIO(content)
    if encoding is None:
        return cast(_Channel, feedparser.parse(stream))
    headers = {"content-type": f"application/xml; charset={encoding}"}
    return cast(_Channel, feedparser.parse(stream, response_headers=headers))


class ParseFeed(TransformRule):
    """Decode an RSS or Atom document, accepting recoverable feeds with entries."""

    input_type = ContentPiece

    async def apply(self, piece: DataPiece, feed: FeedBuilder) -> Iterable[DataPiece]:
        assert isinstance(piece, ContentPiece)
        return (self.parse_content(piece),)

    def parse_content(self, piece: ContentPiece) -> FeedChannelPiece:
        """Decode the document while keeping the channel and entries available to later rules."""
        try:
            channel = _parse_channel(piece)
            version = cast(str, getattr(channel, "version", ""))
            if version != "" or channel.entries:
                return FeedChannelPiece(
                    url=piece.url,
                    metadata=channel.feed,
                    entries=channel.entries,
                    tags=self.output_tags,
                    remaining_loads=piece.remaining_loads,
                )
        except Exception as error:
            logger.exception("error_while_parsing_feed", url=piece.url)
            raise errors.InvalidFeed(url=piece.url) from error

        raise errors.InvalidFeed(url=piece.url)


def _mappings(raw: object) -> Iterable[Mapping[str, object]]:
    if not isinstance(raw, list):
        return ()
    return (cast(Mapping[str, object], item) for item in cast(list[object], raw) if isinstance(item, Mapping))


class ChannelFieldRule(TransformRule):
    input_type = FeedChannelPiece

    async def apply(self, piece: DataPiece, feed: FeedBuilder) -> Iterable[DataPiece]:
        assert isinstance(piece, FeedChannelPiece)
        field = self.extract_field(piece)
        return (field,) if field is not None else ()

    @abstractmethod
    def extract_field(self, piece: FeedChannelPiece) -> DataPiece | None:
        """Extract one field from the channel when the data is usable."""


class ExtractFeedTitle(ChannelFieldRule):
    def extract_field(self, piece: FeedChannelPiece) -> FeedTitlePiece | None:
        title = piece.metadata.get("title")
        if not isinstance(title, str):
            return None
        return FeedTitlePiece(title=title, tags=self.output_tags, remaining_loads=piece.remaining_loads)


class ExtractFeedDescription(ChannelFieldRule):
    def extract_field(self, piece: FeedChannelPiece) -> FeedDescriptionPiece | None:
        description = piece.metadata.get("description")
        if not isinstance(description, str):
            return None
        return FeedDescriptionPiece(
            description=description, tags=self.output_tags, remaining_loads=piece.remaining_loads
        )


def _normalize_site_url(raw_url: object, feed_url: AbsoluteUrl) -> AbsoluteUrl | None:
    if not isinstance(raw_url, str):
        return None

    url = urls.adjust_external_url(UnknownUrl(raw_url), feed_url)
    if url is None:
        return None

    parsed_url = urls.construct_f_url(url)
    if parsed_url is None or not parsed_url.host or urls.url_to_uid(url) == urls.url_to_uid(feed_url):
        return None

    return url


def _is_site_link(link: Mapping[str, object]) -> bool:
    media_type = link.get("type")
    return link.get("rel") in (None, "", "alternate") and (
        not isinstance(media_type, str) or media_type in ("", "text/html", "application/xhtml+xml")
    )


class ExtractFeedSiteUrl(ChannelFieldRule):
    def extract_field(self, piece: FeedChannelPiece) -> FeedSiteUrlPiece | None:
        site_url = _normalize_site_url(piece.metadata.get("link"), piece.url)
        if site_url is None:
            site_url = next(
                (
                    candidate
                    for link in _mappings(piece.metadata.get("links"))
                    if _is_site_link(link)
                    and (candidate := _normalize_site_url(link.get("href"), piece.url)) is not None
                ),
                None,
            )
        if site_url is None:
            return None
        return FeedSiteUrlPiece(site_url=site_url, tags=self.output_tags, remaining_loads=piece.remaining_loads)


class SelectFeedEntries(TransformRule):
    """Route entries with usable links to the entry field rules."""

    input_type = FeedChannelPiece

    async def apply(self, piece: DataPiece, feed: FeedBuilder) -> Iterable[DataPiece]:
        assert isinstance(piece, FeedChannelPiece)
        return (entry for raw_entry in piece.entries if (entry := self.select_entry(piece, raw_entry)) is not None)

    def select_entry(self, piece: FeedChannelPiece, data: Mapping[str, object]) -> FeedEntryPiece | None:
        link = data.get("link")
        if link is None:
            logger.warning("feed_does_not_has_link_field", original_url=piece.url)
            return None

        try:
            url = urls.adjust_external_url(UnknownUrl(link), piece.url) if isinstance(link, str) else None
            if not isinstance(link, str) or url is None:
                logger.warning("can_not_extract_external_url_from_feed_entry", entry=data, original_url=piece.url)
                return None

            # Many feeds use distinct GUIDs or Atom IDs for items that share a URL.
            # TODO: Consider using the declared ID as the primary external_id when present.
            # First verify compatibility with stored IDs, uniqueness constraints, and cross-feed deduplication.
            return FeedEntryPiece(
                external_id=EntryExternalId(link),
                external_url=url,
                document_url=piece.url,
                data=data,
                tags=self.output_tags,
                remaining_loads=piece.remaining_loads,
            )
        except Exception:
            logger.exception("error_while_parsing_feed_entry", entry=data, original_url=piece.url)
            return None


class FeedEntryFieldRule(TransformRule):
    input_type = FeedEntryPiece

    async def apply(self, piece: DataPiece, feed: FeedBuilder) -> Iterable[DataPiece]:
        assert isinstance(piece, FeedEntryPiece)
        try:
            field = self.extract_field(piece)
        except Exception as error:
            logger.exception("error_while_parsing_feed_entry", entry=piece.data, original_url=piece.document_url)
            raise errors.SkipPiece() from error
        return (field,) if field is not None else ()

    @abstractmethod
    def extract_field(self, piece: FeedEntryPiece) -> DataPiece | None:
        """Extract one field from an entry when the data is usable."""


class OrderFeedEntry(FeedEntryFieldRule):
    def extract_field(self, piece: FeedEntryPiece) -> EntryOrderPiece:
        return EntryOrderPiece(
            external_id=piece.external_id, tags=self.output_tags, remaining_loads=piece.remaining_loads
        )


class ExtractEntryTitle(FeedEntryFieldRule):
    def extract_field(self, piece: FeedEntryPiece) -> EntryTitlePiece:
        return EntryTitlePiece(
            external_id=piece.external_id,
            external_url=piece.external_url,
            title=cast(str, piece.data.get("title", "")),
            tags=self.output_tags,
            remaining_loads=piece.remaining_loads,
        )


def _list_field(data: Mapping[str, object], field: str) -> list[object]:
    items = data.get(field)
    if items is None:
        return []
    if not isinstance(items, list):
        raise errors.InvalidFeedEntryField(field=field)
    return cast(list[object], items)


def _entry_items(data: Mapping[str, object], field: str) -> Iterable[Mapping[str, object]]:
    for item in _list_field(data, field):
        if not isinstance(item, Mapping):
            raise errors.InvalidFeedEntryField(field=field)
        yield cast(Mapping[str, object], item)


def _body_candidates(data: Mapping[str, object]) -> Iterable[str]:
    if data.get("content") is not None:
        values = [content.get("value") for content in _entry_items(data, "content")]
        if values == [None]:
            values = []
        elif not values or not all(isinstance(value, str) for value in values):
            raise errors.InvalidFeedEntryField(field="content")
        yield from cast(list[str], values)
    description = data.get("description")
    if description is None:
        return
    if not isinstance(description, str):
        raise errors.InvalidFeedEntryField(field="description")
    yield description


class ExtractEntryBody(FeedEntryFieldRule):
    def extract_field(self, piece: FeedEntryPiece) -> EntryBodyPiece | None:
        # max keeps the first candidate on ties, so full content wins over the description.
        body = max(_body_candidates(piece.data), key=len, default=None)
        if body is None:
            return None
        return EntryBodyPiece(
            external_id=piece.external_id,
            external_url=piece.external_url,
            body=body,
            tags=self.output_tags,
            remaining_loads=piece.remaining_loads,
        )


def _parse_publication_time(raw: object) -> datetime.datetime | None:
    if raw is None:
        return None
    try:
        # Match the legacy parser's local-time conversion before marking the value UTC.
        parsed = datetime.datetime.fromtimestamp(time.mktime(cast(time.struct_time, raw)))
    except ValueError:
        return None
    return parsed.replace(tzinfo=datetime.UTC)


class ExtractEntryPublishedAt(FeedEntryFieldRule):
    def extract_field(self, piece: FeedEntryPiece) -> EntryPublishedAtPiece:
        parsed = piece.data.get("published_parsed")
        if parsed is None and "updated_parsed" in piece.data:
            parsed = piece.data["updated_parsed"]
        published_at = _parse_publication_time(parsed)
        if published_at is None and parsed is not None:
            logger.warning("wrong_published_at_value", value=str(parsed), entry_url=piece.external_url)
        return EntryPublishedAtPiece(
            external_id=piece.external_id,
            external_url=piece.external_url,
            published_at=published_at or utils.now(),
            tags=self.output_tags,
            remaining_loads=piece.remaining_loads,
        )


class ExtractEntryTags(FeedEntryFieldRule):
    def extract_field(self, piece: FeedEntryPiece) -> EntryExternalTagsPiece | None:
        tags: set[str] = set()
        for tag in cast(Iterable[Mapping[str, str]], piece.data.get("tags", ())):
            name = tag.get("label")
            if name is None:
                name = tag.get("term")
            if name is not None:
                tags.add(name)
        if not tags:
            return None
        return EntryExternalTagsPiece(
            external_id=piece.external_id,
            external_url=piece.external_url,
            external_tags=tags,
            tags=self.output_tags,
            remaining_loads=piece.remaining_loads,
        )


_MIME_TYPES = {
    "application/x-shockwave-flash": ReferenceKind.video,
    "application/xhtml+xml": ReferenceKind.page,
    "text/html": ReferenceKind.page,
}
_MIME_FAMILIES = {
    "application": ReferenceKind.document,
    "audio": ReferenceKind.audio,
    "image": ReferenceKind.image,
    "text": ReferenceKind.document,
    "video": ReferenceKind.video,
}


def _mime_kind(media_type: object, default: ReferenceKind = ReferenceKind.unknown) -> ReferenceKind:
    if media_type is None:
        return default

    normalized = cast(str, media_type).split(";", 1)[0].strip().lower()
    if normalized in _MIME_TYPES:
        return _MIME_TYPES[normalized]
    family, slash, _ = normalized.partition("/")
    return _MIME_FAMILIES.get(family, default) if slash else default


def _reference(piece: FeedEntryPiece, raw_url: object, kind: ReferenceKind, **metadata: object) -> Reference | None:
    if not isinstance(raw_url, str):
        return None
    try:
        url = urls.adjust_external_url(UnknownUrl(raw_url), piece.document_url)
        if url is None:
            return None
        for field in ("width", "height", "size"):
            value = metadata.get(field)
            if value is not None:
                metadata[field] = int(cast(str | int, value))
        seconds = metadata.get("duration")
        if seconds is not None:
            metadata["duration"] = datetime.timedelta(seconds=float(cast(str | float, seconds)))
        data: dict[str, object] = {"url": url, "kind": kind, **metadata}
        return Reference.model_validate(data)
    except Exception:
        # A malformed reference is optional and cannot prevent the entry from being built.
        return None


class FeedEntryReferencesRule(FeedEntryFieldRule):
    def extract_field(self, piece: FeedEntryPiece) -> EntryReferencesPiece | None:
        references = [reference for reference in self.extract_references(piece) if reference is not None]
        if not references:
            return None
        return EntryReferencesPiece(
            external_id=piece.external_id,
            external_url=piece.external_url,
            references=references,
            tags=self.output_tags,
            remaining_loads=piece.remaining_loads,
        )

    @abstractmethod
    def extract_references(self, piece: FeedEntryPiece) -> Iterable[Reference | None]:
        """Extract the reference candidates from one source within the entry."""


def _link_kind(link: Mapping[str, object]) -> ReferenceKind:
    rel = link.get("rel")
    if rel == "replies":
        return ReferenceKind.comments
    kind = _mime_kind(link.get("type"))
    if kind == ReferenceKind.unknown and rel in {"alternate", "related", "via"}:
        return ReferenceKind.page
    return kind


class ExtractEntryLinks(FeedEntryReferencesRule):
    def extract_references(self, piece: FeedEntryPiece) -> Iterable[Reference | None]:
        return (
            _reference(piece, link.get("href"), _link_kind(link), title=link.get("title"), mime_type=link.get("type"))
            for link in _entry_items(piece.data, "links")
        )


class ExtractEntryEnclosures(FeedEntryReferencesRule):
    def extract_references(self, piece: FeedEntryPiece) -> Iterable[Reference | None]:
        return (
            _reference(
                piece,
                enclosure.get("href"),
                _mime_kind(enclosure.get("type")),
                title=enclosure.get("title"),
                mime_type=enclosure.get("type"),
                size=enclosure.get("length"),
            )
            for enclosure in _entry_items(piece.data, "enclosures")
        )


class ExtractEntryMedia(FeedEntryReferencesRule):
    field: Literal["media_content", "media_thumbnail"]
    default_kind: ReferenceKind = ReferenceKind.unknown

    def extract_references(self, piece: FeedEntryPiece) -> Iterable[Reference | None]:
        return (
            _reference(
                piece,
                media.get("url"),
                _mime_kind(media.get("type"), self.default_kind),
                title=media.get("title"),
                mime_type=media.get("type"),
                width=media.get("width"),
                height=media.get("height"),
                duration=media.get("duration"),
                size=media.get("filesize", media.get("file_size")),
            )
            for media in _entry_items(piece.data, self.field)
        )


class ExtractEntryComments(FeedEntryReferencesRule):
    def extract_references(self, piece: FeedEntryPiece) -> Iterable[Reference | None]:
        return (_reference(piece, piece.data.get("comments"), ReferenceKind.comments, title="Comments"),)


class ExtractEntryAuthors(FeedEntryReferencesRule):
    def extract_references(self, piece: FeedEntryPiece) -> Iterable[Reference | None]:
        author = piece.data.get("author_detail")
        contributors = _mappings(_list_field(piece.data, "contributors"))
        if isinstance(author, Mapping):
            contributors = chain((cast(Mapping[str, object], author),), contributors)
        return (
            _reference(piece, person.get("href"), ReferenceKind.author, title=person.get("name"))
            for person in contributors
        )


def channel_rules() -> tuple[ExtractionRule, ...]:
    """Return the standard rules for assembling an already parsed channel."""
    tags: frozenset[ExtractionTag] = frozenset()
    return (
        ExtractFeedTitle(output_tags=tags),
        ExtractFeedDescription(output_tags=tags),
        ExtractFeedSiteUrl(output_tags=tags),
        SelectFeedEntries(output_tags=tags),
        OrderFeedEntry(output_tags=tags),
        ExtractEntryTitle(output_tags=tags),
        ExtractEntryBody(output_tags=tags),
        ExtractEntryPublishedAt(output_tags=tags),
        ExtractEntryTags(output_tags=tags),
        ExtractEntryLinks(output_tags=tags),
        ExtractEntryEnclosures(output_tags=tags),
        ExtractEntryMedia(output_tags=tags, field="media_content"),
        ExtractEntryMedia(output_tags=tags, field="media_thumbnail", default_kind=ReferenceKind.image),
        ExtractEntryComments(output_tags=tags),
        ExtractEntryAuthors(output_tags=tags),
        AddToFeed(),
    )
