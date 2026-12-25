import datetime
import uuid
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import httpcore
import httpx
import pytest
from pytest_mock import MockerFixture
from respx.router import MockRouter
from structlog.testing import capture_logs

from ffun.core.tests.helpers import (
    TableSizeDelta,
    TableSizeNotChanged,
    assert_logs,
    assert_logs_have_no_errors,
    assert_logs_levels,
)
from ffun.core.tests.helpers import capture_logs as capture_context_logs
from ffun.domain.entities import AbsoluteUrl, FeedUrl, SourceUid, UrlUid
from ffun.domain.errors import HttpPeerRejected
from ffun.domain.tests.make import FeedStream
from ffun.domain.urls import str_to_absolute_url, str_to_resource_url
from ffun.feeds.entities import FeedError
from ffun.library.entities import Reference, ReferenceKind
from ffun.loader import errors
from ffun.loader.entities import ProxyState
from ffun.loader.operations import (
    _tmp_duplicate_entry_ids,
    _tmp_first_changed_entry_field,
    _tmp_generated_publication_time,
    _tmp_report_feed_differences,
    check_proxy,
    get_proxy_states,
    is_proxy_available,
    load_content,
    parse_content,
    tmp_compare_feeds,
    update_proxy_states,
)
from ffun.loader.settings import Proxy
from ffun.loader.tests import make
from ffun.parsers.entities import EntryInfo, FeedInfo

_LEGACY_START = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
_LEGACY_END = _LEGACY_START + datetime.timedelta(seconds=2)
_EXTRACTOR_END = _LEGACY_END + datetime.timedelta(seconds=2)
_OLDER = _LEGACY_START - datetime.timedelta(days=1)
_PARSE_TIMES = (_LEGACY_START, _LEGACY_END, _EXTRACTOR_END)


@pytest.fixture()
def legacy_feed() -> FeedInfo:
    return make.fake_legacy_feed(published_at=_OLDER)


class TestUpdateProxyStates:
    @pytest.mark.asyncio
    async def test_nothing_to_update(self) -> None:
        async with TableSizeNotChanged("lr_proxy_states"):
            await update_proxy_states({})

    @pytest.mark.asyncio
    async def test_first_time_updated(self) -> None:
        states = {
            uuid.uuid4().hex: ProxyState.available,
            uuid.uuid4().hex: ProxyState.suspended,
            uuid.uuid4().hex: ProxyState.available,
        }

        async with TableSizeDelta("lr_proxy_states", delta=len(states)):
            await update_proxy_states(states)

        loaded_states = await get_proxy_states(names=list(states.keys()))

        assert loaded_states == states

    @pytest.mark.asyncio
    async def test_second_updated(self) -> None:
        names = [uuid.uuid4().hex for _ in range(4)]

        states = {names[0]: ProxyState.available, names[1]: ProxyState.suspended, names[2]: ProxyState.available}

        await update_proxy_states(states)

        second_states = {
            names[1]: ProxyState.available,
            names[2]: ProxyState.available,
            names[3]: ProxyState.suspended,
        }

        async with TableSizeDelta("lr_proxy_states", delta=1):
            await update_proxy_states(second_states)

        loaded_states = await get_proxy_states(names=names)

        assert loaded_states == {
            names[0]: ProxyState.available,
            names[1]: ProxyState.available,
            names[2]: ProxyState.available,
            names[3]: ProxyState.suspended,
        }


# Most of the functionality are checked in other code
class TestGetProxyStates:
    @pytest.mark.asyncio
    async def test_default_to_available(self) -> None:
        names = [uuid.uuid4().hex for _ in range(4)]

        await update_proxy_states({names[0]: ProxyState.suspended, names[2]: ProxyState.available})

        states = await get_proxy_states(names)

        assert states == {
            names[0]: ProxyState.suspended,
            names[1]: ProxyState.available,
            names[2]: ProxyState.available,
            names[3]: ProxyState.available,
        }


