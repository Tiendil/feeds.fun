import datetime
import io
from collections.abc import Mapping
from types import SimpleNamespace
from typing import Literal

import pytest
from pydantic import ValidationError
from pytest_mock import MockerFixture

from ffun.core import utils
from ffun.core.tests.helpers import assert_logs, capture_logs
from ffun.domain.entities import AbsoluteUrl, EntryExternalId, ResourceUrl, SourceUid, UnknownUrl
from ffun.domain.urls import adjust_external_url, str_to_resource_url
from ffun.extractors.domain import Extractor, FeedBuilder, extract_feed
from ffun.extractors.entities import (
    ContentPiece,
    EntryBodyPiece,
    EntryExternalTagsPiece,
    EntryOrderPiece,
    EntryPublishedAtPiece,
    EntryReferencesPiece,
    EntryTitlePiece,
    FeedChannelPiece,
    FeedDescriptionPiece,
    FeedEntryPiece,
    FeedSiteUrlPiece,
    FeedTitlePiece,
    LoadBudget,
    UrlPiece,
)
from ffun.extractors.errors import InvalidFeed, InvalidFeedEntryField, SkipPiece
from ffun.extractors.rules import feed as feed_rules
from ffun.extractors.rules.assembly import AddToFeed
from ffun.extractors.tests import make
from ffun.integrations.tests.helpers import FakeIntegration
from ffun.library.entities import Reference, ReferenceKind
from ffun.parsers.entities import EntryInfo, FeedInfo
from ffun.parsers.tests.helpers import feeds_fixtures_directory, feeds_fixtures_names


@pytest.fixture()
def feed_url() -> ResourceUrl:
    return str_to_resource_url("https://example.com/feed/")


@pytest.fixture()
def channel_piece(feed_url: ResourceUrl) -> FeedChannelPiece:
    return FeedChannelPiece(
        url=feed_url, metadata={}, entries=[], tags=make.tags("channel"), remaining_loads=LoadBudget(2)
    )


@pytest.fixture()
def entry_piece(feed_url: ResourceUrl) -> FeedEntryPiece:
    return FeedEntryPiece(
        external_url=AbsoluteUrl("https://example.com/news"),
        document_url=feed_url,
        external_id=EntryExternalId("/news"),
        data={},
        tags=make.tags("entry"),
        remaining_loads=LoadBudget(2),
    )


class TestParseChannel:
    @pytest.mark.parametrize("as_bytes", [True, False])
    def test_passes_a_byte_stream_to_feedparser(
        self, mocker: MockerFixture, feed_url: ResourceUrl, as_bytes: bool
    ) -> None:
        markup = "<rss />"
        metadata = {"title": "Title"}
        entries = [{"link": "/news"}]

        def parse_stream(stream: io.BytesIO) -> SimpleNamespace:
            assert isinstance(stream, io.BytesIO)
            assert stream.read() == markup.encode()
            return SimpleNamespace(feed=metadata, entries=entries)

        parse = mocker.patch("feedparser.parse", side_effect=parse_stream)
        piece = ContentPiece(url=feed_url, content=markup.encode() if as_bytes else markup)

        result = feed_rules._parse_channel(piece)

        assert result.feed == metadata
        assert result.entries == entries
        parse.assert_called_once()

    def test_honors_the_encoding_of_bytes(self, feed_url: ResourceUrl) -> None:
        piece = ContentPiece(
            url=feed_url,
            content="<rss version='2.0'><channel><title>Новость</title></channel></rss>".encode("windows-1251"),
            encoding="windows-1251",
        )

        assert feed_rules._parse_channel(piece).feed["title"] == "Новость"


class TestParseFeed:
    def test_matches__requires_content_with_the_configured_tags(self, feed_url: ResourceUrl) -> None:
        rule = feed_rules.ParseFeed(required_tags=make.tags("feed"), output_tags=frozenset())

        assert rule.matches(ContentPiece(url=feed_url, content="", tags=make.tags("feed", "loaded")))
        assert not rule.matches(ContentPiece(url=feed_url, content="", tags=make.tags("loaded")))
        assert not rule.matches(UrlPiece(url=feed_url, tags=make.tags("feed")))

    @pytest.mark.asyncio
    async def test_apply__routes_the_channel_and_preserves_the_load_budget(
        self, feed_builder: FeedBuilder, feed_url: ResourceUrl
    ) -> None:
        piece = ContentPiece(
            url=feed_url,
            content="<rss version='2.0'><channel><title>Title</title></channel></rss>",
            tags=make.tags("loaded"),
            remaining_loads=LoadBudget(2),
        )
        output_tags = make.tags("channel")
        rule = feed_rules.ParseFeed(output_tags=output_tags)

        (parsed,) = await rule.apply(piece, feed_builder)

        assert isinstance(parsed, FeedChannelPiece)
        assert parsed.url == feed_url
        assert parsed.tags == output_tags
        assert parsed.remaining_loads == LoadBudget(2)
        assert parsed.metadata["title"] == "Title"
        assert parsed.entries == []

    def test_parse_content__accepts_entries_when_feedparser_has_no_version(
        self, mocker: MockerFixture, feed_url: ResourceUrl
    ) -> None:
        metadata: dict[str, object] = {}
        entries = [{"link": "/news"}]
        mocker.patch("feedparser.parse", return_value=SimpleNamespace(feed=metadata, entries=entries))
        piece = ContentPiece(url=feed_url, content="<feed />")

        parsed = feed_rules.ParseFeed(output_tags=frozenset()).parse_content(piece)

        assert parsed.entries == entries

    def test_parse_content__rejects_a_channel_without_version_or_entries(
        self, mocker: MockerFixture, feed_url: ResourceUrl
    ) -> None:
        metadata: dict[str, object] = {}
        entries: list[Mapping[str, object]] = []
        mocker.patch("feedparser.parse", return_value=SimpleNamespace(feed=metadata, entries=entries, version=""))
        piece = ContentPiece(url=feed_url, content="<feed />")

        with pytest.raises(InvalidFeed):
            feed_rules.ParseFeed(output_tags=frozenset()).parse_content(piece)

    def test_parse_content__logs_and_translates_feedparser_errors(
        self, mocker: MockerFixture, feed_url: ResourceUrl
    ) -> None:
        mocker.patch("feedparser.parse", side_effect=ValueError("Invalid input"))
        piece = ContentPiece(url=feed_url, content="<feed />")

        with capture_logs() as logs, pytest.raises(InvalidFeed):
            feed_rules.ParseFeed(output_tags=frozenset()).parse_content(piece)

        assert_logs(
            logs,
            error_while_parsing_feed=1,
            error_while_parsing_feed_entry=0,
            can_not_extract_external_url_from_feed_entry=0,
        )


class TestNormalizeSiteUrl:
    @pytest.mark.parametrize(
        "raw_url", [None, 42, "http://", "mailto:test@example.com", "magnet:?xt=urn:btih:example"]
    )
    def test_rejects_invalid_or_hostless_urls(self, feed_url: ResourceUrl, raw_url: object) -> None:
        assert feed_rules._normalize_site_url(raw_url, feed_url) is None

    def test_rejects_a_url_with_the_same_feed_uid(self, feed_url: ResourceUrl) -> None:
        assert feed_rules._normalize_site_url("http://example.com/feed/", feed_url) is None

    @pytest.mark.parametrize(
        ("raw_url", "expected"),
        [
            ("/", "https://example.com/"),
            ("/feed", "https://example.com/feed"),
            ("https://another-example.com", "https://another-example.com"),
        ],
    )
    def test_returns_a_resolved_site_url(self, feed_url: ResourceUrl, raw_url: str, expected: str) -> None:
        assert feed_rules._normalize_site_url(raw_url, feed_url) == expected


