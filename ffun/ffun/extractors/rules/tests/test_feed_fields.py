import pytest

from ffun.domain.entities import AbsoluteUrl
from ffun.extractors.entities import (
    FeedDescriptionPiece,
    FeedSiteUrlPiece,
    FeedTitlePiece,
    HtmlPiece,
    LoadBudget,
    XPath,
)
from ffun.extractors.rules.feed_fields import ExtractFeedDescription, ExtractFeedSiteUrl, ExtractFeedTitle
from ffun.extractors.tests import make


class TestExtractFeedTitle:
    def test_transform__emits_the_title(self, article_piece: HtmlPiece) -> None:
        tags = make.tags("result")
        rule = ExtractFeedTitle(xpath=XPath("(//h1)[1]"), output_tags=tags)

        assert list(rule.transform(article_piece)) == [
            FeedTitlePiece(title="First article", tags=tags, remaining_loads=LoadBudget(2))
        ]

    def test_transform__emits_no_piece_when_the_title_is_missing(self, article_piece: HtmlPiece) -> None:
        rule = ExtractFeedTitle(xpath=XPath("//h2"), output_tags=frozenset())

        assert list(rule.transform(article_piece)) == []


class TestExtractFeedDescription:
    def test_transform__emits_the_description(self, article_piece: HtmlPiece) -> None:
        tags = make.tags("result")
        rule = ExtractFeedDescription(xpath=XPath("normalize-space(//p)"), output_tags=tags)

        assert list(rule.transform(article_piece)) == [
            FeedDescriptionPiece(description="Before menu after", tags=tags, remaining_loads=LoadBudget(2))
        ]

    def test_transform__emits_no_piece_when_the_description_is_missing(self, article_piece: HtmlPiece) -> None:
        rule = ExtractFeedDescription(xpath=XPath("//aside"), output_tags=frozenset())

        assert list(rule.transform(article_piece)) == []


class TestExtractFeedSiteUrl:
    def test_transform__resolves_the_site_url_against_the_html_base(self, article_piece: HtmlPiece) -> None:
        rule = ExtractFeedSiteUrl(output_tags=make.tags("result"), xpath=XPath("//link[@rel='canonical']/@href"))

        assert list(rule.transform(article_piece)) == [
            FeedSiteUrlPiece(
                site_url=AbsoluteUrl("https://news.example/stories/first"),
                tags=make.tags("result"),
                remaining_loads=LoadBudget(2),
            )
        ]

    @pytest.mark.parametrize("xpath", [XPath("//link[@rel='home']/@href"), XPath("'mailto:news@news.example'")])
    def test_transform__emits_no_piece_when_the_site_url_is_unusable(
        self, article_piece: HtmlPiece, xpath: XPath
    ) -> None:
        rule = ExtractFeedSiteUrl(xpath=xpath, output_tags=frozenset())

        assert list(rule.transform(article_piece)) == []