class TestCheckProxy:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(("status", "available"), [(200, True), (503, False)])
    async def test_checks_head_status(self, mocker: MockerFixture, status: int, available: bool) -> None:
        stream = FeedStream(("1.1.1.1", 80), f"HTTP/1.1 {status} Status\r\n\r\n".encode())
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", return_value=stream)

        assert await check_proxy(Proxy(name="direct"), "http://news.example/anchor") == available
        assert stream.sent.startswith(b"HEAD /anchor HTTP/1.1\r\n")

    @pytest.mark.asyncio
    async def test_rejects_private_anchor(self, mocker: MockerFixture) -> None:
        stream = FeedStream(("10.1.1.2", 80))
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", return_value=stream)

        assert not await check_proxy(Proxy(name="direct"), "http://news.example/anchor")
        assert not stream.sent


class TestIsProxyAvailable:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(("second_peer", "available"), [("1.1.1.1", True), ("10.1.1.2", False)])
    async def test_any_available_anchor(self, mocker: MockerFixture, second_peer: str, available: bool) -> None:
        streams: list[FeedStream] = [
            FeedStream(("10.1.1.1", 80)),
            FeedStream((second_peer, 80), b"HTTP/1.1 200 OK\r\n\r\n"),
        ]
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", side_effect=streams)
        anchors = ["http://first.example/", "http://second.example/"]

        assert await is_proxy_available(Proxy(name="direct"), anchors) == available


class TestLoadContent:
    @pytest.mark.asyncio
    async def test_passes_feed_headers_and_proxy(self, mocker: MockerFixture) -> None:
        stream = FeedStream(("10.1.1.2", 80))
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", return_value=stream)

        response = await load_content(
            str_to_absolute_url("http://news.example/feed"),
            Proxy(name="proxy", url="http://proxy.example"),
            headers={"Accept": "application/rss+xml"},
        )

        assert response.content == b"feed"
        assert stream.sent.startswith(b"GET http://news.example/feed HTTP/1.1\r\n")
        assert response.request.headers["Accept"] == "application/rss+xml"

    @pytest.mark.asyncio
    async def test_translates_rejected_redirect_peer(self, mocker: MockerFixture) -> None:
        first = FeedStream(
            ("1.1.1.1", 80),
            b"HTTP/1.1 302 Found\r\nLocation: http://other.example/feed\r\nContent-Length: 0\r\n\r\n",
        )
        second = FeedStream(("10.1.1.2", 80))
        streams: list[FeedStream] = [first, second]
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", side_effect=streams)
        close = mocker.spy(second, "aclose")

        with pytest.raises(errors.LoadError) as error:
            await load_content(str_to_absolute_url("http://news.example/feed"), Proxy(name="direct"))

        assert isinstance(error.value.__cause__, HttpPeerRejected)
        assert error.value.feed_error_code == FeedError.network_peer_rejected
        close.assert_called_once()
        assert not second.sent

    @pytest.mark.asyncio
    async def test_direct_connection_timeout(self, mocker: MockerFixture) -> None:
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", side_effect=httpcore.ConnectTimeout())

        with pytest.raises(errors.LoadError) as error:
            await load_content(str_to_absolute_url("https://news.example/feed"), Proxy(name="direct"))

        assert error.value.feed_error_code == FeedError.network_connection_timeout

    @pytest.mark.asyncio
    async def test_direct_read_error_during_response_body(self, mocker: MockerFixture) -> None:
        stream = FeedStream(("1.1.1.1", 80))
        reads: list[bytes | httpcore.ReadError] = [
            b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\nfe",
            httpcore.ReadError(),
        ]
        mocker.patch.object(stream, "read", side_effect=reads)
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", return_value=stream)

        with pytest.raises(errors.LoadError) as error:
            await load_content(str_to_absolute_url("http://news.example/feed"), Proxy(name="direct"))

        assert isinstance(error.value.__cause__, httpx.ReadError)
        assert error.value.feed_error_code == FeedError.network_read_error

    @pytest.mark.asyncio
    async def test_expected_error(self, respx_mock: MockRouter) -> None:
        respx_mock.get("/test").mock(side_effect=httpx.ConnectTimeout("some message"))

        with capture_logs() as logs:  # type: ignore
            with pytest.raises(errors.LoadError) as expected_error:
                await load_content(
                    url=str_to_absolute_url("http://example.com/test"),
                    proxy=Proxy(name="test", url=None),
                )

        assert expected_error.value.feed_error_code == FeedError.network_connection_timeout

        assert_logs(logs, error_while_loading_feed=0)  # type: ignore
        assert_logs_have_no_errors(logs)  # type: ignore

    @pytest.mark.asyncio
    async def test_unexpected_error(self, respx_mock: MockRouter) -> None:
        respx_mock.get("/test").mock(side_effect=Exception("some message"))

        with capture_logs() as logs:  # type: ignore
            with pytest.raises(errors.LoadError) as expected_error:
                await load_content(
                    url=str_to_absolute_url("http://example.com/test"),
                    proxy=Proxy(name="test", url=None),
                )

        assert expected_error.value.feed_error_code == FeedError.network_unknown

        assert_logs(logs, error_while_loading_feed=1)  # type: ignore
        assert_logs_levels(logs, error_while_loading_feed="error")  # type: ignore


