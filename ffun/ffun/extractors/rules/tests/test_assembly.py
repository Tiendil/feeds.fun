import pytest

from ffun.core.utils import now
from ffun.domain.entities import AbsoluteUrl
from ffun.domain.urls import str_to_resource_url
from ffun.extractors.builder import FeedBuilder
from ffun.extractors.entities import (
    EntryBodyPiece,
    EntryPublishedAtPiece,
    EntryTitlePiece,
    FeedDescriptionPiece,
    FeedSiteUrlPiece,
    FeedTitlePiece,
    UrlPiece,
)
from ffun.extractors.errors import UnsupportedDataPiece
from ffun.extractors.rules.assembly import AddToFeed


class TestAddToFeed:
    @pytest.mark.asyncio
    async def test_apply__adds_the_feed_title(self, feed_builder: FeedBuilder) -> None:
        await AddToFeed().apply(FeedTitlePiece(title="City News"), feed_builder)

        assert feed_builder.build().title == "City News"

    @pytest.mark.asyncio
    async def test_apply__adds_the_feed_description(self, feed_builder: FeedBuilder) -> None:
        await AddToFeed().apply(FeedDescriptionPiece(description="Weekly reports"), feed_builder)

        assert feed_builder.build().description == "Weekly reports"

    @pytest.mark.asyncio
    async def test_apply__adds_the_feed_site_url(self, feed_builder: FeedBuilder) -> None:
        site_url = AbsoluteUrl("https://news.example/")

        await AddToFeed().apply(FeedSiteUrlPiece(site_url=site_url), feed_builder)

        assert feed_builder.build().site_url == site_url

    @pytest.mark.asyncio
    async def test_apply__adds_an_entry_title_at_the_piece_url(self, feed_builder: FeedBuilder) -> None:
        url = AbsoluteUrl("https://news.example/stories/first")
        piece = EntryTitlePiece(url=url, title="First article")

        await AddToFeed().apply(piece, feed_builder)
        (entry,) = feed_builder.build().entries

        assert entry.external_url == url
        assert entry.title == "First article"

    @pytest.mark.asyncio
    async def test_apply__adds_an_entry_body_at_the_piece_url(self, feed_builder: FeedBuilder) -> None:
        url = AbsoluteUrl("https://news.example/stories/first")
        feed_builder.get_or_create(url).add_title("First article")
        piece = EntryBodyPiece(url=url, body="<p>Latest reports</p>")

        await AddToFeed().apply(piece, feed_builder)
        (entry,) = feed_builder.build().entries

        assert entry.body == "<p>Latest reports</p>"

    @pytest.mark.asyncio
    async def test_apply__adds_an_entry_publication_time_at_the_piece_url(self, feed_builder: FeedBuilder) -> None:
        url = AbsoluteUrl("https://news.example/stories/first")
        feed_builder.get_or_create(url).add_title("First article")
        published_at = now()

        await AddToFeed().apply(EntryPublishedAtPiece(url=url, published_at=published_at), feed_builder)
        (entry,) = feed_builder.build().entries

        assert entry.published_at == published_at

    @pytest.mark.asyncio
    async def test_apply__emits_no_new_pieces(self, feed_builder: FeedBuilder) -> None:
        pieces = await AddToFeed().apply(FeedTitlePiece(title="City News"), feed_builder)

        assert list(pieces) == []

    @pytest.mark.asyncio
    async def test_apply__rejects_an_unsupported_piece(self, feed_builder: FeedBuilder) -> None:
        piece = UrlPiece(url=str_to_resource_url("https://news.example/"))

        with pytest.raises(UnsupportedDataPiece, match="piece_type=UrlPiece"):
            await AddToFeed().apply(piece, feed_builder)

    def test_matches__rejects_an_unsupported_piece(self) -> None:
        piece = UrlPiece(url=str_to_resource_url("https://news.example/"))

        assert not AddToFeed().matches(piece)
