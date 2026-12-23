import uuid

import pytest

from ffun.core.tests.helpers import assert_compare_xml
from ffun.domain.entities import FeedId, FeedUrl, SourceId
from ffun.domain.urls import str_to_resource_url, url_to_uid
from ffun.feeds.entities import Feed
from ffun.parsers import errors
from ffun.parsers.entities import FeedInfo
from ffun.parsers.opml import _extract_body, create_opml, extract_feeds


class TestCreateOpml:

    def test(self, saved_feed: Feed, another_saved_feed: Feed) -> None:

        feeds = [saved_feed, another_saved_feed]
        feeds.sort(key=lambda feed: feed.title if feed.title is not None else "")

        content = create_opml(feeds)

        expected_content = f'<opml version="2.0"><head><title>Your subscriptions in feeds.fun</title></head><body><outline title="uncategorized" text="uncategorized"><outline title="{feeds[0].title}" text="{feeds[0].title}" type="rss" xmlUrl="{feeds[0].url}" /><outline title="{feeds[1].title}" text="{feeds[1].title}" type="rss" xmlUrl="{feeds[1].url}" /></outline></body></opml>'  # noqa: E501

        assert_compare_xml(content, expected_content.strip())

    def test_does_not_reorder_the_input(self) -> None:
        feeds = [
            Feed(
                id=FeedId(uuid.UUID("00000000-0000-0000-0000-000000000002")),
                source_id=SourceId(uuid.UUID("00000000-0000-0000-0000-000000000010")),
                url=FeedUrl(str_to_resource_url("https://example.com/feed-b")),
                title="Feed B",
                description="",
            ),
            Feed(
                id=FeedId(uuid.UUID("00000000-0000-0000-0000-000000000001")),
                source_id=SourceId(uuid.UUID("00000000-0000-0000-0000-000000000010")),
                url=FeedUrl(str_to_resource_url("https://example.com/feed-a")),
                title="Feed A",
                description="",
            ),
        ]
        original_order = list(feeds)

        content = create_opml(feeds)

        assert feeds == original_order
        assert content.index("Feed A") < content.index("Feed B")


class TestExtractFeeds:

    def test(self, saved_feed: Feed, another_saved_feed: Feed) -> None:
        feeds = [saved_feed, another_saved_feed]
        feeds.sort(key=lambda feed: feed.title if feed.title is not None else "")

        content = create_opml(feeds)

        infos = extract_feeds(content)

        infos.sort(key=lambda info: info.title)

        assert infos[0] == FeedInfo(
            url=feeds[0].url,
            title=feeds[0].title if feeds[0].title is not None else "",
            description="",
            entries=[],
            uid=url_to_uid(feeds[0].url),
        )

        assert infos[1] == FeedInfo(
            url=feeds[1].url,
            title=feeds[1].title if feeds[1].title is not None else "",
            description="",
            entries=[],
            uid=url_to_uid(feeds[1].url),
        )

    def test_opml_with_no_head(self) -> None:
        content = """
<opml version="2.0">
<body>
  <outline text="Subscriptions" title="Subscriptions">
    <outline type="rss" xmlUrl='https://example.com/feed' />
  </outline>
</body>
</opml>
        """

        infos = extract_feeds(content)

        expected_url = FeedUrl(str_to_resource_url("https://example.com/feed"))

        assert len(infos) == 1
        assert infos[0] == FeedInfo(
            url=expected_url,
            title="",
            description="",
            entries=[],
            uid=url_to_uid(expected_url),
        )

    def test_opml_with_no_type_attribute(self) -> None:
        content = """
<opml version="2.0">
<head>
  <title>My Subscriptions</title>
</head>
<body>
  <outline text="Subscriptions" title="Subscriptions">
    <outline xmlUrl='https://example.com/feed' />
  </outline>
</body>
</opml>
        """

        infos = extract_feeds(content)

        expected_url = FeedUrl(str_to_resource_url("https://example.com/feed"))

        assert len(infos) == 1
        assert infos[0] == FeedInfo(
            url=expected_url,
            title="",
            description="",
            entries=[],
            uid=url_to_uid(expected_url),
        )

    def test_opml_deduplicates_feed_urls_with_different_fragments(self) -> None:
        content = """
<opml version="2.0">
<body>
  <outline type="rss" xmlUrl="https://example.com/feed#latest" title="Latest" />
  <outline type="rss" xmlUrl="https://example.com/feed#archive" title="Archive" />
</body>
</opml>
        """

        infos = extract_feeds(content)

        assert [info.title for info in infos] == ["Latest"]

    @pytest.mark.parametrize("title_attribute", ["", 'title=""', 'title="   "'])
    def test_opml_uses_outline_text_when_title_is_missing_or_blank(self, title_attribute: str) -> None:
        content = f"""
<opml version="2.0">
<body>
  <outline type="rss" text="My Feed" {title_attribute} xmlUrl="https://example.com/feed" />
</body>
</opml>
        """

        infos = extract_feeds(content)

        assert [info.title for info in infos] == ["My Feed"]

    def test_opml_prefers_outline_title_over_text(self) -> None:
        content = """
<opml version="2.0">
<body>
  <outline type="rss" text="Feed text" title="Feed title" xmlUrl="https://example.com/feed" />
</body>
</opml>
        """

        infos = extract_feeds(content)

        assert [info.title for info in infos] == ["Feed title"]

    def test_opml_removes_the_feed_url_fragment(self) -> None:
        content = '<opml><body><outline type="rss" xmlUrl="https://example.com/feed#latest" /></body></opml>'

        (info,) = extract_feeds(content)

        assert info.url == "https://example.com/feed"

    def test_opml_keeps_the_feed_url_query(self) -> None:
        content = '<opml><body><outline type="rss" xmlUrl="https://example.com/feed?lang=en" /></body></opml>'

        (info,) = extract_feeds(content)

        assert info.url == "https://example.com/feed?lang=en"

    def test_opml_keeps_the_site_url_fragment(self) -> None:
        content = """
<opml version="2.0">
<body>
  <outline type="rss" xmlUrl="https://example.com/feed" htmlUrl="https://example.com/posts#weekly" />
</body>
</opml>
        """

        (info,) = extract_feeds(content)

        assert info.site_url == "https://example.com/posts#weekly"

    def test_opml_with_wrong_type_case(self) -> None:
        content = """
<opml version="2.0">
<head>
  <title>My Subscriptions</title>
</head>
<body>
  <outline text="Subscriptions" title="Subscriptions">
    <outline type="RsS" xmlUrl='https://example.com/feed' />
  </outline>
</body>
</opml>
        """

        infos = extract_feeds(content)

        expected_url = FeedUrl(str_to_resource_url("https://example.com/feed"))

        assert len(infos) == 1
        assert infos[0] == FeedInfo(
            url=expected_url,
            title="",
            description="",
            entries=[],
            uid=url_to_uid(expected_url),
        )

    def test_opml_with_rss_outline_without_xml_url(self) -> None:
        content = """
<opml version="2.0">
<body>
  <outline type="rss" text="Some feed" title="Some feed" />
</body>
</opml>
        """

        with pytest.raises(errors.OPMLNoFeedUrl):
            extract_feeds(content)

    @pytest.mark.parametrize("xml_url", ["", " "])
    def test_rss_outline_with_blank_xml_url(self, xml_url: str) -> None:
        content = f'<opml><body><outline type="rss" text="Some feed" xmlUrl="{xml_url}" /></body></opml>'

        with pytest.raises(errors.OPMLNoFeedUrl):
            extract_feeds(content)

    @pytest.mark.parametrize("xml_url", ["", " "])
    def test_category_with_blank_xml_url(self, xml_url: str) -> None:
        content = f"""
<opml version="2.0">
<body>
  <outline text="Subscriptions" xmlUrl="{xml_url}">
    <outline type="rss" xmlUrl="https://example.com/feed" />
  </outline>
</body>
</opml>
        """

        (info,) = extract_feeds(content)

        assert info.url == "https://example.com/feed"

    def test_opml_with_nested_rss_outline_without_xml_url(self) -> None:
        content = """
<opml version="2.0">
<body>
  <outline text="Subscriptions" title="Subscriptions">
    <outline type="rss" xmlUrl="https://example.com/feed" />
    <outline type="rss" text="Broken feed" />
  </outline>
</body>
</opml>
        """

        with pytest.raises(errors.MalformedOPML):
            extract_feeds(content)