class TestIsSiteLink:
    @pytest.mark.parametrize(
        ("link", "expected"),
        [
            ({}, True),
            ({"rel": None}, True),
            ({"rel": ""}, True),
            ({"rel": "alternate", "type": ""}, True),
            ({"rel": "alternate", "type": "text/html"}, True),
            ({"rel": "alternate", "type": "application/xhtml+xml"}, True),
            ({"rel": "alternate", "type": 42}, True),
            ({"rel": "alternate", "type": "application/rss+xml"}, False),
            ({"rel": "alternate", "type": "application/atom+xml"}, False),
            ({"rel": "self"}, False),
            ({"rel": "related"}, False),
            ({"rel": 1}, False),
        ],
    )
    def test_classifies_site_links_by_relationship_and_media_type(
        self, link: Mapping[str, object], expected: bool
    ) -> None:
        assert feed_rules._is_site_link(link) == expected


class TestMappings:
    @pytest.mark.parametrize("raw", [None, "links", {"href": "/page"}])
    def test_returns_no_items_for_a_non_list(self, raw: object) -> None:
        assert list(feed_rules._mappings(raw)) == []

    def test_selects_mapping_items_in_order(self) -> None:
        first = {"href": "/page"}
        second = {"href": "/other"}

        assert list(feed_rules._mappings([first, None, "invalid", second])) == [first, second]


class TestChannelFieldRule:
    @pytest.mark.asyncio
    async def test_apply__routes_the_extracted_field(
        self, feed_builder: FeedBuilder, channel_piece: FeedChannelPiece
    ) -> None:
        rule: feed_rules.ChannelFieldRule = feed_rules.ExtractFeedTitle(output_tags=make.tags("fields"))
        piece = channel_piece.replace(metadata={"title": "Title"})

        pieces = await rule.apply(piece, feed_builder)

        assert list(pieces) == [FeedTitlePiece(title="Title", tags=make.tags("fields"), remaining_loads=LoadBudget(2))]

    @pytest.mark.asyncio
    async def test_apply__emits_no_piece_for_an_absent_field(
        self, feed_builder: FeedBuilder, channel_piece: FeedChannelPiece
    ) -> None:
        rule: feed_rules.ChannelFieldRule = feed_rules.ExtractFeedTitle(output_tags=frozenset())

        assert list(await rule.apply(channel_piece, feed_builder)) == []


class TestExtractFeedTitle:
    def test_extract_field__returns_the_title(self, channel_piece: FeedChannelPiece) -> None:
        tags = make.tags("fields")
        rule = feed_rules.ExtractFeedTitle(output_tags=tags)
        piece = channel_piece.replace(metadata={"title": "Title"})

        assert rule.extract_field(piece) == FeedTitlePiece(title="Title", tags=tags, remaining_loads=LoadBudget(2))

    @pytest.mark.parametrize("metadata", [{}, {"title": None}, {"title": 42}])
    def test_extract_field__omits_a_missing_or_unusable_title(
        self, channel_piece: FeedChannelPiece, metadata: Mapping[str, object]
    ) -> None:
        rule = feed_rules.ExtractFeedTitle(output_tags=frozenset())

        assert rule.extract_field(channel_piece.replace(metadata=metadata)) is None


class TestExtractFeedDescription:
    def test_extract_field__returns_the_description(self, channel_piece: FeedChannelPiece) -> None:
        tags = make.tags("fields")
        rule = feed_rules.ExtractFeedDescription(output_tags=tags)
        piece = channel_piece.replace(metadata={"description": "Description"})

        assert rule.extract_field(piece) == FeedDescriptionPiece(
            description="Description", tags=tags, remaining_loads=LoadBudget(2)
        )

    @pytest.mark.parametrize("metadata", [{}, {"description": None}, {"description": 42}])
    def test_extract_field__omits_a_missing_or_unusable_description(
        self, channel_piece: FeedChannelPiece, metadata: Mapping[str, object]
    ) -> None:
        rule = feed_rules.ExtractFeedDescription(output_tags=frozenset())

        assert rule.extract_field(channel_piece.replace(metadata=metadata)) is None


class TestExtractFeedSiteUrl:
    def test_extract_field__prefers_the_primary_site_link(self, channel_piece: FeedChannelPiece) -> None:
        metadata = {"link": "https://example.com", "links": [{"href": "/alternate", "rel": "alternate"}]}

        rule = feed_rules.ExtractFeedSiteUrl(output_tags=make.tags("fields"))

        assert rule.extract_field(channel_piece.replace(metadata=metadata)) == FeedSiteUrlPiece(
            site_url=AbsoluteUrl("https://example.com"), tags=make.tags("fields"), remaining_loads=LoadBudget(2)
        )

    @pytest.mark.parametrize("primary_link", [None, "http://", "https://example.com/feed/", "mailto:test@example.com"])
    def test_extract_field__uses_the_first_valid_alternate_site_link(
        self, channel_piece: FeedChannelPiece, primary_link: str | None
    ) -> None:
        metadata = {
            "link": primary_link,
            "links": [
                "not-a-link",
                {"href": "/self", "rel": "self"},
                {"href": "/feed/", "rel": "alternate"},
                {"href": "/other-rss", "rel": "alternate", "type": "application/rss+xml"},
                {"href": "/", "rel": "alternate", "type": "text/html"},
                {"href": "/ignored", "rel": "alternate", "type": "application/xhtml+xml"},
            ],
        }

        rule = feed_rules.ExtractFeedSiteUrl(output_tags=frozenset())

        result = rule.extract_field(channel_piece.replace(metadata=metadata))

        assert result is not None
        assert result.site_url == "https://example.com/"

    @pytest.mark.parametrize(
        "metadata",
        [
            {},
            {"links": "not-a-list"},
            {"links": ["not-a-link"]},
            {"links": [{"href": "/feed/", "rel": "self"}, {"href": "/feed/", "rel": "alternate"}]},
        ],
    )
    def test_extract_field__returns_none_without_a_site_link(
        self, channel_piece: FeedChannelPiece, metadata: Mapping[str, object]
    ) -> None:
        rule = feed_rules.ExtractFeedSiteUrl(output_tags=frozenset())

        assert rule.extract_field(channel_piece.replace(metadata=metadata)) is None


