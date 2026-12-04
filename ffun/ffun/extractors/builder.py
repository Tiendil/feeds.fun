import datetime
from collections.abc import Iterable
from itertools import chain

from ffun.core import logging
from ffun.core.utils import zero_timestamp
from ffun.domain.entities import AbsoluteUrl, EntryExternalId, FeedUrl, ResourceUrl, SourceUid
from ffun.domain.urls import url_to_source_uid, url_to_uid
from ffun.extractors import errors
from ffun.integrations.domain import get_integration
from ffun.library.domain import merge_references_list
from ffun.library.entities import Reference
from ffun.parsers.entities import EntryInfo, FeedInfo

logger = logging.get_module_logger()


class EntryBuilder:
    """Assemble an entry and apply its source integration."""

    __slots__ = (
        "_external_id",
        "external_url",
        "_source",
        "_title",
        "_body",
        "_published_at",
        "_external_tags",
        "_references",
    )

    def __init__(
        self, external_id: EntryExternalId, *, external_url: AbsoluteUrl, source: SourceUid | None = None
    ) -> None:
        self._external_id = external_id
        self.external_url = external_url
        self._source = source
        self._title: str | None = None
        self._body: str | None = None
        self._published_at: datetime.datetime | None = None
        self._external_tags: set[str] = set()
        self._references: list[Reference] = []

    @property
    def published_at(self) -> datetime.datetime | None:
        return self._published_at

    def add_title(self, title: str) -> None:
        if self._title is None:
            self._title = title

    def add_body(self, body: str) -> None:
        if self._body is None:
            self._body = body

    def add_published_at(self, published_at: datetime.datetime) -> None:
        if self._published_at is not None:
            return
        if published_at.utcoffset() is None:
            raise errors.InvalidEntryPublicationTime(message="Entry publication time must include a timezone")
        self._published_at = published_at

    def add_external_tags(self, tags: Iterable[str]) -> None:
        self._external_tags.update(tags)

    def add_references(self, references: Iterable[Reference]) -> None:
        self._references.extend(references)

    def build(self) -> EntryInfo | None:
        if self._title is None:
            return None

        entry = EntryInfo(
            title=self._title,
            body=self._body or "",
            external_id=self._external_id,
            external_url=self.external_url,
            external_tags=self._external_tags,
            published_at=self._published_at or zero_timestamp(),
            references=merge_references_list(ref for ref in self._references if ref.url != self.external_url),
        )
        integration = get_integration(self._source) if self._source is not None else None
        if integration is None:
            return entry
        return integration.plugin_instance.postprocess_entry(entry)


class FeedBuilder:
    """Collect feed fields and assemble one entry per external ID."""

    __slots__ = ("url", "_source", "_title", "_description", "_site_url", "_entries", "_feed_entry_order")

    def __init__(self, url: ResourceUrl, *, source: SourceUid | None = None) -> None:
        self.url = url
        self._source = url_to_source_uid(url) if source is None else source
        self._title: str | None = None
        self._description: str | None = None
        self._site_url: AbsoluteUrl | None = None
        self._entries: dict[EntryExternalId, EntryBuilder] = {}
        self._feed_entry_order: dict[EntryExternalId, None] = {}

    def add_title(self, title: str) -> None:
        if self._title is None:
            self._title = title

    def add_description(self, description: str) -> None:
        if self._description is None:
            self._description = description

    def add_site_url(self, site_url: AbsoluteUrl) -> None:
        if self._site_url is None:
            self._site_url = site_url

    def record_feed_entry(self, external_id: EntryExternalId) -> None:
        """Keep the document order of successfully extracted feed entries."""
        self._feed_entry_order[EntryExternalId(external_id.strip())] = None

    def get_or_create(self, external_id: EntryExternalId, *, external_url: AbsoluteUrl) -> EntryBuilder:
        """Return the builder for this ID, keeping the first destination URL."""
        external_id = EntryExternalId(external_id.strip())
        entry = self._entries.get(external_id)
        if entry is None:
            entry = EntryBuilder(external_id, external_url=external_url, source=self._source)
            self._entries[external_id] = entry
        return entry

    def build(self) -> FeedInfo:  # noqa: CCR001
        def publication_order(entry: EntryBuilder) -> tuple[bool, datetime.datetime]:
            published_at = entry.published_at
            return published_at is not None, published_at or zero_timestamp()

        feed_entries = (self._entries[key] for key in self._feed_entry_order if key in self._entries)
        other_entries = sorted(
            (entry for key, entry in self._entries.items() if key not in self._feed_entry_order),
            key=publication_order,
            reverse=True,
        )

        entries: list[EntryInfo] = []
        for builder in chain(feed_entries, other_entries):
            try:
                entry = builder.build()
            except Exception:
                logger.warning(
                    "error_while_building_feed_entry",
                    entry_url=builder.external_url,
                    source=self._source,
                    exc_info=True,
                )
                continue
            if entry is not None:
                entries.append(entry)

        return FeedInfo(
            url=FeedUrl(self.url),
            uid=url_to_uid(self.url),
            title=self._title or "",
            description=self._description or "",
            site_url=self._site_url,
            entries=entries,
        )
