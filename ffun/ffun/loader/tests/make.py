import datetime

from ffun.domain.entities import AbsoluteUrl, FeedUrl
from ffun.domain.urls import str_to_resource_url, url_to_uid
from ffun.parsers.entities import FeedInfo
from ffun.parsers.tests.make import fake_entry_info


def fake_legacy_feed(*, published_at: datetime.datetime) -> FeedInfo:
    url = FeedUrl(str_to_resource_url("https://example.com/feed"))
    return FeedInfo(
        url=url,
        uid=url_to_uid(url),
        title="Articles",
        description="A feed of articles",
        site_url=AbsoluteUrl("https://example.com"),
        entries=[
            fake_entry_info(
                external_id="/article",
                external_url=AbsoluteUrl("https://example.com/article"),
                title="Article",
                body="Story",
                external_tags={"news"},
                published_at=published_at,
                references=[],
            )
        ],
    )