class TestSelectFeedEntries:
    def test_select_entry__emits_entry_data_with_the_document_url_and_routing_values(
        self, channel_piece: FeedChannelPiece
    ) -> None:
        data = {"link": "/news", "title": "News", "id": "feed-supplied-id"}
        tags = make.tags("entries")
        rule = feed_rules.SelectFeedEntries(output_tags=tags)

        selected = rule.select_entry(channel_piece, data)

        assert selected == FeedEntryPiece(
            external_url=AbsoluteUrl("https://example.com/news"),
            document_url=channel_piece.url,
            external_id=EntryExternalId("/news"),
            data=data,
            tags=tags,
            remaining_loads=LoadBudget(2),
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("data", "event"),
        [
            ({}, "feed_does_not_has_link_field"),
            ({"link": 8}, "can_not_extract_external_url_from_feed_entry"),
            ({"link": "mailto:test@example.com"}, "can_not_extract_external_url_from_feed_entry"),
            (
                {"link": "https://www.iamexpat.dedie-linke-wins-historic-berlin-election-as-cdu-support-collapses"},
                "can_not_extract_external_url_from_feed_entry",
            ),
        ],
    )
    async def test_apply__skips_an_invalid_link_and_keeps_later_entries(
        self, channel_piece: FeedChannelPiece, feed_builder: FeedBuilder, data: Mapping[str, object], event: str
    ) -> None:
        piece = channel_piece.replace(entries=[data, {"link": "/valid"}])

        with capture_logs() as logs:
            (entry,) = await feed_rules.SelectFeedEntries(output_tags=frozenset()).apply(piece, feed_builder)

        assert isinstance(entry, FeedEntryPiece)
        assert entry.external_id == "/valid"
        assert_logs(
            logs,
            feed_does_not_has_link_field=int(event == "feed_does_not_has_link_field"),
            can_not_extract_external_url_from_feed_entry=int(event == "can_not_extract_external_url_from_feed_entry"),
            error_while_parsing_feed_entry=0,
        )

    @pytest.mark.asyncio
    async def test_apply__keeps_later_entries_when_url_resolution_raises(
        self, channel_piece: FeedChannelPiece, feed_builder: FeedBuilder, mocker: MockerFixture
    ) -> None:
        piece = channel_piece.replace(entries=[{"link": "/broken"}, {"link": "/valid"}])

        def resolve_url(raw_url: UnknownUrl, original_url: AbsoluteUrl) -> AbsoluteUrl | None:
            if raw_url == "/broken":
                raise RuntimeError("Unexpected entry URL error")
            return adjust_external_url(raw_url, original_url)

        mocker.patch("ffun.domain.urls.adjust_external_url", side_effect=resolve_url)

        with capture_logs() as logs:
            (entry,) = await feed_rules.SelectFeedEntries(output_tags=frozenset()).apply(piece, feed_builder)

        assert isinstance(entry, FeedEntryPiece)
        assert entry.external_id == "/valid"
        assert_logs(
            logs,
            error_while_parsing_feed_entry=1,
            can_not_extract_external_url_from_feed_entry=0,
            feed_does_not_has_link_field=0,
        )


class TestFeedEntryFieldRule:
    def test_matches__requires_entry_data_with_the_configured_tags(self, entry_piece: FeedEntryPiece) -> None:
        rule: feed_rules.FeedEntryFieldRule = feed_rules.ExtractEntryTitle(
            required_tags=make.tags("entry"), output_tags=frozenset()
        )

        assert rule.matches(entry_piece)
        assert not rule.matches(entry_piece.replace(tags=make.tags("other")))
        assert not rule.matches(UrlPiece(url=entry_piece.external_url, tags=make.tags("entry")))

    @pytest.mark.asyncio
    async def test_apply__routes_the_extracted_field(
        self, feed_builder: FeedBuilder, entry_piece: FeedEntryPiece
    ) -> None:
        tags = make.tags("fields")
        rule: feed_rules.FeedEntryFieldRule = feed_rules.ExtractEntryTitle(output_tags=tags)
        piece = entry_piece.replace(data={"title": "Title"})

        pieces = await rule.apply(piece, feed_builder)

        assert list(pieces) == [
            EntryTitlePiece(
                external_id=piece.external_id,
                external_url=piece.external_url,
                title="Title",
                tags=tags,
                remaining_loads=LoadBudget(2),
            )
        ]

    @pytest.mark.asyncio
    async def test_apply__emits_no_piece_for_an_absent_field(
        self, feed_builder: FeedBuilder, entry_piece: FeedEntryPiece
    ) -> None:
        rule: feed_rules.FeedEntryFieldRule = feed_rules.ExtractEntryBody(output_tags=frozenset())

        assert list(await rule.apply(entry_piece, feed_builder)) == []

    @pytest.mark.asyncio
    async def test_apply__logs_and_skips_invalid_feed_entry_fields(
        self, feed_builder: FeedBuilder, entry_piece: FeedEntryPiece
    ) -> None:
        rule: feed_rules.FeedEntryFieldRule = feed_rules.ExtractEntryBody(output_tags=frozenset())
        piece = entry_piece.replace(data={"description": 42})

        with capture_logs() as logs, pytest.raises(SkipPiece):
            await rule.apply(piece, feed_builder)

        assert_logs(logs, error_while_parsing_feed_entry=1)


class TestOrderFeedEntry:
    def test_extract_field__emits_the_order_marker_with_routing_values(self, entry_piece: FeedEntryPiece) -> None:
        tags = make.tags("fields")
        ordering = feed_rules.OrderFeedEntry(output_tags=tags)

        assert ordering.extract_field(entry_piece) == EntryOrderPiece(
            external_id=entry_piece.external_id, tags=tags, remaining_loads=LoadBudget(2)
        )


class TestExtractEntryTitle:
    @pytest.mark.parametrize(("data", "title"), [({"title": "Title"}, "Title"), ({}, "")])
    def test_extract_field__returns_the_title(
        self, entry_piece: FeedEntryPiece, data: Mapping[str, object], title: str
    ) -> None:
        tags = make.tags("fields")
        rule = feed_rules.ExtractEntryTitle(output_tags=tags)

        assert rule.extract_field(entry_piece.replace(data=data)) == EntryTitlePiece(
            external_id=entry_piece.external_id,
            external_url=entry_piece.external_url,
            title=title,
            tags=tags,
            remaining_loads=LoadBudget(2),
        )

    @pytest.mark.parametrize("title", [None, 42])
    def test_extract_field__rejects_a_supplied_invalid_title(self, entry_piece: FeedEntryPiece, title: object) -> None:
        rule = feed_rules.ExtractEntryTitle(output_tags=frozenset())

        with pytest.raises(ValidationError):
            rule.extract_field(entry_piece.replace(data={"title": title}))


class TestListField:
    @pytest.mark.parametrize("data", [{}, {"links": None}])
    def test_returns_empty_list_when_the_field_is_missing(self, data: Mapping[str, object]) -> None:
        assert feed_rules._list_field(data, "links") == []

    def test_returns_list_values(self) -> None:
        items = [{"href": "/article"}, {"href": "/related"}]

        assert feed_rules._list_field({"links": items}, "links") == items

    def test_rejects_a_non_list_value(self) -> None:
        with pytest.raises(InvalidFeedEntryField):
            feed_rules._list_field({"links": "invalid"}, "links")


class TestEntryItems:
    def test_yields_mappings_in_input_order(self) -> None:
        items = [{"href": "/one"}, {"href": "/two"}]

        assert list(feed_rules._entry_items({"links": items}, "links")) == items

    def test_rejects_a_non_mapping_item(self) -> None:
        with pytest.raises(InvalidFeedEntryField):
            list(feed_rules._entry_items({"links": [{"href": "/one"}, "invalid"]}, "links"))


class TestBodyCandidates:
    def test_yields_content_then_the_description(self) -> None:
        data = {"content": [{"value": "First"}, {"value": "Second"}], "description": "Description"}

        assert list(feed_rules._body_candidates(data)) == ["First", "Second", "Description"]

    @pytest.mark.parametrize(
        "data",
        [{"content": []}, {"content": "invalid"}, {"content": [{"value": 42}]}, {"description": 42}],
    )
    def test_rejects_malformed_content_or_description(self, data: Mapping[str, object]) -> None:
        with pytest.raises(InvalidFeedEntryField):
            list(feed_rules._body_candidates(data))


