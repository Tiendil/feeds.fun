import pytest

from ffun.domain.entities import AbsoluteUrl
from ffun.extractors.builder import FeedBuilder
from ffun.extractors.entities import ContentPiece, FeedTitlePiece, HtmlPiece, LoadBudget, UrlPiece, XPath
from ffun.extractors.rules.base import ExtractionRule, HtmlRule
from ffun.extractors.rules.feed_fields import ExtractFeedTitle
from ffun.extractors.tests import make


class TestExtractionRule:
    @pytest.fixture()
    def rule(self) -> ExtractionRule:
        return make.load_url_rule()

    def test_matches__accepts_a_piece_with_additional_tags(self, rule: ExtractionRule) -> None:
        piece = UrlPiece(url=AbsoluteUrl("https://news.example/"), tags=make.tags("page", "selected", "extra"))

        assert rule.matches(piece)

    def test_matches__rejects_a_piece_missing_a_required_tag(self, rule: ExtractionRule) -> None:
        piece = UrlPiece(url=AbsoluteUrl("https://news.example/"), tags=make.tags("page"))

        assert not rule.matches(piece)

    def test_matches__rejects_a_piece_of_a_different_type(self, rule: ExtractionRule) -> None:
        piece = ContentPiece(
            url=AbsoluteUrl("https://news.example/"), content="<p>News</p>", tags=make.tags("page", "selected")
        )

        assert not rule.matches(piece)


class TestHtmlRule:
    @pytest.mark.asyncio
    async def test_apply__returns_the_transformation_output(
        self, article_piece: HtmlPiece, feed_builder: FeedBuilder
    ) -> None:
        rule: HtmlRule = ExtractFeedTitle(output_tags=frozenset(), xpath=XPath("(//h1)[1]"))

        assert list(await rule.apply(article_piece, feed_builder)) == [
            FeedTitlePiece(title="First article", remaining_loads=LoadBudget(2))
        ]
