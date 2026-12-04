from collections.abc import Iterable
from typing import cast

import httpx
import pytest
from pytest_mock import MockerFixture
from respx.models import Call
from respx.router import MockRouter

from ffun.core.utils import now
from ffun.domain.entities import AbsoluteUrl, EntryExternalId, SourceUid
from ffun.domain.urls import str_to_resource_url, to_resource_url
from ffun.extractors.domain import Extractor, FeedBuilder
from ffun.extractors.entities import (
    ContentPiece,
    DataPiece,
    EntryTitlePiece,
    FeedTitlePiece,
    LoadBudget,
    PieceLimit,
    UrlPiece,
    XPath,
)
from ffun.extractors.errors import InvalidPieceLimit, PieceLimitExceeded, SkipPiece
from ffun.extractors.rules.assembly import AddToFeed
from ffun.extractors.rules.base import ExtractionRule
from ffun.extractors.rules.entry_fields import ExtractEntryBody, ExtractEntryPublishedAt, ExtractEntryTitle
from ffun.extractors.rules.feed_fields import ExtractFeedDescription, ExtractFeedSiteUrl, ExtractFeedTitle
from ffun.extractors.rules.html import ExtractHtml, ParseHtml, RemoveHtml
from ffun.extractors.rules.urls import LoadUrl
from ffun.extractors.tests import make
from ffun.integrations.tests.helpers import FakeIntegration