class TestParsePublicationTime:
    def test_returns_none_for_an_absent_date(self) -> None:
        assert feed_rules._parse_publication_time(None) is None

    def test_returns_none_for_an_out_of_range_date(self) -> None:
        assert feed_rules._parse_publication_time((10000, 1, 1, 0, 0, 0, 0, 1, 0)) is None

    @pytest.mark.parametrize("raw", ["invalid", (2023,)])
    def test_raises_for_a_malformed_time_tuple(self, raw: object) -> None:
        with pytest.raises(TypeError):
            feed_rules._parse_publication_time(raw)

    def test_normalizes_overflowing_seconds(self) -> None:
        raw = (2023, 7, 25, 17, 15, 60, 0, 0, -1)

        assert feed_rules._parse_publication_time(raw) == datetime.datetime(2023, 7, 25, 17, 16, tzinfo=datetime.UTC)

    def test_interprets_feedparser_values_as_utc(self) -> None:
        raw = (2023, 7, 25, 17, 15, 0, 0, 0, -1)

        assert feed_rules._parse_publication_time(raw) == datetime.datetime(2023, 7, 25, 17, 15, tzinfo=datetime.UTC)


class TestExtractEntryTags:
    def test_extract_field__prefers_labels_and_falls_back_to_terms(self, entry_piece: FeedEntryPiece) -> None:
        tags = make.tags("fields")
        rule = feed_rules.ExtractEntryTags(output_tags=tags)
        data = {"tags": [{"label": "label", "term": "unused"}, {"term": "term"}, {"label": "label"}, {}]}

        assert rule.extract_field(entry_piece.replace(data=data)) == EntryExternalTagsPiece(
            external_id=entry_piece.external_id,
            external_url=entry_piece.external_url,
            external_tags={"label", "term"},
            tags=tags,
            remaining_loads=LoadBudget(2),
        )

    @pytest.mark.parametrize("data", [{}, {"tags": []}])
    def test_extract_field__omits_empty_tags(self, entry_piece: FeedEntryPiece, data: Mapping[str, object]) -> None:
        rule = feed_rules.ExtractEntryTags(output_tags=frozenset())

        assert rule.extract_field(entry_piece.replace(data=data)) is None

    def test_extract_field__rejects_a_non_string_tag(self, entry_piece: FeedEntryPiece) -> None:
        rule = feed_rules.ExtractEntryTags(output_tags=frozenset())

        with pytest.raises(ValidationError):
            rule.extract_field(entry_piece.replace(data={"tags": [{"term": 42}]}))


class TestReference:
    @pytest.mark.parametrize("raw_url", [None, 42, "mailto:test@example.com"])
    def test_rejects_an_unusable_url(self, entry_piece: FeedEntryPiece, raw_url: object) -> None:
        assert feed_rules._reference(entry_piece, raw_url, ReferenceKind.page) is None

    def test_rejects_invalid_numeric_metadata(self, entry_piece: FeedEntryPiece) -> None:
        assert feed_rules._reference(entry_piece, "/image", ReferenceKind.image, width="not-a-number") is None

    def test_uses_the_document_url_to_resolve_references(self, entry_piece: FeedEntryPiece) -> None:
        assert feed_rules._reference(entry_piece, "related", ReferenceKind.page) == Reference(
            kind=ReferenceKind.page, url=AbsoluteUrl("https://example.com/feed/related")
        )


class TestExtractEntryBody:
    @pytest.mark.parametrize(
        ("entry", "expected"),
        [
            ({}, None),
            ({"content": [{"value": "content"}]}, "content"),
            ({"description": "description"}, "description"),
            ({"description": "description", "content": [{}]}, "description"),
            ({"content": [{"value": "short"}, {"value": "the longest"}, {"value": "mid"}]}, "the longest"),
            ({"content": [{"value": "same"}, {"value": "size"}]}, "same"),
            ({"description": "size", "content": [{"value": "same"}]}, "same"),
            ({"description": "description is longer", "content": [{"value": "short"}]}, "description is longer"),
        ],
    )
    def test_extract_field__chooses_the_body_by_length(
        self, entry_piece: FeedEntryPiece, entry: Mapping[str, object], expected: str | None
    ) -> None:
        tags = make.tags("fields")
        result = feed_rules.ExtractEntryBody(output_tags=tags).extract_field(entry_piece.replace(data=entry))

        if expected is None:
            assert result is None
        else:
            assert result == EntryBodyPiece(
                external_id=entry_piece.external_id,
                external_url=entry_piece.external_url,
                body=expected,
                tags=tags,
                remaining_loads=LoadBudget(2),
            )


class TestExtractEntryPublishedAt:
    @pytest.mark.parametrize(
        "entry",
        [
            {"published_parsed": (2023, 7, 25, 17, 15, 0, 0, 0, -1)},
            {"updated_parsed": (2023, 7, 25, 17, 15, 0, 0, 0, -1)},
            {
                "published_parsed": (2023, 7, 25, 17, 15, 0, 0, 0, -1),
                "updated_parsed": (2024, 1, 1, 0, 0, 0, 0, 0, -1),
            },
        ],
    )
    def test_extract_field__prefers_publication_time_then_update_time(
        self, entry_piece: FeedEntryPiece, entry: Mapping[str, object]
    ) -> None:
        tags = make.tags("fields")
        rule = feed_rules.ExtractEntryPublishedAt(output_tags=tags)

        assert rule.extract_field(entry_piece.replace(data=entry)) == EntryPublishedAtPiece(
            external_id=entry_piece.external_id,
            external_url=entry_piece.external_url,
            published_at=datetime.datetime(2023, 7, 25, 17, 15, tzinfo=datetime.UTC),
            tags=tags,
            remaining_loads=LoadBudget(2),
        )

    @pytest.mark.parametrize(
        ("entry", "invalid_date_count"),
        [
            ({}, 0),
            ({"published_parsed": (10000, 1, 1, 0, 0, 0, 0, 1, 0)}, 1),
            pytest.param({"published_parsed": (1, 1, 1, 0, 0, 0, 0, 1, 0)}, 1, id="legacy-minimum-date"),
        ],
    )
    def test_extract_field__uses_current_time_when_publication_time_is_unusable(
        self, mocker: MockerFixture, entry_piece: FeedEntryPiece, entry: Mapping[str, object], invalid_date_count: int
    ) -> None:
        now = utils.now()
        mocker.patch.object(utils, "now", return_value=now)

        with capture_logs() as logs:
            result = feed_rules.ExtractEntryPublishedAt(output_tags=frozenset()).extract_field(
                entry_piece.replace(data=entry)
            )

        assert result.published_at == now
        assert_logs(logs, wrong_published_at_value=invalid_date_count, error_while_parsing_feed_entry=0)


class TestMimeKind:
    @pytest.mark.parametrize(
        ("media_type", "kind"),
        [
            (None, ReferenceKind.unknown),
            (" IMAGE/PNG ", ReferenceKind.image),
            ("audio/mpeg; codecs=mp3", ReferenceKind.audio),
            (" video/mp4 ; codecs=avc1 ", ReferenceKind.video),
            ("text/html; charset=utf-8", ReferenceKind.page),
            ("application/xhtml+xml", ReferenceKind.page),
            ("application/x-shockwave-flash", ReferenceKind.video),
            ("text/plain", ReferenceKind.document),
            ("application/json", ReferenceKind.document),
            ("application/octet-stream", ReferenceKind.document),
            ("x-custom/thing", ReferenceKind.unknown),
        ],
    )
    def test_classifies_normalized_media_types(self, media_type: str | None, kind: ReferenceKind) -> None:
        assert feed_rules._mime_kind(media_type) == kind

    @pytest.mark.parametrize("media_type", [None, "unknown", "x-custom/thing"])
    def test_uses_the_supplied_default_for_unknown_media_types(self, media_type: object) -> None:
        assert feed_rules._mime_kind(media_type, ReferenceKind.image) == ReferenceKind.image


