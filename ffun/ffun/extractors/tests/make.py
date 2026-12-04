from ffun.domain.entities import AbsoluteUrl, EntryExternalId, ResourceUrl, SourceUid
from ffun.domain.urls import str_to_absolute_url, str_to_resource_url
from ffun.extractors import html
from ffun.extractors.domain import EntryBuilder, Extractor, FeedBuilder
from ffun.extractors.entities import ExtractionTag, HtmlPiece, LoadBudget, XPath
from ffun.extractors.rules.assembly import AddToFeed
from ffun.extractors.rules.entry_fields import ExtractEntryTitle
from ffun.extractors.rules.html import ExtractUrls, ParseHtml
from ffun.extractors.rules.urls import LoadUrl


def tags(*values: str) -> frozenset[ExtractionTag]:
    return frozenset(ExtractionTag(value) for value in values)


def entry_builder(
    external_id: EntryExternalId, *, external_url: AbsoluteUrl, source: SourceUid | None = None
) -> EntryBuilder:
    return EntryBuilder(external_id, external_url=external_url, source=source)


def feed_builder(url: ResourceUrl = str_to_resource_url("https://news.example/digest/index.html")) -> FeedBuilder:
    return FeedBuilder(url)


def article_piece() -> HtmlPiece:
    url = str_to_absolute_url("https://news.example/digest/index.html")
    markup = (
        '<link rel="canonical" href="first">'
        "<main><article><h1>First article</h1><p>Before <span>menu</span> after</p>"
        '<time datetime="2024-02-29"></time></article><article><h1>Second article</h1></article></main>'
    )
    return HtmlPiece(
        url=url,
        base_url=str_to_absolute_url("https://news.example/stories/"),
        tags=tags("article"),
        remaining_loads=LoadBudget(2),
        element=html.parse_document(markup, url, encoding=None),
    )


def load_url_rule() -> LoadUrl:
    return LoadUrl(required_tags=tags("page", "selected"), output_tags=frozenset())


def linked_page_extractor() -> Extractor:
    crawl_tags = tags("crawl")
    entry_tags = tags("entry")
    return Extractor(
        rules=[
            LoadUrl(required_tags=crawl_tags, output_tags=crawl_tags),
            ParseHtml(required_tags=crawl_tags, output_tags=crawl_tags),
            ExtractUrls(required_tags=crawl_tags, output_tags=crawl_tags, xpath=XPath("//a/@href")),
            ExtractEntryTitle(required_tags=crawl_tags, output_tags=entry_tags, xpath=XPath("//article/h1")),
            AddToFeed(required_tags=entry_tags),
        ]
    )