class TestExtractBody:

    def test_no_content(self) -> None:
        with pytest.raises(errors.OPMLParsingError):
            _extract_body("")

    def test_not_well_formed(self) -> None:
        content = """
<?xml version="1.0" encoding="UTF-8"?>
<root>
    <items>
        <item>
            This line contains an invalid token & here
        </item>
    </items>
</root>
        """.strip()

        with pytest.raises(errors.OPMLParsingError):
            _extract_body(content)

    def test_no_opml_root(self) -> None:
        content = """
        <?xml version="1.0" encoding="UTF-8"?>
        <body>
        <outline text="General News" title="General News">
            <outline type="rss"
                     text="BBC News - World"
                     title="BBC News"
                     xmlUrl="http://feeds.bbci.co.uk/news/rss.xml"
                     htmlUrl="https://www.bbc.com/news"/>
            <outline type="rss"
                     text="The New York Times - Home"
                     title="NYT"
                     xmlUrl="https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml"
                     htmlUrl="https://www.nytimes.com"/>
        </outline>
        </body>
        """.strip()

        with pytest.raises(errors.OPMLNoRoot):
            _extract_body(content)

    def test_no_body(self) -> None:
        content = """
        <?xml version="1.0" encoding="UTF-8"?>
        <opml version="2.0">
        <head>
            <title>My Subscriptions</title>
        </head>
        </opml>
        """.strip()

        with pytest.raises(errors.OPMLNoBody):
            _extract_body(content)

    def test_success(self) -> None:
        content = """
        <?xml version="1.0" encoding="UTF-8"?>
        <opml version="2.0">
        <head>
            <title>My Subscriptions</title>
        </head>
        <body>
            <outline text="General News" title="General News">
                <outline type="rss"
                         text="BBC News - World"
                         title="BBC News"
                         xmlUrl="http://feeds.bbci.co.uk/news/rss.xml"
                         htmlUrl="https://www.bbc.com/news"/>
                <outline type="rss"
                         text="The New York Times - Home"
                         title="NYT"
                         xmlUrl="https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml"
                         htmlUrl="https://www.nytimes.com"/>
            </outline>
        </body>
        </opml>
        """.strip()

        body = _extract_body(content)

        assert body.tag == "body"