class TestLinkKind:
    @pytest.mark.parametrize(
        ("rel", "media_type", "kind"),
        [
            ("replies", "text/html", ReferenceKind.comments),
            ("alternate", "image/png", ReferenceKind.image),
            ("alternate", None, ReferenceKind.page),
            ("related", None, ReferenceKind.page),
            ("via", None, ReferenceKind.page),
            ("self", None, ReferenceKind.unknown),
        ],
    )
    def test_classifies_links_by_relationship_and_media_type(
        self, rel: str, media_type: str | None, kind: ReferenceKind
    ) -> None:
        assert feed_rules._link_kind({"rel": rel, "type": media_type}) == kind


class TestFeedEntryReferencesRule:
    def test_extract_field__emits_the_valid_references_with_output_tags_and_budget(
        self, entry_piece: FeedEntryPiece
    ) -> None:
        rule: feed_rules.FeedEntryReferencesRule = feed_rules.ExtractEntryLinks(output_tags=make.tags("fields"))
        piece = entry_piece.replace(
            data={"links": [{"href": "related", "rel": "related", "type": "text/html"}, {"rel": "via"}]}
        )

        assert rule.extract_field(piece) == EntryReferencesPiece(
            external_id=piece.external_id,
            external_url=piece.external_url,
            references=[
                Reference(
                    kind=ReferenceKind.page, url=AbsoluteUrl("https://example.com/feed/related"), mime_type="text/html"
                )
            ],
            tags=make.tags("fields"),
            remaining_loads=LoadBudget(2),
        )

    def test_extract_field__omits_an_empty_reference_field(self, entry_piece: FeedEntryPiece) -> None:
        rule: feed_rules.FeedEntryReferencesRule = feed_rules.ExtractEntryComments(output_tags=frozenset())

        assert rule.extract_field(entry_piece) is None


class TestExtractEntryLinks:
    def test_extract_references__extracts_the_link_metadata(self, entry_piece: FeedEntryPiece) -> None:
        rule = feed_rules.ExtractEntryLinks(output_tags=frozenset())
        piece = entry_piece.replace(
            data={"links": [{"href": "related", "rel": "related", "type": "text/html", "title": "Related"}]}
        )

        assert list(rule.extract_references(piece)) == [
            Reference(
                kind=ReferenceKind.page,
                url=AbsoluteUrl("https://example.com/feed/related"),
                mime_type="text/html",
                title="Related",
            )
        ]


class TestExtractEntryEnclosures:
    def test_extract_references__extracts_the_enclosure_metadata(self, entry_piece: FeedEntryPiece) -> None:
        rule = feed_rules.ExtractEntryEnclosures(output_tags=frozenset())
        piece = entry_piece.replace(
            data={"enclosures": [{"href": "/file", "type": "application/pdf", "length": "42", "title": "File"}]}
        )

        assert list(rule.extract_references(piece)) == [
            Reference(
                kind=ReferenceKind.document,
                url=AbsoluteUrl("https://example.com/file"),
                mime_type="application/pdf",
                size=42,
                title="File",
            )
        ]

    def test_extract_field__keeps_valid_references_after_a_decimal_length(self, entry_piece: FeedEntryPiece) -> None:
        rule = feed_rules.ExtractEntryEnclosures(output_tags=frozenset())
        piece = entry_piece.replace(
            data={
                "enclosures": [
                    {"href": "/invalid", "length": "42.0"},
                    {"href": "/valid", "length": "42"},
                ]
            }
        )

        result = rule.extract_field(piece)

        assert result is not None
        assert result.references == [
            Reference(kind=ReferenceKind.unknown, url=AbsoluteUrl("https://example.com/valid"), size=42)
        ]


class TestExtractEntryMedia:
    @pytest.mark.parametrize(
        ("field", "default_kind"),
        [("media_content", ReferenceKind.unknown), ("media_thumbnail", ReferenceKind.image)],
    )
    def test_extract_references__uses_the_selected_media_field(
        self,
        entry_piece: FeedEntryPiece,
        field: Literal["media_content", "media_thumbnail"],
        default_kind: ReferenceKind,
    ) -> None:
        piece = entry_piece.replace(data={field: [{"url": "/media"}]})
        rule = feed_rules.ExtractEntryMedia(output_tags=frozenset(), field=field, default_kind=default_kind)

        assert list(rule.extract_references(piece)) == [
            Reference(kind=default_kind, url=AbsoluteUrl("https://example.com/media"))
        ]

    @pytest.mark.parametrize("size_field", ["filesize", "file_size"])
    def test_extract_references__extracts_the_media_metadata(
        self, entry_piece: FeedEntryPiece, size_field: str
    ) -> None:
        media = {
            "url": "/video",
            "type": "video/mp4",
            "title": "Video",
            "width": "640",
            "height": "360",
            "duration": "12.5",
            size_field: "99",
        }
        piece = entry_piece.replace(data={"media_thumbnail": [media]})
        rule = feed_rules.ExtractEntryMedia(
            output_tags=frozenset(), field="media_thumbnail", default_kind=ReferenceKind.image
        )

        assert list(rule.extract_references(piece)) == [
            Reference(
                kind=ReferenceKind.video,
                url=AbsoluteUrl("https://example.com/video"),
                title="Video",
                mime_type="video/mp4",
                width=640,
                height=360,
                duration=datetime.timedelta(seconds=12.5),
                size=99,
            )
        ]

    def test_extract_field__keeps_valid_media_when_a_duration_is_invalid(self, entry_piece: FeedEntryPiece) -> None:
        rule = feed_rules.ExtractEntryMedia(output_tags=frozenset(), field="media_content")
        piece = entry_piece.replace(
            data={"media_content": [{"url": "/broken", "duration": "invalid"}, {"url": "/media", "duration": "12"}]}
        )

        result = rule.extract_field(piece)

        assert result is not None
        assert result.references == [
            Reference(
                kind=ReferenceKind.unknown,
                url=AbsoluteUrl("https://example.com/media"),
                duration=datetime.timedelta(seconds=12),
            )
        ]


class TestExtractEntryComments:
    def test_extract_references__extracts_a_comments_reference(self, entry_piece: FeedEntryPiece) -> None:
        rule = feed_rules.ExtractEntryComments(output_tags=frozenset())
        piece = entry_piece.replace(data={"comments": "/comments"})

        assert list(rule.extract_references(piece)) == [
            Reference(kind=ReferenceKind.comments, url=AbsoluteUrl("https://example.com/comments"), title="Comments")
        ]


class TestExtractEntryAuthors:
    def test_extract_references__extracts_author_and_contributor_references(self, entry_piece: FeedEntryPiece) -> None:
        rule = feed_rules.ExtractEntryAuthors(output_tags=frozenset())
        piece = entry_piece.replace(
            data={
                "author_detail": {"href": "/author", "name": "Author"},
                "contributors": [{"href": "/contributor", "name": "Contributor"}],
            }
        )

        assert list(rule.extract_references(piece)) == [
            Reference(kind=ReferenceKind.author, url=AbsoluteUrl("https://example.com/author"), title="Author"),
            Reference(
                kind=ReferenceKind.author, url=AbsoluteUrl("https://example.com/contributor"), title="Contributor"
            ),
        ]