class TestExtractor:
    def test_init__uses_the_default_piece_limit(self) -> None:
        assert Extractor(rules=[]).max_pieces == PieceLimit(100_000)

    @pytest.mark.parametrize("max_pieces", [PieceLimit(0), PieceLimit(-1)])
    def test_init__rejects_a_nonpositive_piece_limit(self, max_pieces: PieceLimit) -> None:
        with pytest.raises(InvalidPieceLimit):
            Extractor(rules=[], max_pieces=max_pieces)

    @pytest.mark.asyncio
    async def test_extract__allows_the_queue_to_end_at_the_piece_limit(self) -> None:
        extractor = Extractor(rules=[AddToFeed()], max_pieces=PieceLimit(1))

        feed = await extractor.extract(
            str_to_resource_url("https://news.example/"), [FeedTitlePiece(title="City News")]
        )

        assert feed.title == "City News"

    @pytest.mark.asyncio
    async def test_extract__returns_an_empty_feed_for_an_empty_queue(self) -> None:
        url = str_to_resource_url("https://news.example/")

        feed = await Extractor(rules=[AddToFeed()]).extract(url, [])

        assert feed.entries == []

    @pytest.mark.asyncio
    async def test_extract__applies_every_matching_rule(self) -> None:
        url = AbsoluteUrl("https://news.example/edition/index.html")
        html_tags = make.tags("parsed")
        metadata_tags = make.tags("metadata")
        extractor = Extractor(
            rules=[
                ParseHtml(output_tags=html_tags),
                ExtractFeedTitle(
                    required_tags=html_tags,
                    output_tags=metadata_tags,
                    xpath=XPath("normalize-space(//h1)"),
                ),
                ExtractFeedDescription(required_tags=html_tags, output_tags=metadata_tags, xpath=XPath("//p")),
                ExtractFeedSiteUrl(
                    required_tags=html_tags,
                    output_tags=metadata_tags,
                    xpath=XPath("//link[@rel='home']/@href"),
                ),
                AddToFeed(required_tags=metadata_tags),
            ]
        )

        feed = await extractor.extract(
            to_resource_url(url),
            [
                ContentPiece(
                    url=url,
                    content=(
                        "<html>"
                        '<head><link rel="home" href="../home" /></head>'
                        "<body><h1>City <em>News</em></h1><p>Weekly reports</p></body></html>"
                    ),
                ),
            ],
        )

        assert feed.title == "City News"
        assert feed.description == "Weekly reports"
        assert feed.site_url == "https://news.example/home"

    @pytest.mark.asyncio
    async def test_extract__skips_a_rule_when_a_required_tag_is_missing(self) -> None:
        url = str_to_resource_url("https://news.example/articles")
        rule = AddToFeed(required_tags=make.tags("page", "selected"))
        piece = FeedTitlePiece(title="Unselected title", tags=make.tags("page"))

        feed = await Extractor(rules=[rule]).extract(url, [piece])

        assert feed.title == ""

    @pytest.mark.asyncio
    async def test_extract__discards_buffered_outputs_when_a_rule_skips_its_input(self) -> None:
        class SkipContent(ExtractionRule):
            input_type = ContentPiece

            async def apply(self, piece: DataPiece, feed: FeedBuilder) -> Iterable[DataPiece]:
                raise SkipPiece()

        discard = make.tags("discard")
        parsed = make.tags("parsed")
        url = str_to_resource_url("https://news.example/articles")
        extractor = Extractor(
            rules=[
                ParseHtml(output_tags=parsed),
                SkipContent(required_tags=discard),
                ExtractFeedTitle(required_tags=parsed, output_tags=frozenset(), xpath=XPath("//h1")),
                AddToFeed(),
            ]
        )

        feed = await extractor.extract(
            url,
            [
                ContentPiece(url=url, content="<h1>Discarded</h1>", tags=discard),
                ContentPiece(url=url, content="<h1>Kept</h1>"),
            ],
        )

        assert feed.title == "Kept"

    @pytest.mark.asyncio
    async def test_extract__applies_feed_fields_in_queue_order(self) -> None:
        feed_url = str_to_resource_url("https://news.example/articles")
        extractor = Extractor(rules=[AddToFeed()])

        feed = await extractor.extract(
            feed_url,
            [
                FeedTitlePiece(title="City News"),
                FeedTitlePiece(title="Later title"),
            ],
        )

        assert feed.title == "City News"

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("source", "integration_source"),
        [(None, "news.example"), (SourceUid("configured.example"), "configured.example")],
    )
    async def test_extract__applies_the_feed_source_integration_to_a_generic_entry_piece(
        self, mocker: MockerFixture, source: SourceUid | None, integration_source: str
    ) -> None:
        integration = FakeIntegration([integration_source], [])
        mocker.patch("ffun.integrations.domain.settings.integrations", [integration])
        feed_url = str_to_resource_url("https://news.example/articles")
        entry_url = AbsoluteUrl("https://different.example/first")
        piece = EntryTitlePiece(external_id=EntryExternalId("/first"), external_url=entry_url, title="First article")

        feed = await Extractor(rules=[AddToFeed()]).extract(feed_url, [piece], source=source)

        (entry,) = feed.entries
        assert entry.external_id == "/first"
        assert entry.external_url == entry_url
        assert entry.external_tags == {"fake-plugin"}

    @pytest.mark.asyncio
    async def test_extract__assembles_entry_fields_from_listing_and_article_pages(self) -> None:
        index_url = AbsoluteUrl("https://news.example/edition/index.html")
        first_url = AbsoluteUrl("https://news.example/stories/first")
        published_at = now()
        document_tags = make.tags("document")
        entry_tags = make.tags("entry")
        entry_url_xpath = XPath("//a[@rel='entry']/@href")
        extractor = Extractor(
            rules=[
                ParseHtml(output_tags=document_tags),
                ExtractEntryBody(
                    required_tags=document_tags,
                    output_tags=entry_tags,
                    url_xpath=entry_url_xpath,
                    xpath=XPath("normalize-space(//p)"),
                ),
                ExtractEntryPublishedAt(
                    required_tags=document_tags,
                    output_tags=entry_tags,
                    url_xpath=entry_url_xpath,
                    xpath=XPath("//time/@datetime"),
                ),
                ExtractEntryTitle(required_tags=document_tags, output_tags=entry_tags, xpath=XPath("//main/h1")),
                AddToFeed(required_tags=entry_tags),
            ]
        )

        feed = await extractor.extract(
            to_resource_url(index_url),
            [
                ContentPiece(
                    url=index_url,
                    content=(
                        '<a rel="entry" href="../stories/first">First</a><p>Listing preview</p>'
                        f'<time datetime="{published_at.isoformat()}"></time>'
                    ),
                ),
                ContentPiece(url=first_url, content="<main><h1>First article</h1></main>"),
            ],
        )

        (entry,) = feed.entries
        assert entry.external_id == first_url
        assert entry.external_url == first_url
        assert entry.title == "First article"
        assert entry.body == "Listing preview"
        assert entry.published_at == published_at

    @pytest.fixture()
    def linked_page_extractor(self) -> Extractor:
        return make.linked_page_extractor()

    @pytest.mark.asyncio
    async def test_extract__resolves_a_link_against_the_redirected_page_base(
        self, linked_page_extractor: Extractor, respx_mock: MockRouter
    ) -> None:
        seed = AbsoluteUrl("https://news.example/start")
        index = "https://news.example/edition/index.html"
        story = "https://news.example/edition/stories/first"
        respx_mock.get(seed).mock(return_value=httpx.Response(302, headers={"Location": index}))
        respx_mock.get(index).mock(
            return_value=httpx.Response(200, text='<base href="stories/"><a href="first">First</a>')
        )
        respx_mock.get(story).mock(return_value=httpx.Response(200, text="<article><h1>First</h1></article>"))
        piece = UrlPiece(url=seed, tags=make.tags("crawl"), remaining_loads=LoadBudget(2))

        feed = await linked_page_extractor.extract(to_resource_url(seed), [piece])

        assert [entry.external_url for entry in feed.entries] == [story]

    @pytest.mark.asyncio
    async def test_extract__enforces_the_load_budget_on_each_path(
        self, linked_page_extractor: Extractor, respx_mock: MockRouter
    ) -> None:
        seed = AbsoluteUrl("https://news.example/start")
        first_story = "https://news.example/stories/first"
        second_story = "https://news.example/stories/second"
        index = f'<a href="{first_story}">First</a><a href="{second_story}">Second</a>'
        respx_mock.get(seed).mock(side_effect=[httpx.Response(200, text=index)])
        for story in (first_story, second_story):
            respx_mock.get(story).mock(return_value=httpx.Response(200, text=f'<a href="{seed}">Index</a>'))
        piece = UrlPiece(url=seed, tags=make.tags("crawl"), remaining_loads=LoadBudget(2))

        await linked_page_extractor.extract(to_resource_url(seed), [piece])

        calls = cast(list[Call], respx_mock.calls)
        assert [str(call.request.url) for call in calls] == [seed, first_story, second_story]

    @pytest.mark.asyncio
    async def test_extract__uses_the_resource_url_as_the_feed_url(self) -> None:
        source_url = AbsoluteUrl("https://news.example/index.html?edition=weekly#contents")
        piece = ContentPiece(url=source_url, content="<h1>News</h1>")

        feed = await Extractor(rules=[]).extract(to_resource_url(source_url), [piece])

        assert feed.url == "https://news.example/index.html?edition=weekly"

    @pytest.mark.asyncio
    async def test_extract__keeps_an_entry_url_fragment(self) -> None:
        index_url = AbsoluteUrl("https://news.example/index.html")
        tags = make.tags()
        extractor = Extractor(
            rules=[
                ParseHtml(output_tags=tags),
                ExtractEntryTitle(output_tags=tags, xpath=XPath("//h1"), url_xpath=XPath("//a/@href")),
                AddToFeed(),
            ]
        )
        piece = ContentPiece(url=index_url, content='<h1>Earlier</h1><a href="/earlier#summary">Story</a>')

        feed = await extractor.extract(to_resource_url(index_url), [piece])

        (entry,) = feed.entries
        assert entry.external_id == entry.external_url == "https://news.example/earlier#summary"

    @pytest.mark.asyncio
    async def test_extract__reads_the_html_charset_when_http_has_no_charset(self, respx_mock: MockRouter) -> None:
        url = AbsoluteUrl("https://news.example/index.html")
        title = "News from the café — latest reports"
        content = f'<meta charset="windows-1252"><title>{title}</title>'.encode("windows-1252")
        respx_mock.get(url).mock(
            return_value=httpx.Response(200, headers={"Content-Type": "text/html"}, content=content)
        )
        url_tags = make.tags("url")
        content_tags = make.tags("content")
        document_tags = make.tags("document")
        metadata_tags = make.tags("metadata")
        extractor = Extractor(
            rules=[
                LoadUrl(required_tags=url_tags, output_tags=content_tags),
                ParseHtml(required_tags=content_tags, output_tags=document_tags),
                ExtractFeedTitle(required_tags=document_tags, output_tags=metadata_tags, xpath=XPath("//title")),
                AddToFeed(required_tags=metadata_tags),
            ]
        )

        feed = await extractor.extract(
            to_resource_url(url), [UrlPiece(url=url, tags=url_tags, remaining_loads=LoadBudget(1))]
        )

        assert feed.title == title

    @pytest.mark.asyncio
    async def test_extract__enforces_the_piece_limit_when_fragment_rules_form_a_cycle(self) -> None:
        url = AbsoluteUrl("https://news.example/index.html")
        document_tags = make.tags("document")
        outer_tags = make.tags("outer")
        inner_tags = make.tags("inner")
        extractor = Extractor(
            rules=[
                ParseHtml(output_tags=document_tags),
                ExtractHtml(required_tags=document_tags, output_tags=outer_tags, xpath=XPath("//body/div")),
                ExtractHtml(required_tags=outer_tags, output_tags=inner_tags, xpath=XPath("./div")),
                ExtractHtml(required_tags=inner_tags, output_tags=outer_tags, xpath=XPath("./div")),
            ],
            max_pieces=PieceLimit(4),
        )
        content = "<div>" * 6 + "Nested content" + "</div>" * 6

        with pytest.raises(PieceLimitExceeded):
            await extractor.extract(to_resource_url(url), [ContentPiece(url=url, content=content)])

    @pytest.mark.asyncio
    async def test_extract__keeps_the_original_and_cleaned_html_branches_independent(self) -> None:
        url = AbsoluteUrl("https://news.example/index.html")
        content = """
            <main>
              <article>
                <h2>Story</h2><a href="/story">Link</a>
                <p>Before <span class="housekeeping">Related links</span> after</p>
              </article>
            </main>
        """
        page_tags = make.tags("page")
        document_tags = make.tags("document")
        card_tags = make.tags("card")
        clean_tags = make.tags("clean")
        result_tags = make.tags("result")
        entry_url_xpath = XPath("./a/@href")
        extractor = Extractor(
            rules=[
                ParseHtml(required_tags=page_tags, output_tags=document_tags),
                ExtractHtml(required_tags=document_tags, output_tags=card_tags, xpath=XPath("//main/article")),
                RemoveHtml(
                    required_tags=card_tags, output_tags=clean_tags, xpath=XPath("./p/span[@class='housekeeping']")
                ),
                ExtractFeedTitle(required_tags=card_tags, output_tags=result_tags, xpath=XPath("./p/span")),
                ExtractEntryTitle(
                    required_tags=clean_tags, output_tags=result_tags, url_xpath=entry_url_xpath, xpath=XPath("./h2")
                ),
                ExtractEntryBody(
                    required_tags=clean_tags, output_tags=result_tags, url_xpath=entry_url_xpath, xpath=XPath("./p")
                ),
                AddToFeed(required_tags=result_tags),
            ]
        )

        feed = await extractor.extract(to_resource_url(url), [ContentPiece(url=url, content=content, tags=page_tags)])

        (entry,) = feed.entries
        assert feed.title == "Related links"
        assert entry.body == "<p>Before  after</p>"