class TestTmpDuplicateEntryIds:
    def test_yields_repeated_ids_in_encounter_order(self, legacy_feed: FeedInfo) -> None:
        first = legacy_feed.entries[0]
        second = first.replace(external_id="/second")
        single = first.replace(external_id="/single")

        entries = [first, second, single, second.replace(title="Repeated"), first]
        assert list(_tmp_duplicate_entry_ids(entries)) == [second.external_id, first.external_id]


class TestTmpGeneratedPublicationTime:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (_LEGACY_START + datetime.timedelta(microseconds=100), True),
            (_LEGACY_START + datetime.timedelta(seconds=1), False),
            (_OLDER + datetime.timedelta(microseconds=100), False),
            (_LEGACY_START.replace(tzinfo=None, microsecond=100), False),
        ],
    )
    def test_checks_precision_and_the_observed_window(self, value: datetime.datetime, expected: bool) -> None:
        assert _tmp_generated_publication_time(value, _LEGACY_START, _LEGACY_END) == expected


class TestTmpFirstChangedEntryField:
    def test_ignores_timestamps_generated_in_their_respective_parse_windows(self, legacy_feed: FeedInfo) -> None:
        entry = legacy_feed.entries[0]
        legacy = entry.replace(published_at=_LEGACY_START + datetime.timedelta(microseconds=100))
        extracted = entry.replace(published_at=_LEGACY_END + datetime.timedelta(microseconds=100))

        assert _tmp_first_changed_entry_field(legacy, extracted, _PARSE_TIMES) is None

    def test_reports_timestamp_changes_when_one_time_is_outside_its_window(self, legacy_feed: FeedInfo) -> None:
        entry = legacy_feed.entries[0]
        legacy = entry.replace(published_at=_LEGACY_START + datetime.timedelta(microseconds=100))
        extracted = entry.replace(published_at=_LEGACY_START + datetime.timedelta(microseconds=200))

        assert _tmp_first_changed_entry_field(legacy, extracted, _PARSE_TIMES) == "published_at"

    def test_reports_distinct_source_dates_inside_the_parse_windows(self, legacy_feed: FeedInfo) -> None:
        entry = legacy_feed.entries[0]
        legacy = entry.replace(published_at=_LEGACY_START + datetime.timedelta(seconds=1))
        extracted = entry.replace(published_at=_LEGACY_END + datetime.timedelta(seconds=1))

        assert _tmp_first_changed_entry_field(legacy, extracted, _PARSE_TIMES) == "published_at"


@pytest.fixture()
def enable_parsers_comparison(mocker: MockerFixture) -> None:
    mocker.patch("ffun.loader.operations.settings.enable_parsers_comparison", True)