class TestChannelRules:
    @pytest.mark.asyncio
    async def test_assembles_an_already_parsed_channel(
        self, feed_url: ResourceUrl, channel_piece: FeedChannelPiece
    ) -> None:
        channel = channel_piece.replace(metadata={"title": "Feed"}, entries=[{"link": "/one", "title": "One"}])
        extractor = Extractor(feed_rules.channel_rules())

        result = await extractor.extract(feed_url, [channel])

        assert result.title == "Feed"
        (entry,) = result.entries
        assert entry.title == "One"

    @pytest.mark.asyncio
    async def test_preserves_feed_order_and_sorts_independent_entries_by_publication(
        self, feed_url: ResourceUrl, channel_piece: FeedChannelPiece
    ) -> None:
        channel = channel_piece.replace(entries=[{"link": "/one", "title": "One"}, {"link": "/two", "title": "Two"}])
        older = AbsoluteUrl("https://example.com/older")
        newer = AbsoluteUrl("https://example.com/newer")
        older_id = EntryExternalId(older)
        newer_id = EntryExternalId(newer)
        second_title = EntryTitlePiece(
            external_id=EntryExternalId("/two"),
            external_url=AbsoluteUrl("https://example.com/two"),
            title="Supplied second title",
        )
        extractor = Extractor(feed_rules.channel_rules())

        result = await extractor.extract(
            feed_url,
            [
                second_title,
                EntryTitlePiece(external_id=older_id, external_url=older, title="Older"),
                EntryPublishedAtPiece(
                    external_id=older_id,
                    external_url=older,
                    published_at=datetime.datetime(2023, 1, 1, tzinfo=datetime.UTC),
                ),
                EntryTitlePiece(external_id=newer_id, external_url=newer, title="Newer"),
                EntryPublishedAtPiece(
                    external_id=newer_id,
                    external_url=newer,
                    published_at=datetime.datetime(2024, 1, 1, tzinfo=datetime.UTC),
                ),
                channel,
            ],
        )

        assert [entry.external_id for entry in result.entries] == ["/one", "/two", newer, older]
        assert result.entries[1].title == "Supplied second title"


class TestFeedRuleComposition:
    @pytest.mark.asyncio
    async def test_assembles_feed_rule_outputs_with_an_independent_title_piece(self, feed_url: ResourceUrl) -> None:
        loaded = make.tags("loaded")
        channel = make.tags("channel")
        entry = make.tags("entry")
        selected = make.tags("selected")
        entry_url = AbsoluteUrl("https://example.com/news")
        content = """
        <rss version="2.0">
          <channel>
            <title>City news</title>
            <item>
              <title>Feed title</title><link>/news</link>
              <description>News body</description>
              <pubDate>Tue, 25 Jul 2023 17:15:00 GMT</pubDate>
              <category>city</category>
            </item>
          </channel>
        </rss>
        """
        extractor = Extractor(
            [
                feed_rules.ParseFeed(required_tags=loaded, output_tags=channel),
                feed_rules.ExtractFeedTitle(required_tags=channel, output_tags=selected),
                feed_rules.SelectFeedEntries(required_tags=channel, output_tags=entry),
                feed_rules.ExtractEntryTitle(required_tags=entry, output_tags=make.tags("unused")),
                feed_rules.ExtractEntryBody(required_tags=entry, output_tags=selected),
                feed_rules.ExtractEntryPublishedAt(required_tags=entry, output_tags=selected),
                feed_rules.ExtractEntryTags(required_tags=entry, output_tags=selected),
                AddToFeed(required_tags=selected),
            ]
        )

        result = await extractor.extract(
            feed_url,
            [
                ContentPiece(url=feed_url, content=content, tags=loaded),
                EntryTitlePiece(
                    external_id=EntryExternalId("/news"),
                    external_url=entry_url,
                    title="Alternate title",
                    tags=selected,
                ),
            ],
        )

        assert result.title == "City news"
        assert result.entries == [
            EntryInfo(
                title="Alternate title",
                body="News body",
                external_id="/news",
                external_url=entry_url,
                external_tags={"city"},
                published_at=datetime.datetime(2023, 7, 25, 17, 15, tzinfo=datetime.UTC),
                references=[],
            )
        ]

    @pytest.mark.asyncio
    async def test_independent_feed_rules_record_order_and_skip_malformed_entries(
        self, channel_piece: FeedChannelPiece, feed_url: ResourceUrl
    ) -> None:
        channel = channel_piece.replace(
            entries=[
                {"link": "/second", "title": "Invalid", "contributors": "invalid"},
                {"link": "/first", "title": "First"},
                {"link": "/second", "title": "Second"},
            ]
        )
        preassembled_title = EntryTitlePiece(
            external_id=EntryExternalId("/second"),
            external_url=AbsoluteUrl("https://example.com/second"),
            title="Supplied title",
        )
        tags = make.tags("fields")
        extractor = Extractor(
            rules=[
                feed_rules.SelectFeedEntries(output_tags=tags),
                feed_rules.OrderFeedEntry(required_tags=tags, output_tags=tags),
                feed_rules.ExtractEntryTitle(required_tags=tags, output_tags=tags),
                feed_rules.ExtractEntryAuthors(required_tags=tags, output_tags=tags),
                AddToFeed(),
            ]
        )

        with capture_logs() as logs:
            result = await extractor.extract(feed_url, [preassembled_title, channel])

        assert [(entry.external_id, entry.title) for entry in result.entries] == [
            ("/first", "First"),
            ("/second", "Supplied title"),
        ]
        assert_logs(logs, error_while_parsing_feed_entry=1, can_not_extract_external_url_from_feed_entry=0)


