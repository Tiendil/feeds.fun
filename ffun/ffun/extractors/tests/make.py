from ffun.domain.urls import str_to_absolute_url, str_to_resource_url
from ffun.extractors import html
from ffun.extractors.domain import (
    AddToFeed,
    ExtractEntryTitle,
    Extractor,
    ExtractUrls,
    FeedBuilder,
    LoadUrl,
    ParseHtml,
)
from ffun.extractors.entities import ExtractionTag, HtmlPiece, LoadBudget


def tags(*values: str) -> frozenset[ExtractionTag]:
    return frozenset(ExtractionTag(value) for value in values)


def feed_builder() -> FeedBuilder:
    return FeedBuilder(str_to_resource_url("https://news.example/digest/index.html"))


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
            ExtractUrls(required_tags=crawl_tags, output_tags=crawl_tags, xpath="//a/@href"),
            ExtractEntryTitle(required_tags=crawl_tags, output_tags=entry_tags, xpath="//article/h1"),
            AddToFeed(required_tags=entry_tags),
        ]
    )