class TestTmpCompareFeeds:
    @pytest.fixture()
    def reports(self, mocker: MockerFixture, enable_parsers_comparison: None) -> Mock:
        reports: Mock = mocker.patch("ffun.loader.operations._tmp_report_feed_differences", return_value=None)
        return reports

    def test_skips_comparison_when_disabled(
        self, mocker: MockerFixture, legacy_feed: FeedInfo, sentry_report: tuple[Mock, Mock]
    ) -> None:
        mocker.patch("ffun.loader.operations.settings.enable_parsers_comparison", False)
        _, capture_message = sentry_report

        tmp_compare_feeds(legacy_feed, None)

        capture_message.assert_not_called()

    def test_reports_only_the_first_extractor_duplicate(self, legacy_feed: FeedInfo, reports: Mock) -> None:
        entry = legacy_feed.entries[0]
        later_duplicate = entry.replace(external_id="/a-repeat")
        extracted = legacy_feed.replace(
            url=FeedUrl(str_to_resource_url("https://example.com/changed")),
            title="Different feed",
            entries=[later_duplicate, entry.replace(body="Different body"), entry, later_duplicate],
        )

        tmp_compare_feeds(legacy_feed, extracted)

        details: dict[str, object] = {"duplicate_entry_ids": [entry.external_id]}
        reports.assert_called_once_with(extracted.url, details)

    def test_reports_extractor_duplicates_when_outputs_match(self, legacy_feed: FeedInfo, reports: Mock) -> None:
        entry = legacy_feed.entries[0]
        feed_with_repeats = legacy_feed.replace(entries=[entry, entry])

        tmp_compare_feeds(feed_with_repeats, feed_with_repeats)

        details: dict[str, object] = {"duplicate_entry_ids": [entry.external_id]}
        reports.assert_called_once_with(feed_with_repeats.url, details)

    @pytest.mark.parametrize(
        ("field", "replacement"),
        [
            ("title", "Changed"),
            ("description", "Changed"),
            ("site_url", AbsoluteUrl("https://example.com/changed")),
            ("url", FeedUrl(str_to_resource_url("https://example.com/changed"))),
            ("uid", UrlUid("example.com/changed")),
        ],
    )
    def test_reports_a_changed_feed_field(
        self,
        legacy_feed: FeedInfo,
        reports: Mock,
        field: str,
        replacement: object,
    ) -> None:
        extracted = legacy_feed.replace(**{field: replacement})

        tmp_compare_feeds(legacy_feed, extracted)

        details: dict[str, object] = {"feed_fields": [field]}
        reports.assert_called_once_with(legacy_feed.url, details)

    def test_reports_the_first_feed_field_before_entry_differences(self, legacy_feed: FeedInfo, reports: Mock) -> None:
        extracted = legacy_feed.replace(
            description="Different description",
            title="Different title",
            entries=[legacy_feed.entries[0].replace(title="Different entry title")],
        )

        tmp_compare_feeds(legacy_feed, extracted)

        details: dict[str, object] = {"feed_fields": ["title"]}
        reports.assert_called_once_with(legacy_feed.url, details)

    @pytest.mark.parametrize(
        ("field", "replacement"),
        [
            ("title", "Changed"),
            ("body", "Changed"),
            ("external_url", AbsoluteUrl("https://example.com/changed")),
            ("external_tags", {"different"}),
            ("published_at", _OLDER - datetime.timedelta(hours=1)),
            ("references", [Reference(kind=ReferenceKind.page, url=AbsoluteUrl("https://example.com/about"))]),
        ],
    )
    def test_reports_a_changed_field_for_a_matching_entry(
        self,
        legacy_feed: FeedInfo,
        reports: Mock,
        field: str,
        replacement: object,
    ) -> None:
        changed = legacy_feed.entries[0].replace(**{field: replacement})
        extracted = legacy_feed.replace(entries=[changed])

        tmp_compare_feeds(legacy_feed, extracted)

        details: dict[str, object] = {"entry_fields": {changed.external_id: [field]}}
        reports.assert_called_once_with(legacy_feed.url, details)

    def test_reports_the_first_changed_field_in_the_first_changed_entry(
        self, legacy_feed: FeedInfo, reports: Mock
    ) -> None:
        first = legacy_feed.entries[0]
        second = first.replace(external_id="/second")
        legacy = legacy_feed.replace(entries=[first, second])
        extracted = legacy_feed.replace(
            entries=[first.replace(body="Different body", title="Different title"), second.replace(title="Changed")]
        )

        tmp_compare_feeds(legacy, extracted)

        details: dict[str, object] = {"entry_fields": {first.external_id: ["title"]}}
        reports.assert_called_once_with(legacy_feed.url, details)

    def test_prefers_the_missing_legacy_entry_when_both_ids_are_unmatched(
        self, legacy_feed: FeedInfo, reports: Mock
    ) -> None:
        original = legacy_feed.entries[0]
        old_only = original.replace(external_id="/legacy-only")
        new_only = original.replace(external_id="/extractor-only")
        legacy = legacy_feed.replace(entries=[old_only, original])
        extracted = legacy_feed.replace(entries=[new_only, original])

        tmp_compare_feeds(legacy, extracted)

        details: dict[str, object] = {"missing_entry_ids": [old_only.external_id]}
        reports.assert_called_once_with(legacy_feed.url, details)

    def test_reports_an_extra_entry(self, legacy_feed: FeedInfo, reports: Mock) -> None:
        first = legacy_feed.entries[0]
        extra = first.replace(external_id="/extractor-only")
        extracted = legacy_feed.replace(entries=[first, extra])

        tmp_compare_feeds(legacy_feed, extracted)

        details: dict[str, object] = {"extra_entry_ids": [extra.external_id]}
        reports.assert_called_once_with(legacy_feed.url, details)

    def test_reports_changed_order_for_shared_ids(self, legacy_feed: FeedInfo, reports: Mock) -> None:
        first = legacy_feed.entries[0]
        second = first.replace(external_id="/second")
        legacy = legacy_feed.replace(entries=[first, second])
        extracted = legacy_feed.replace(entries=[second, first])

        tmp_compare_feeds(legacy, extracted)

        details: dict[str, object] = {"reordered_entry_ids": [first.external_id]}
        reports.assert_called_once_with(legacy_feed.url, details)

    @pytest.mark.parametrize("legacy_has_feed", [False, True])
    def test_reports_when_only_one_parser_produces_a_feed(
        self,
        legacy_feed: FeedInfo,
        reports: Mock,
        legacy_has_feed: bool,
    ) -> None:
        legacy = legacy_feed if legacy_has_feed else None
        extracted = None if legacy_has_feed else legacy_feed

        tmp_compare_feeds(legacy, extracted)

        details: dict[str, object] = {"legacy_has_feed": legacy_has_feed, "extractor_has_feed": not legacy_has_feed}
        reports.assert_called_once_with(legacy_feed.url, details)

    def test_does_not_report_when_the_results_match(self, legacy_feed: FeedInfo, reports: Mock) -> None:
        tmp_compare_feeds(legacy_feed, legacy_feed)
        tmp_compare_feeds(None, None)

        reports.assert_not_called()


