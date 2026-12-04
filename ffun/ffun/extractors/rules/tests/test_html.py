import pytest

from ffun.domain.entities import AbsoluteUrl
from ffun.extractors import html
from ffun.extractors.builder import FeedBuilder
from ffun.extractors.entities import ContentPiece, HtmlPiece, LoadBudget, UrlPiece, XPath
from ffun.extractors.rules.html import ExtractHtml, ExtractUrls, ParseHtml, RemoveHtml
from ffun.extractors.tests import make


class TestParseHtml:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("base_markup", "expected_base_url"),
        [
            ("", "https://news.example/digest/index.html"),
            ('<base href="stories/"><base href="/other/">', "https://news.example/digest/stories/"),
            ('<base href="mailto:news@news.example">', "https://news.example/digest/index.html"),
        ],
    )
    async def test_apply__chooses_the_html_base(
        self, feed_builder: FeedBuilder, base_markup: str, expected_base_url: str
    ) -> None:
        url = AbsoluteUrl("https://news.example/digest/index.html")
        source = ContentPiece(
            url=url, content=f"<head>{base_markup}<title>City News</title></head>", remaining_loads=LoadBudget(2)
        )
        rule = ParseHtml(output_tags=make.tags("document"))

        (piece,) = await rule.apply(source, feed_builder)

        assert isinstance(piece, HtmlPiece)
        assert piece.url == url
        assert piece.base_url == expected_base_url
        assert piece.tags == frozenset({"document"})
        assert piece.remaining_loads == 2
        assert html.first_text(piece.element, "//title") == "City News"

    @pytest.mark.asyncio
    async def test_apply__parses_decoded_xhtml_with_an_encoding_declaration(self, feed_builder: FeedBuilder) -> None:
        url = AbsoluteUrl("https://news.example/index.html")
        content = (
            '<?xml version="1.0" encoding="windows-1252"?>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Café News</title></head></html>'
        )

        (piece,) = await ParseHtml(output_tags=frozenset()).apply(ContentPiece(url=url, content=content), feed_builder)

        assert isinstance(piece, HtmlPiece)
        assert html.first_text(piece.element, "//title") == "Café News"


class TestRemoveHtml:
    @pytest.mark.parametrize(
        ("xpath", "expected_text"),
        [(XPath("//span"), "Before  after"), (XPath("//aside"), "Before menu after")],
    )
    def test_transform__removes_matches_on_a_copy(
        self, article_piece: HtmlPiece, xpath: XPath, expected_text: str
    ) -> None:
        rule = RemoveHtml(xpath=xpath, output_tags=make.tags("clean"))

        (piece,) = rule.transform(article_piece)

        assert isinstance(piece, HtmlPiece)
        assert html.first_text(piece.element, "//p") == expected_text
        assert html.first_text(article_piece.element, "//p") == "Before menu after"
        assert piece.tags == frozenset({"clean"})
        assert piece.remaining_loads == article_piece.remaining_loads

    def test_transform__emits_no_piece_when_removing_the_root(self, article_piece: HtmlPiece) -> None:
        rule = RemoveHtml(xpath=XPath("/html"), output_tags=frozenset())

        assert list(rule.transform(article_piece)) == []


class TestExtractHtml:
    def test_transform__emits_matching_elements_in_document_order(self, article_piece: HtmlPiece) -> None:
        rule = ExtractHtml(xpath=XPath("//article"), output_tags=make.tags("fragment"))

        first, second = rule.transform(article_piece)

        assert isinstance(first, HtmlPiece)
        assert isinstance(second, HtmlPiece)
        assert html.first_text(first.element, ".//h1") == "First article"
        assert html.first_text(second.element, ".//h1") == "Second article"
        assert first.tags == second.tags == frozenset({"fragment"})
        assert first.remaining_loads == second.remaining_loads == article_piece.remaining_loads

    def test_transform__copies_the_selected_element(self, article_piece: HtmlPiece) -> None:
        rule = ExtractHtml(xpath=XPath("(//article)[1]"), output_tags=frozenset())
        (piece,) = rule.transform(article_piece)
        assert isinstance(piece, HtmlPiece)

        next(html.select_elements(piece.element, ".//h1")).drop_tree()

        assert html.first_text(piece.element, ".//h1") is None
        assert html.first_text(article_piece.element, "(//h1)[1]") == "First article"

    def test_transform__emits_no_pieces_for_scalar_matches(self, article_piece: HtmlPiece) -> None:
        rule = ExtractHtml(xpath=XPath("//h1/text()"), output_tags=frozenset())

        assert list(rule.transform(article_piece)) == []


class TestExtractUrls:
    def test_transform__resolves_a_relative_url_against_the_page_base(self, article_piece: HtmlPiece) -> None:
        rule = ExtractUrls(xpath=XPath("'first'"), output_tags=make.tags("link"))

        assert list(rule.transform(article_piece)) == [
            UrlPiece(
                url=AbsoluteUrl("https://news.example/stories/first"),
                tags=make.tags("link"),
                remaining_loads=LoadBudget(2),
            )
        ]

    def test_transform__repairs_a_bare_hostname(self, article_piece: HtmlPiece) -> None:
        rule = ExtractUrls(xpath=XPath("'archive.com'"), output_tags=frozenset())

        assert list(rule.transform(article_piece)) == [
            UrlPiece(url=AbsoluteUrl("https://archive.com"), remaining_loads=LoadBudget(2))
        ]

    def test_transform__deduplicates_fragment_variants(self, article_piece: HtmlPiece) -> None:
        rule = ExtractUrls(
            xpath=XPath('("https://news.example/first#latest", "https://news.example/first#archive")'),
            output_tags=frozenset(),
        )

        assert list(rule.transform(article_piece)) == [
            UrlPiece(url=AbsoluteUrl("https://news.example/first"), remaining_loads=LoadBudget(2))
        ]

    @pytest.mark.parametrize("xpath", [XPath("'mailto:news@news.example'"), XPath("42"), XPath("''"), XPath("'  '")])
    def test_transform__skips_an_unusable_result(self, article_piece: HtmlPiece, xpath: XPath) -> None:
        rule = ExtractUrls(xpath=xpath, output_tags=frozenset())

        assert list(rule.transform(article_piece)) == []
