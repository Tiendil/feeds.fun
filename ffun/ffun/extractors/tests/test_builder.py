import datetime
from collections.abc import Iterable

import pytest
from pytest_mock import MockerFixture

from ffun.core.tests.helpers import assert_logs, assert_logs_has_record, capture_logs
from ffun.core.utils import now, zero_timestamp
from ffun.domain.entities import AbsoluteUrl, EntryExternalId, FeedUrl, SourceUid
from ffun.domain.urls import str_to_resource_url, url_to_uid
from ffun.extractors.domain import EntryBuilder, FeedBuilder
from ffun.extractors.errors import InvalidEntryPublicationTime
from ffun.extractors.tests import make
from ffun.integrations.tests.helpers import FakeIntegration
from ffun.library.entities import Reference, ReferenceKind
from ffun.parsers.entities import EntryInfo, FeedInfo

_FEED_URL = str_to_resource_url("https://news.example/articles")
_ENTRY_ID = EntryExternalId("/first")
_ENTRY_URL = AbsoluteUrl("https://news.example/articles/first")
_SOURCE = SourceUid("source.example")


class TestEntryBuilder:
    @pytest.fixture()
    def entry_builder(self) -> EntryBuilder:
        return make.entry_builder(_ENTRY_ID, external_url=_ENTRY_URL, source=_SOURCE)

    @pytest.mark.parametrize("first", ["First title", ""])
    def test_add_title__keeps_the_first_value(self, entry_builder: EntryBuilder, first: str) -> None:
        entry_builder.add_title(first)
        entry_builder.add_title("Later title")

        entry = entry_builder.build()

        assert entry is not None
        assert entry.title == first

    @pytest.mark.parametrize("first", ["First body", ""])
    def test_add_body__keeps_the_first_value_received_before_the_title(
        self, entry_builder: EntryBuilder, first: str
    ) -> None:
        entry_builder.add_body(first)
        entry_builder.add_body("Later body")
        entry_builder.add_title("First title")

        entry = entry_builder.build()

        assert entry is not None
        assert entry.body == first

    def test_add_published_at__keeps_the_first_date_received_before_the_title(
        self, entry_builder: EntryBuilder
    ) -> None:
        first = now()
        entry_builder.add_published_at(first)
        entry_builder.add_published_at(first + datetime.timedelta(days=1))
        entry_builder.add_title("First title")

        entry = entry_builder.build()

        assert entry is not None
        assert entry.published_at == first

    def test_add_published_at__rejects_a_naive_datetime(self, entry_builder: EntryBuilder) -> None:
        naive_date = now().replace(tzinfo=None)

        with pytest.raises(InvalidEntryPublicationTime, match="must include a timezone"):
            entry_builder.add_published_at(naive_date)

        assert entry_builder.published_at is None

    @pytest.mark.parametrize("external_id", [EntryExternalId(""), EntryExternalId("/provided-id")])
    def test_build__preserves_the_supplied_external_id(self, external_id: EntryExternalId) -> None:
        entry_builder = make.entry_builder(external_id, external_url=_ENTRY_URL)
        entry_builder.add_title("City news")

        entry = entry_builder.build()

        assert entry is not None
        assert entry.external_id == external_id
        assert entry.external_url == _ENTRY_URL

    def test_add_external_tags__unions_values_from_several_pieces(self, entry_builder: EntryBuilder) -> None:
        entry_builder.add_external_tags({"city", "local"})
        entry_builder.add_external_tags({"local", "weekly"})
        entry_builder.add_title("City news")

        entry = entry_builder.build()

        assert entry is not None
        assert entry.external_tags == {"city", "local", "weekly"}

    def test_add_references__merges_and_sorts_matching_urls(self, entry_builder: EntryBuilder) -> None:
        comments_url = AbsoluteUrl("https://news.example/comments")
        image_url = AbsoluteUrl("https://news.example/article-image")
        entry_builder.add_references(
            [
                Reference(kind=ReferenceKind.page, url=_ENTRY_URL),
                Reference(kind=ReferenceKind.page, url=comments_url, mime_type="text/html"),
            ]
        )
        entry_builder.add_references(
            [
                Reference(kind=ReferenceKind.comments, url=comments_url, title="Comments"),
                Reference(kind=ReferenceKind.image, url=image_url),
            ]
        )
        entry_builder.add_title("City news")

        entry = entry_builder.build()

        assert entry is not None
        assert entry.references == [
            Reference(kind=ReferenceKind.image, url=image_url),
            Reference(kind=ReferenceKind.comments, url=comments_url, title="Comments", mime_type="text/html"),
        ]

    def test_build__postprocesses_the_assembled_entry(
        self, mocker: MockerFixture, entry_builder: EntryBuilder
    ) -> None:
        integration = FakeIntegration([_SOURCE], [])
        mocker.patch("ffun.integrations.domain.settings.integrations", [integration])

        def postprocess(plugin: object, entry: EntryInfo) -> EntryInfo:
            assert entry.external_id == _ENTRY_ID
            return entry.replace(title=f"{entry.title} {entry.body}", external_id="plugin-supplied-id")

        postprocess_mock = mocker.patch.object(
            type(integration.plugin_instance), "postprocess_entry", autospec=True, side_effect=postprocess
        )
        entry_builder.add_title("City news")
        entry_builder.add_body("Today")

        entry = entry_builder.build()

        assert entry is not None
        assert entry.title == "City news Today"
        assert entry.external_id == "plugin-supplied-id"
        postprocess_mock.assert_called_once()

    def test_published_at__is_unset_before_assignment(self, entry_builder: EntryBuilder) -> None:
        assert entry_builder.published_at is None

    def test_published_at__reports_the_assigned_value(self, entry_builder: EntryBuilder) -> None:
        published_at = now()

        entry_builder.add_published_at(published_at)

        assert entry_builder.published_at == published_at

    def test_build__omits_a_draft_without_a_title(self, entry_builder: EntryBuilder) -> None:
        entry_builder.add_body("Story preview")
        entry_builder.add_published_at(now())

        assert entry_builder.build() is None

    def test_build__fills_defaults_for_a_title_only_entry(self, entry_builder: EntryBuilder) -> None:
        entry_builder.add_title("City news")

        assert entry_builder.build() == EntryInfo(
            title="City news",
            body="",
            external_id=_ENTRY_ID,
            external_url=_ENTRY_URL,
            external_tags=set(),
            published_at=zero_timestamp(),
            references=[],
        )

    def test_build__preserves_the_supplied_body(self, entry_builder: EntryBuilder) -> None:
        entry_builder.add_title("City news")
        entry_builder.add_body("Story preview")

        entry = entry_builder.build()

        assert entry is not None
        assert entry.body == "Story preview"

    def test_build__preserves_the_supplied_publication_time(self, entry_builder: EntryBuilder) -> None:
        published_at = now()
        entry_builder.add_title("City news")
        entry_builder.add_published_at(published_at)

        entry = entry_builder.build()

        assert entry is not None
        assert entry.published_at == published_at


