import datetime
from abc import abstractmethod
from collections.abc import Iterable

from ffun.core import logging
from ffun.domain.entities import AbsoluteUrl, EntryExternalId, UnknownUrl
from ffun.domain.urls import adjust_external_url
from ffun.extractors import html
from ffun.extractors.entities import (
    DataPiece,
    EntryBodyPiece,
    EntryPublishedAtPiece,
    EntryTitlePiece,
    HtmlPiece,
    XPath,
)
from ffun.extractors.rules.base import HtmlRule

logger = logging.get_module_logger()


class EntryFieldRule(HtmlRule):
    """Resolve the entry URL before extracting its field."""

    url_xpath: XPath | None = None

    def transform(self, piece: HtmlPiece) -> Iterable[DataPiece]:
        url = self.entry_url(piece)
        if url is None:
            return ()

        field = self.extract_field(piece, url)
        return (field,) if field is not None else ()

    def entry_url(self, piece: HtmlPiece) -> AbsoluteUrl | None:
        if self.url_xpath is None:
            return piece.url

        href = html.first_text(piece.element, self.url_xpath)
        if href is None:
            return None

        return adjust_external_url(UnknownUrl(href), piece.base_url)

    @abstractmethod
    def extract_field(self, piece: HtmlPiece, url: AbsoluteUrl) -> DataPiece | None:
        """Return the selected field for the resolved entry URL when available."""


class ExtractEntryTitle(EntryFieldRule):
    def extract_field(self, piece: HtmlPiece, url: AbsoluteUrl) -> EntryTitlePiece | None:
        title = html.first_text(piece.element, self.xpath)
        if title is None:
            return None
        return EntryTitlePiece(
            external_id=EntryExternalId(url),
            external_url=url,
            title=title,
            tags=self.output_tags,
            remaining_loads=piece.remaining_loads,
        )


class ExtractEntryBody(EntryFieldRule):
    def extract_field(self, piece: HtmlPiece, url: AbsoluteUrl) -> EntryBodyPiece | None:
        body = html.first_body(piece.element, self.xpath)
        if body is None:
            return None
        return EntryBodyPiece(
            external_id=EntryExternalId(url),
            external_url=url,
            body=body,
            tags=self.output_tags,
            remaining_loads=piece.remaining_loads,
        )


class ExtractEntryPublishedAt(EntryFieldRule):
    def extract_field(self, piece: HtmlPiece, url: AbsoluteUrl) -> EntryPublishedAtPiece | None:
        value = html.first_text(piece.element, self.xpath)
        if value is None:
            return None

        try:
            timestamp = datetime.datetime.fromisoformat(value)
        except ValueError:
            logger.warning("invalid_entry_publication_time", entry_url=url, published_at=value)
            return None

        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=datetime.timezone.utc)
        return EntryPublishedAtPiece(
            external_id=EntryExternalId(url),
            external_url=url,
            published_at=timestamp,
            tags=self.output_tags,
            remaining_loads=piece.remaining_loads,
        )
