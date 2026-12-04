from collections.abc import Mapping
from typing import Annotated, NewType

import pydantic

from ffun.core.entities import BaseEntity
from ffun.domain.entities import AbsoluteUrl, EntryExternalId
from ffun.extractors.html import HtmlElement
from ffun.library.entities import Reference

ExtractionTag = NewType("ExtractionTag", str)
LoadBudget = NewType("LoadBudget", int)
PieceLimit = NewType("PieceLimit", int)
XPath = NewType("XPath", str)
_FeedMapping = Mapping[str, object]


class DataPiece(BaseEntity):
    """Data routed by extraction tags with a budget for subsequent URL loads."""

    tags: frozenset[ExtractionTag] = frozenset()
    remaining_loads: LoadBudget = pydantic.Field(default=LoadBudget(0), ge=0)


class UrlPiece(DataPiece):
    url: AbsoluteUrl


class ContentPiece(DataPiece):
    # In Markdown, "    print('hi')\n" is an indented code block.
    # Stripping the leading spaces turns it into a paragraph.
    model_config = pydantic.ConfigDict(str_strip_whitespace=False)

    url: AbsoluteUrl
    content: bytes | str
    encoding: str | None = None


class HtmlPiece(DataPiece):
    model_config = pydantic.ConfigDict(arbitrary_types_allowed=True)

    url: AbsoluteUrl
    base_url: AbsoluteUrl
    element: HtmlElement


class FeedChannelPiece(DataPiece):
    """The decoded feed and its entries at the document URL."""

    url: AbsoluteUrl
    # Keep feedparser's mappings intact so virtual keys such as enclosures still work.
    metadata: pydantic.InstanceOf[_FeedMapping]
    entries: list[pydantic.InstanceOf[_FeedMapping]]


class _EntryPiece(DataPiece):
    external_id: EntryExternalId
    # Keep the resolved URL intact until the builder filters self-references.
    external_url: Annotated[AbsoluteUrl, pydantic.StringConstraints(strip_whitespace=False)]


class FeedEntryPiece(_EntryPiece):
    """One raw entry with its resolved URL and original link."""

    document_url: AbsoluteUrl
    data: pydantic.InstanceOf[_FeedMapping]


class FeedTitlePiece(DataPiece):
    title: str


class FeedDescriptionPiece(DataPiece):
    description: str


class FeedSiteUrlPiece(DataPiece):
    site_url: AbsoluteUrl


class EntryOrderPiece(DataPiece):
    """Record an entry's place in the order of the source document."""

    external_id: EntryExternalId


class EntryTitlePiece(_EntryPiece):
    title: str


class EntryBodyPiece(_EntryPiece):
    body: str


class EntryPublishedAtPiece(_EntryPiece):
    published_at: pydantic.AwareDatetime


class EntryExternalTagsPiece(_EntryPiece):
    external_tags: set[str]


class EntryReferencesPiece(_EntryPiece):
    references: list[Reference]