class TestFeedBuilder:
    @pytest.fixture()
    def builder(self) -> FeedBuilder:
        return make.feed_builder(_FEED_URL)

    @pytest.mark.parametrize("first", ["City news", ""])
    def test_add_title__keeps_the_first_value(self, builder: FeedBuilder, first: str) -> None:
        builder.add_title(first)
        builder.add_title("Later title")

        assert builder.build().title == first

    @pytest.mark.parametrize("first", ["Weekly reports", ""])
    def test_add_description__keeps_the_first_value(self, builder: FeedBuilder, first: str) -> None:
        builder.add_description(first)
        builder.add_description("Later description")

        assert builder.build().description == first

    def test_add_site_url__keeps_the_first_value(self, builder: FeedBuilder) -> None:
        first = AbsoluteUrl("https://news.example/home")
        builder.add_site_url(first)
        builder.add_site_url(AbsoluteUrl("https://news.example/other"))

        assert builder.build().site_url == first

    def test_get_or_create__returns_the_same_builder_for_an_external_id(self, builder: FeedBuilder) -> None:
        first = builder.get_or_create(_ENTRY_ID, external_url=_ENTRY_URL)
        other_url = AbsoluteUrl("https://news.example/articles/updated")

        assert builder.get_or_create(_ENTRY_ID, external_url=other_url) is first

    def test_get_or_create__returns_distinct_builders_for_different_ids_at_one_url(self, builder: FeedBuilder) -> None:
        first = builder.get_or_create(_ENTRY_ID, external_url=_ENTRY_URL)
        second = builder.get_or_create(EntryExternalId("/other-id"), external_url=_ENTRY_URL)

        assert first is not second

    def test_build__returns_an_empty_feed_with_default_metadata(self, builder: FeedBuilder) -> None:
        assert builder.build() == FeedInfo(
            url=FeedUrl(_FEED_URL), uid=url_to_uid(_FEED_URL), title="", description="", site_url=None, entries=[]
        )

    def test_build__preserves_an_untitled_draft_for_a_later_title(self, builder: FeedBuilder) -> None:
        entry_builder = builder.get_or_create(_ENTRY_ID, external_url=_ENTRY_URL)
        entry_builder.add_body("Story preview")

        assert builder.build().entries == []

        entry_builder.add_title("First title")
        (entry,) = builder.build().entries

        assert entry.body == "Story preview"

    def test_build__keeps_other_entries_when_reference_merging_raises(
        self, mocker: MockerFixture, builder: FeedBuilder
    ) -> None:
        broken_reference = Reference(kind=ReferenceKind.page, url=AbsoluteUrl("https://news.example/related"))
        broken = builder.get_or_create(_ENTRY_ID, external_url=_ENTRY_URL)
        broken.add_title("Broken")
        broken.add_references([broken_reference])
        kept_url = AbsoluteUrl("https://news.example/articles/second")
        builder.get_or_create(EntryExternalId("/second"), external_url=kept_url).add_title("Kept")

        def merge_references(references: Iterable[Reference]) -> list[Reference]:
            collected = list(references)
            if broken_reference in collected:
                raise ValueError("Invalid reference")
            return collected

        mocker.patch("ffun.extractors.builder.merge_references_list", side_effect=merge_references)

        with capture_logs() as logs:
            feed = builder.build()

        assert [entry.external_url for entry in feed.entries] == [kept_url]
        assert_logs(logs, error_while_building_feed_entry=1)
        assert_logs_has_record(
            logs,
            "error_while_building_feed_entry",
            entry_url=_ENTRY_URL,
            source="news.example",
            log_level="warning",
        )

    def test_build__keeps_other_entries_when_integration_raises(
        self, mocker: MockerFixture, builder: FeedBuilder
    ) -> None:
        integration = FakeIntegration(["news.example"], [])
        mocker.patch("ffun.integrations.domain.settings.integrations", [integration])
        builder.get_or_create(_ENTRY_ID, external_url=_ENTRY_URL).add_title("Broken")
        kept_url = AbsoluteUrl("https://news.example/articles/second")
        builder.get_or_create(EntryExternalId("/second"), external_url=kept_url).add_title("Kept")

        def postprocess(plugin: object, entry: EntryInfo) -> EntryInfo:
            if entry.external_url == _ENTRY_URL:
                raise ValueError("Invalid entry")
            return entry

        mocker.patch.object(
            type(integration.plugin_instance), "postprocess_entry", autospec=True, side_effect=postprocess
        )

        with capture_logs() as logs:
            feed = builder.build()

        assert [entry.external_url for entry in feed.entries] == [kept_url]
        assert_logs(logs, error_while_building_feed_entry=1)
        assert_logs_has_record(
            logs,
            "error_while_building_feed_entry",
            entry_url=_ENTRY_URL,
            source="news.example",
            log_level="warning",
        )

    def test_record_feed_entry__keeps_feed_order_after_builders_already_exist(self, builder: FeedBuilder) -> None:
        earlier_id = EntryExternalId("/earlier")
        newer_id = EntryExternalId("/newer")
        earlier = AbsoluteUrl("https://news.example/articles/earlier")
        newer = AbsoluteUrl("https://news.example/articles/newer")
        newer_date = now()
        newer_entry = builder.get_or_create(newer_id, external_url=newer)
        newer_entry.add_title("Newer")
        newer_entry.add_published_at(newer_date)
        earlier_entry = builder.get_or_create(earlier_id, external_url=earlier)
        earlier_entry.add_title("Earlier")
        earlier_entry.add_published_at(newer_date - datetime.timedelta(days=1))

        builder.record_feed_entry(earlier_id)
        builder.record_feed_entry(newer_id)
        builder.record_feed_entry(earlier_id)

        assert [entry.external_id for entry in builder.build().entries] == ["/earlier", "/newer"]

    def test_build__sorts_dated_entries_newest_first(self, builder: FeedBuilder) -> None:
        earlier = AbsoluteUrl("https://news.example/articles/earlier")
        newer = AbsoluteUrl("https://news.example/articles/newer")
        newer_date = now()
        earlier_entry = builder.get_or_create(EntryExternalId("/earlier"), external_url=earlier)
        earlier_entry.add_title("Earlier")
        earlier_entry.add_published_at(newer_date - datetime.timedelta(days=1))
        newer_entry = builder.get_or_create(EntryExternalId("/newer"), external_url=newer)
        newer_entry.add_title("Newer")
        newer_entry.add_published_at(newer_date)

        assert [entry.external_url for entry in builder.build().entries] == [newer, earlier]

    def test_build__places_undated_entries_after_pre_epoch_dated_entries(self, builder: FeedBuilder) -> None:
        earlier = AbsoluteUrl("https://news.example/articles/earlier")
        builder.get_or_create(_ENTRY_ID, external_url=_ENTRY_URL).add_title("Undated")
        earlier_entry = builder.get_or_create(EntryExternalId("/earlier"), external_url=earlier)
        earlier_entry.add_title("Earlier")
        earlier_entry.add_published_at(zero_timestamp() - datetime.timedelta(days=1))

        assert [entry.external_url for entry in builder.build().entries] == [earlier, _ENTRY_URL]
