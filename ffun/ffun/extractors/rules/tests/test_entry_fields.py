import datetime

import pytest

from ffun.core.tests.helpers import assert_logs_has_record, capture_logs
from ffun.core.utils import now
from ffun.domain.entities import AbsoluteUrl, EntryExternalId
from ffun.extractors.entities import (
    EntryBodyPiece,
    EntryPublishedAtPiece,
    EntryTitlePiece,
    HtmlPiece,
    LoadBudget,
    XPath,
)
from ffun.extractors.rules.entry_fields import (
    EntryFieldRule,
    ExtractEntryBody,
    ExtractEntryPublishedAt,
    ExtractEntryTitle,
)
from ffun.extractors.tests import make


class TestEntryFieldRule:
    @pytest.mark.parametrize(
        ("url_xpath", "expected_url"),
        [
            (None, "https://news.example/digest/index.html"),
            (XPath("//link[@rel='canonical']/@href"), "https://news.example/stories/first"),
            (XPath("//link[@rel='alternate']/@href"), None),
            (XPath("'mailto:news@news.example'"), None),
        ],
    )
    def test_entry_url__selects_the_entry_url(
        self, article_piece: HtmlPiece, url_xpath: XPath | None, expected_url: str | None
    ) -> None:
        rule: EntryFieldRule = ExtractEntryTitle(
            xpath=XPath("(//h1)[1]"), output_tags=frozenset(), url_xpath=url_xpath
        )

        assert rule.entry_url(article_piece) == expected_url

    def test_transform__emits_the_field_with_the_resolved_url(self, article_piece: HtmlPiece) -> None:
        rule: EntryFieldRule = ExtractEntryTitle(
            xpath=XPath("(//h1)[1]"),
            output_tags=frozenset(),
            url_xpath=XPath("//link[@rel='canonical']/@href"),
        )

        assert list(rule.transform(article_piece)) == [
            EntryTitlePiece(
                external_id=EntryExternalId("https://news.example/stories/first"),
                external_url=AbsoluteUrl("https://news.example/stories/first"),
                title="First article",
                remaining_loads=LoadBudget(2),
            )
        ]

    @pytest.mark.parametrize(
        "url_xpath", [XPath("//link[@rel='alternate']/@href"), XPath("'mailto:news@news.example'")]
    )
    def test_transform__emits_no_piece_when_the_url_is_unusable(
        self, article_piece: HtmlPiece, url_xpath: XPath
    ) -> None:
        rule: EntryFieldRule = ExtractEntryTitle(
            xpath=XPath("(//h1)[1]"), output_tags=frozenset(), url_xpath=url_xpath
        )

        assert list(rule.transform(article_piece)) == []

    def test_transform__emits_no_piece_when_the_field_is_missing(self, article_piece: HtmlPiece) -> None:
        rule: EntryFieldRule = ExtractEntryTitle(xpath=XPath("//h2"), output_tags=frozenset())

        assert list(rule.transform(article_piece)) == []


class TestExtractEntryTitle:
    def test_extract_field__returns_the_title_for_the_given_url(self, article_piece: HtmlPiece) -> None:
        url = AbsoluteUrl("https://news.example/stories/first")
        tags = make.tags("result")
        rule = ExtractEntryTitle(xpath=XPath("(//h1)[1]"), output_tags=tags)

        assert rule.extract_field(article_piece, url) == EntryTitlePiece(
            external_id=EntryExternalId(url),
            external_url=url,
            title="First article",
            tags=tags,
            remaining_loads=LoadBudget(2),
        )

    def test_extract_field__returns_none_when_the_title_is_missing(self, article_piece: HtmlPiece) -> None:
        rule = ExtractEntryTitle(xpath=XPath("//h2"), output_tags=frozenset())

        assert rule.extract_field(article_piece, article_piece.url) is None


class TestExtractEntryBody:
    def test_extract_field__returns_the_body_for_the_given_url(self, article_piece: HtmlPiece) -> None:
        url = AbsoluteUrl("https://news.example/stories/first")
        tags = make.tags("result")
        rule = ExtractEntryBody(xpath=XPath("//p"), output_tags=tags)

        assert rule.extract_field(article_piece, url) == EntryBodyPiece(
            external_id=EntryExternalId(url),
            external_url=url,
            body="<p>Before <span>menu</span> after</p>",
            tags=tags,
            remaining_loads=LoadBudget(2),
        )

    @pytest.mark.parametrize("xpath", [XPath("//aside"), XPath("normalize-space(//aside)")])
    def test_extract_field__returns_none_when_the_body_is_missing(
        self, article_piece: HtmlPiece, xpath: XPath
    ) -> None:
        rule = ExtractEntryBody(xpath=xpath, output_tags=frozenset())

        assert rule.extract_field(article_piece, article_piece.url) is None


class TestExtractEntryPublishedAt:
    @pytest.mark.parametrize("offset", [None, datetime.timezone(datetime.timedelta(hours=2))])
    def test_extract_field__interprets_iso_timestamps(
        self, article_piece: HtmlPiece, offset: datetime.tzinfo | None
    ) -> None:
        timestamp = now().replace(tzinfo=offset)
        rule = ExtractEntryPublishedAt(xpath=XPath(f"'{timestamp.isoformat()}'"), output_tags=frozenset())

        field = rule.extract_field(article_piece, article_piece.url)

        assert field is not None
        assert field.published_at == timestamp.replace(tzinfo=offset or datetime.UTC)
        assert field.published_at.utcoffset() == (offset or datetime.UTC).utcoffset(field.published_at)

    def test_extract_field__interprets_calendar_dates_at_midnight_utc(self, article_piece: HtmlPiece) -> None:
        url = AbsoluteUrl("https://news.example/stories/first")
        tags = make.tags("result")
        rule = ExtractEntryPublishedAt(xpath=XPath("//time/@datetime"), output_tags=tags)

        assert rule.extract_field(article_piece, url) == EntryPublishedAtPiece(
            external_id=EntryExternalId(url),
            external_url=url,
            published_at=datetime.datetime(2024, 2, 29, tzinfo=datetime.UTC),
            tags=tags,
            remaining_loads=LoadBudget(2),
        )

    def test_extract_field__skips_a_missing_timestamp_without_warning(self, article_piece: HtmlPiece) -> None:
        rule = ExtractEntryPublishedAt(xpath=XPath("//meta[@name='missing']/@content"), output_tags=frozenset())

        with capture_logs() as logs:
            field = rule.extract_field(article_piece, article_piece.url)

        assert field is None
        assert logs == []

    def test_extract_field__warns_and_skips_a_malformed_timestamp(self, article_piece: HtmlPiece) -> None:
        url = AbsoluteUrl("https://news.example/stories/first")
        rule = ExtractEntryPublishedAt(xpath=XPath("'unknown'"), output_tags=frozenset())

        with capture_logs() as logs:
            field = rule.extract_field(article_piece, url)

        assert field is None
        assert len(logs) == 1
        assert_logs_has_record(
            logs, "invalid_entry_publication_time", log_level="warning", entry_url=url, published_at="unknown"
        )