class TestExtractFeed:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("raw_fixture_name", sorted(feeds_fixtures_names()))
    async def test_extracts_the_expected_feed_from_existing_fixtures(
        self, raw_fixture_name: str, feed_url: ResourceUrl
    ) -> None:
        raw_path = feeds_fixtures_directory / raw_fixture_name
        expected_path = raw_path.with_suffix(raw_path.suffix + ".expected.json")
        expected = FeedInfo.model_validate_json(expected_path.read_bytes())

        assert await extract_feed(raw_path.read_bytes(), feed_url) == expected

    @pytest.mark.asyncio
    async def test_returns_none_when_feedparser_raises(self, mocker: MockerFixture, feed_url: ResourceUrl) -> None:
        mocker.patch("feedparser.parse", side_effect=ValueError("Invalid input"))

        assert await extract_feed("", feed_url) is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "content", ["", "I'm a broken feed content", "<html><title>A web page</title></html>", "var data = {};"]
    )
    async def test_returns_none_for_non_feed_content(self, feed_url: ResourceUrl, content: str) -> None:
        assert await extract_feed(content, feed_url) is None

    @pytest.mark.asyncio
    async def test_accepts_a_recognized_feed_without_entries(self, feed_url: ResourceUrl) -> None:
        result = await extract_feed("<rss version='2.0'><channel /></rss>", feed_url)

        assert result is not None
        assert result.entries == []
        assert result.title == ""
        assert result.description == ""
        assert result.site_url is None

    @pytest.mark.asyncio
    async def test_extracts_a_large_feed_within_the_default_piece_limit(
        self, mocker: MockerFixture, feed_url: ResourceUrl
    ) -> None:
        entry_count = 10_000
        fields: dict[str, object] = {
            "description": "Body",
            "tags": [{"term": "News"}],
            "links": [{"href": "magnet:?xt=related", "rel": "related"}],
            "enclosures": [{"href": "magnet:?xt=audio", "type": "audio/mpeg"}],
            "comments": "magnet:?xt=comments",
        }
        entries = [{"link": f"magnet:?xt=urn:btih:{index:040x}", **fields} for index in range(entry_count)]
        metadata = {"title": "Large feed", "description": "Many entries", "link": "https://example.com"}
        mocker.patch("feedparser.parse", return_value=SimpleNamespace(feed=metadata, entries=entries, version="rss20"))

        result = await extract_feed("<rss />", feed_url)

        assert result is not None
        assert len(result.entries) == entry_count
        assert len(result.entries[0].references) == 3

    @pytest.mark.asyncio
    async def test_preserves_distinct_ids_for_one_url_in_document_order(self, feed_url: ResourceUrl) -> None:
        content = """
        <feed xmlns="http://www.w3.org/2005/Atom">
          <title>Title</title>
          <entry>
            <title>First</title><link href="/news"/>
            <published>2023-07-25T17:15:00Z</published>
            <summary>First body</summary>
            <category term="first"/>
          </entry>
          <entry>
            <title>Second</title><link href="https://example.com/news"/>
            <published>2024-07-25T17:15:00Z</published>
            <summary>Second body</summary>
            <category term="second"/>
          </entry>
        </feed>
        """

        result = await extract_feed(content, feed_url)

        assert result is not None
        assert result.entries == [
            EntryInfo(
                title="First",
                body="First body",
                external_id="/news",
                external_url=AbsoluteUrl("https://example.com/news"),
                external_tags={"first"},
                published_at=datetime.datetime(2023, 7, 25, 17, 15, tzinfo=datetime.UTC),
                references=[],
            ),
            EntryInfo(
                title="Second",
                body="Second body",
                external_id="https://example.com/news",
                external_url=AbsoluteUrl("https://example.com/news"),
                external_tags={"second"},
                published_at=datetime.datetime(2024, 7, 25, 17, 15, tzinfo=datetime.UTC),
                references=[],
            ),
        ]

    @pytest.mark.asyncio
    async def test_merges_successful_entries_using_the_same_external_id(self, feed_url: ResourceUrl) -> None:
        content = """
        <feed xmlns="http://www.w3.org/2005/Atom">
          <title>News</title>
          <entry>
            <title>First</title><link href="/article"/>
            <published>2023-07-25T17:15:00Z</published>
            <summary>First body</summary>
            <category term="first"/>
          </entry>
          <entry>
            <title>Second</title><link href="/article"/>
            <published>2024-07-25T17:15:00Z</published>
            <summary>Second body</summary>
            <category term="second"/>
          </entry>
        </feed>
        """

        result = await extract_feed(content, feed_url)

        assert result is not None
        assert result.entries == [
            EntryInfo(
                title="First",
                body="First body",
                external_id="/article",
                external_url=AbsoluteUrl("https://example.com/article"),
                external_tags={"first", "second"},
                published_at=datetime.datetime(2023, 7, 25, 17, 15, tzinfo=datetime.UTC),
                references=[],
            )
        ]

    @pytest.mark.asyncio
    async def test_applies_the_configured_integration_once_for_an_explicit_source(
        self, mocker: MockerFixture, feed_url: ResourceUrl
    ) -> None:
        source = SourceUid("www.example.com")
        integration = FakeIntegration(["other.example", source], [])
        mocker.patch("ffun.integrations.domain.settings.integrations", [integration])
        postprocess = mocker.spy(type(integration.plugin_instance), "postprocess_entry")
        content = """
        <rss version="2.0">
          <channel>
            <item><title>Entry</title><link>https://example.com/news</link></item>
            <item><title>Repeated</title><link>https://example.com/news</link></item>
          </channel>
        </rss>
        """

        result = await extract_feed(content, feed_url, source)

        assert result is not None
        (entry,) = result.entries
        assert entry.external_tags == {"fake-plugin"}
        postprocess.assert_called_once()

    @pytest.mark.asyncio
    async def test_skips_an_entry_with_a_bad_title_and_keeps_later_entries(
        self, mocker: MockerFixture, feed_url: ResourceUrl
    ) -> None:
        metadata: dict[str, object] = {}
        entries = [{"link": "/broken", "title": None}, {"link": "/good", "title": "Good"}]
        mocker.patch("feedparser.parse", return_value=SimpleNamespace(feed=metadata, entries=entries, version="rss20"))

        result = await extract_feed("<rss />", feed_url)

        assert result is not None
        assert [entry.title for entry in result.entries] == ["Good"]

    @pytest.mark.asyncio
    async def test_preserves_the_reference_for_a_magnet_link_with_trailing_space(self, feed_url: ResourceUrl) -> None:
        content = """
        <feed xmlns="http://www.w3.org/2005/Atom">
          <title>Feed</title>
          <entry>
            <title>Entry</title>
            <link href="magnet:?xt=abc " rel="alternate" />
          </entry>
        </feed>
        """

        result = await extract_feed(content, feed_url)

        assert result is not None
        (entry,) = result.entries
        assert entry.external_id == entry.external_url == "magnet:?xt=abc"
        assert entry.references == [
            Reference(kind=ReferenceKind.page, url=AbsoluteUrl("magnet:?xt=abc"), mime_type="text/html")
        ]

    @pytest.mark.asyncio
    async def test_retains_enclosure_lengths_from_feedparser_output(self, feed_url: ResourceUrl) -> None:
        content = """
        <rss version="2.0">
          <channel>
            <item>
              <title>Episode</title><link>https://example.com/episode</link>
              <enclosure url="https://example.com/audio" type="audio/mpeg" length="42"/>
            </item>
          </channel>
        </rss>
        """

        result = await extract_feed(content, feed_url)

        assert result is not None
        (entry,) = result.entries
        assert entry.references == [
            Reference(
                kind=ReferenceKind.audio, url=AbsoluteUrl("https://example.com/audio"), mime_type="audio/mpeg", size=42
            )
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "malformed_field",
        [
            "<contributors>names</contributors>",
            "<published_parsed>invalid</published_parsed>",
            "<updated_parsed>invalid</updated_parsed>",
            "<links>invalid</links>",
        ],
    )
    async def test_skips_entries_with_malformed_feedparser_fields(
        self, feed_url: ResourceUrl, malformed_field: str
    ) -> None:
        content = f"""
        <rss version="2.0">
          <channel>
            <title>News</title>
            <item><title>Broken</title><link>/article</link>{malformed_field}</item>
            <item><title>Other</title><link>/other</link></item>
            <item><title>Kept</title><link>/article</link></item>
          </channel>
        </rss>
        """

        with capture_logs() as logs:
            result = await extract_feed(content, feed_url)

        assert result is not None
        assert [entry.title for entry in result.entries] == ["Other", "Kept"]
        assert_logs(
            logs,
            error_while_parsing_feed_entry=1,
            can_not_extract_external_url_from_feed_entry=0,
            feed_does_not_has_link_field=0,
        )

    @pytest.mark.asyncio
    async def test_discards_fields_for_a_failed_item_sharing_a_valid_external_id(self, feed_url: ResourceUrl) -> None:
        content = """
        <rss version="2.0">
          <channel>
            <item>
              <title>Valid</title><link>/article</link>
              <category>valid</category>
            </item>
            <item>
              <title>Broken</title><link>/article</link>
              <description>Broken body</description>
              <category>broken</category>
              <contributors>invalid</contributors>
            </item>
          </channel>
        </rss>
        """

        with capture_logs() as logs:
            result = await extract_feed(content, feed_url)

        assert result is not None
        (entry,) = result.entries
        assert entry.external_id == "/article"
        assert entry.title == "Valid"
        assert entry.body == ""
        assert entry.external_tags == {"valid"}
        assert_logs(logs, error_while_parsing_feed_entry=1)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("raw_fixture_name", sorted(feeds_fixtures_names()))
    async def test_discards_entries_after_a_field_rule_raises(
        self, raw_fixture_name: str, mocker: MockerFixture, feed_url: ResourceUrl
    ) -> None:
        raw_path = feeds_fixtures_directory / raw_fixture_name
        expected_path = raw_path.with_suffix(raw_path.suffix + ".expected.json")
        expected = FeedInfo.model_validate_json(expected_path.read_bytes())
        broken_external_id = expected.entries[0].external_id
        extract_body = feed_rules.ExtractEntryBody.extract_field

        def fail_for_first_entry(rule: feed_rules.ExtractEntryBody, piece: FeedEntryPiece) -> EntryBodyPiece | None:
            if piece.external_id == broken_external_id:
                raise RuntimeError("Unexpected entry body error")
            return extract_body(rule, piece)

        mocker.patch.object(
            feed_rules.ExtractEntryBody, "extract_field", autospec=True, side_effect=fail_for_first_entry
        )

        with capture_logs() as logs:
            result = await extract_feed(raw_path.read_bytes(), feed_url)

        assert result == expected.replace(entries=expected.entries[1:])
        assert_logs(
            logs,
            error_while_parsing_feed_entry=1,
            can_not_extract_external_url_from_feed_entry=0,
            feed_does_not_has_link_field=0,
        )

    @pytest.mark.asyncio
    async def test_keeps_other_references_on_an_unexpected_url_failure(
        self, mocker: MockerFixture, feed_url: ResourceUrl
    ) -> None:
        content = """
        <feed xmlns="http://www.w3.org/2005/Atom">
          <title>News</title>
          <entry>
            <title>Entry</title><link href="/article"/>
            <link rel="related" href="/broken" type="text/html"/>
            <link rel="related" href="/related" type="text/html"/>
          </entry>
        </feed>
        """

        def resolve_url(raw_url: UnknownUrl, original_url: AbsoluteUrl) -> AbsoluteUrl | None:
            if raw_url == "/broken":
                raise RuntimeError("Unexpected reference URL error")
            return adjust_external_url(raw_url, original_url)

        mocker.patch("ffun.domain.urls.adjust_external_url", side_effect=resolve_url)

        with capture_logs() as logs:
            result = await extract_feed(content, feed_url)

        assert result is not None
        (entry,) = result.entries
        assert entry.references == [
            Reference(kind=ReferenceKind.page, url=AbsoluteUrl("https://example.com/related"), mime_type="text/html")
        ]
        assert_logs(logs, error_while_parsing_feed_entry=0, can_not_extract_external_url_from_feed_entry=0)

    @pytest.mark.asyncio
    async def test_skips_rss_items_without_links(self, feed_url: ResourceUrl) -> None:
        content = """
        <rss version="2.0">
          <channel>
            <title>News</title>
            <item><title>Linkless</title></item>
            <item><title>Kept</title><link>https://example.com/article</link></item>
          </channel>
        </rss>
        """

        with capture_logs() as logs:
            result = await extract_feed(content, feed_url)

        assert result is not None
        assert [entry.title for entry in result.entries] == ["Kept"]
        assert_logs(
            logs,
            feed_does_not_has_link_field=1,
            can_not_extract_external_url_from_feed_entry=0,
            error_while_parsing_feed_entry=0,
        )

    @pytest.mark.asyncio
    async def test_extracts_entries_from_recoverable_malformed_rss(self, feed_url: ResourceUrl) -> None:
        content = """
        <rss version="2.0">
          <channel>
            <title>News</title>
            <item><title>Kept</title><link>https://example.com/article</link></item>
          </channel>
        """

        result = await extract_feed(content, feed_url)

        assert result is not None
        assert [entry.title for entry in result.entries] == ["Kept"]

    @pytest.mark.asyncio
    async def test_collects_and_merges_references_from_atom(self, feed_url: ResourceUrl) -> None:
        content = """
        <feed xmlns="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/">
          <title>Feed</title>
          <entry>
            <title>Entry</title>
            <link rel="alternate" href="/article" type="text/html"/>
            <link rel="related" href="/comments" type="text/html"/>
            <link rel="replies" href="/comments" type="text/html" title="Comments"/>
            <link rel="enclosure" href="/download" type="audio/mpeg" length="42"/>
            <media:content url="/video" type="video/mp4" width="640" height="360" duration="12.5" fileSize="99"/>
            <media:thumbnail url="/image"/>
            <author><name>Author</name><uri>/author</uri></author>
            <contributor><name>Contributor</name><uri>/contributor</uri></contributor>
            <published>2023-07-25T17:15:00Z</published>
          </entry>
        </feed>
        """

        result = await extract_feed(content, feed_url)

        assert result is not None
        (entry,) = result.entries
        assert entry.references == [
            Reference(kind=ReferenceKind.author, url=AbsoluteUrl("https://example.com/author"), title="Author"),
            Reference(
                kind=ReferenceKind.comments,
                url=AbsoluteUrl("https://example.com/comments"),
                mime_type="text/html",
                title="Comments",
            ),
            Reference(
                kind=ReferenceKind.author,
                url=AbsoluteUrl("https://example.com/contributor"),
                title="Contributor",
            ),
            Reference(
                kind=ReferenceKind.audio,
                url=AbsoluteUrl("https://example.com/download"),
                mime_type="audio/mpeg",
                size=42,
            ),
            Reference(kind=ReferenceKind.image, url=AbsoluteUrl("https://example.com/image")),
            Reference(
                kind=ReferenceKind.video,
                url=AbsoluteUrl("https://example.com/video"),
                mime_type="video/mp4",
                width=640,
                height=360,
                duration=datetime.timedelta(seconds=12.5),
                size=99,
            ),
        ]

    @pytest.mark.asyncio
    async def test_preserves_iframes_and_sanitizes_unsafe_markup(self, feed_url: ResourceUrl) -> None:
        content = """
        <rss version="2.0">
          <channel>
            <item>
              <title>Entry</title><link>https://example.com/entry</link>
              <description><![CDATA[
                <iframe src="https://www.youtube.com/embed/video" width="560" height="315"
                        title="Video" srcdoc="<p>HTML</p>" sandbox="allow-top-navigation"></iframe>
                <script>alert(1)</script>
              ]]></description>
            </item>
          </channel>
        </rss>
        """

        result = await extract_feed(content, feed_url)

        assert result is not None
        (entry,) = result.entries
        assert "<iframe" in entry.body
        assert 'src="https://www.youtube.com/embed/video"' in entry.body
        assert 'width="560"' in entry.body
        assert 'height="315"' in entry.body
        assert 'title="Video"' in entry.body
        assert "srcdoc" not in entry.body
        assert "sandbox" not in entry.body
        assert "<script" not in entry.body
        assert "alert(1)" not in entry.body
