import xml.etree.ElementTree as ET  # noqa
from typing import Generator

from ffun.domain.entities import FeedUrl, UnknownUrl
from ffun.domain.urls import normalize_classic_unknown_url, to_resource_url, url_to_uid
from ffun.feeds.entities import Feed
from ffun.parsers import errors
from ffun.parsers.entities import FeedInfo


def _extract_body(data: str) -> ET.Element:
    try:
        root = ET.fromstring(data)  # noqa
    except ET.ParseError as e:
        raise errors.OPMLParsingError() from e

    if root.tag != "opml":
        raise errors.OPMLNoRoot()

    body = root.find("body")

    if body is None:
        raise errors.OPMLNoBody()

    return body


def extract_feeds(data: str) -> list[FeedInfo]:
    feeds: list[FeedInfo] = []

    body = _extract_body(data)

    repeated_feeds = extract_feeds_records(body)

    for new_feed in repeated_feeds:
        for saved_feed in feeds:
            if new_feed.url == saved_feed.url:
                break
        else:
            feeds.append(new_feed)

    return feeds


def _extract_rss_feed(outline: ET.Element) -> FeedInfo | None:
    xml_url = outline.attrib.get("xmlUrl")

    if not xml_url or not xml_url.strip():
        raise errors.OPMLNoFeedUrl()

    # TODO: here we may want to detect custom URL schemes from the source of the OPML file
    #       for example, "newsletter:", and make something with them
    url = normalize_classic_unknown_url(UnknownUrl(xml_url))

    if url is None:
        return None

    feed_url = FeedUrl(to_resource_url(url))
    site_url = None

    if "htmlUrl" in outline.attrib:
        site_url = normalize_classic_unknown_url(UnknownUrl(outline.attrib["htmlUrl"]))

    return FeedInfo(
        url=feed_url,
        site_url=site_url,
        # TODO: When an import creates a feed, other subscribers may see the importer's personal label.
        # We should either store subscription titles per user or stop accepting them altogether.
        title=outline.attrib.get("title", "").strip() or outline.attrib.get("text", "").strip(),
        description="",
        entries=[],
        uid=url_to_uid(feed_url),
    )


def extract_feeds_records(body: ET.Element) -> Generator[FeedInfo, None, None]:  # noqa: CCR001
    for outline in body:

        outline_type = outline.attrib.get("type")

        # An untyped outline with a blank xmlUrl may contain nested feeds.
        if outline_type is None and outline.attrib.get("xmlUrl", "").strip():
            outline_type = "rss"

        if outline_type is not None:
            outline_type = outline_type.lower()

        if outline_type == "rss":
            if feed_info := _extract_rss_feed(outline):
                yield feed_info

            continue

        yield from extract_feeds_records(outline)


def create_opml(feeds: list[Feed]) -> str:

    ordered_feeds = list(feeds)
    ordered_feeds.sort(key=lambda feed: feed.title if feed.title is not None else "")

    opml = ET.Element("opml", version="2.0")

    head = ET.SubElement(opml, "head")
    title = ET.SubElement(head, "title")
    title.text = "Your subscriptions in feeds.fun"

    body = ET.SubElement(opml, "body")

    outline = ET.SubElement(body, "outline", {"title": "uncategorized", "text": "uncategorized"})

    for feed in ordered_feeds:
        feed_title = feed.title if feed.title is not None else "unknown"
        ET.SubElement(outline, "outline", {"title": feed_title, "text": feed_title, "type": "rss", "xmlUrl": feed.url})

    return ET.tostring(opml, encoding="utf-8", method="xml").decode("utf-8")  # type: ignore