@pytest.fixture()
def sentry_report(mocker: MockerFixture) -> tuple[Mock, Mock]:
    set_context = Mock()
    scope = SimpleNamespace(set_context=set_context)
    mocker.patch("ffun.loader.operations.sentry_sdk.new_scope", return_value=nullcontext[object](scope))
    capture_message: Mock = mocker.patch("ffun.loader.operations.sentry_sdk.capture_message")
    return set_context, capture_message


class TestTmpReportFeedDifferences:
    def test_sends_details_in_the_sentry_scope(self, legacy_feed: FeedInfo, sentry_report: tuple[Mock, Mock]) -> None:
        set_context, capture_message = sentry_report
        details: dict[str, object] = {"feed_fields": ["title"]}

        _tmp_report_feed_differences(legacy_feed.url, details)

        context: dict[str, object] = {"feed_url": legacy_feed.url, **details}
        set_context.assert_called_once_with("feed_comparison", context)
        capture_message.assert_called_once_with("feed_extractor_mismatch", level="warning")


@pytest.mark.usefixtures("enable_parsers_comparison")
class TestParseContent:
    @pytest.mark.asyncio
    async def test_passes_the_same_input_and_returns_the_exact_legacy_feed(
        self, mocker: MockerFixture, legacy_feed: FeedInfo, sentry_report: tuple[Mock, Mock]
    ) -> None:
        set_context, capture_message = sentry_report
        parse = mocker.patch("ffun.loader.operations.parse_feed", return_value=legacy_feed)
        extract = mocker.patch(
            "ffun.extractors.domain.extract_feed", return_value=legacy_feed.replace(title="Different feed")
        )
        source = SourceUid("example.com")
        content = "<rss />"

        result = await parse_content(content, original_url=legacy_feed.url, source=source)

        assert result is legacy_feed
        parse.assert_called_once_with(content, original_url=legacy_feed.url, source=source)
        extract.assert_awaited_once_with(content, original_url=legacy_feed.url, source=source)
        context: dict[str, object] = {"feed_url": legacy_feed.url, "feed_fields": ["title"]}
        set_context.assert_called_once_with("feed_comparison", context)
        capture_message.assert_called_once_with("feed_extractor_mismatch", level="warning")

    @pytest.mark.asyncio
    async def test_retains_duplicate_entries_and_ignores_generated_timestamp_differences(
        self, mocker: MockerFixture, sentry_report: tuple[Mock, Mock]
    ) -> None:
        set_context, capture_message = sentry_report
        clock = _LEGACY_START

        def tick() -> datetime.datetime:
            nonlocal clock
            clock += datetime.timedelta(microseconds=100)
            return clock

        mocker.patch("ffun.core.utils.now", side_effect=tick)
        feed_url = str_to_resource_url("https://example.com/feed")
        content = """
        <rss version="2.0">
          <channel>
            <title>Articles</title>
            <item><link>/repeat</link><title>First repeated item</title></item>
            <item><link>/article</link><title>Unique item</title></item>
            <item><link>/repeat</link><title>Second repeated item</title></item>
          </channel>
        </rss>
        """

        result = await parse_content(content, original_url=feed_url, source=SourceUid("example.com"))

        assert [entry.title for entry in result.entries] == [
            "First repeated item",
            "Unique item",
            "Second repeated item",
        ]
        set_context.assert_not_called()
        capture_message.assert_not_called()

    @pytest.mark.asyncio
    async def test_returns_the_exact_legacy_feed_when_the_extractor_raises(
        self, mocker: MockerFixture, legacy_feed: FeedInfo, sentry_report: tuple[Mock, Mock]
    ) -> None:
        set_context, capture_message = sentry_report
        mocker.patch("ffun.loader.operations.parse_feed", return_value=legacy_feed)
        mocker.patch("ffun.extractors.domain.extract_feed", side_effect=RuntimeError("Extraction failed"))

        with capture_context_logs() as logs:
            result = await parse_content("<rss />", original_url=legacy_feed.url, source=SourceUid("example.com"))

        assert result is legacy_feed
        set_context.assert_not_called()
        capture_message.assert_not_called()
        assert_logs(logs, error_while_comparing_feed_extractor=1, error_while_parsing_feed=0)
        assert_logs_levels(logs, error_while_comparing_feed_extractor="error")

    @pytest.mark.asyncio
    async def test_returns_the_exact_legacy_feed_when_reporting_raises(
        self, mocker: MockerFixture, legacy_feed: FeedInfo, sentry_report: tuple[Mock, Mock]
    ) -> None:
        _, capture_message = sentry_report
        capture_message.side_effect = RuntimeError("Reporting failed")
        mocker.patch("ffun.loader.operations.parse_feed", return_value=legacy_feed)
        mocker.patch("ffun.extractors.domain.extract_feed", return_value=legacy_feed.replace(title="Different feed"))

        with capture_context_logs() as logs:
            result = await parse_content("<rss />", original_url=legacy_feed.url, source=SourceUid("example.com"))

        assert result is legacy_feed
        capture_message.assert_called_once_with("feed_extractor_mismatch", level="warning")
        assert_logs(logs, error_while_comparing_feed_extractor=1, error_while_parsing_feed=0)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("has_legacy_feed", "error_code"),
        [
            (False, FeedError.parsing_feed_content_not_found),
            (True, FeedError.protocol_no_entries_in_feed),
        ],
    )
    async def test_keeps_legacy_error_codes_when_only_the_extractor_produces_entries(
        self,
        mocker: MockerFixture,
        legacy_feed: FeedInfo,
        sentry_report: tuple[Mock, Mock],
        has_legacy_feed: bool,
        error_code: FeedError,
    ) -> None:
        _, capture_message = sentry_report
        empty_legacy = legacy_feed.replace(entries=list[EntryInfo]()) if has_legacy_feed else None
        mocker.patch("ffun.loader.operations.parse_feed", return_value=empty_legacy)
        mocker.patch("ffun.extractors.domain.extract_feed", return_value=legacy_feed)

        with pytest.raises(errors.LoadError) as expected_error:
            await parse_content("<rss />", original_url=legacy_feed.url, source=SourceUid("example.com"))

        assert expected_error.value.feed_error_code == error_code
        capture_message.assert_called_once_with("feed_extractor_mismatch", level="warning")
