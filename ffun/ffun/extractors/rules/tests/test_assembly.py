import pytest

from ffun.core.utils import now
from ffun.domain.entities import AbsoluteUrl, EntryExternalId
from ffun.domain.urls import str_to_resource_url
from ffun.extractors.builder import FeedBuilder
from ffun.extractors.entities import (
    EntryBodyPiece,
    EntryExternalTagsPiece,
    EntryOrderPiece,
    EntryPublishedAtPiece,
    EntryReferencesPiece,
    EntryTitlePiece,
    FeedDescriptionPiece,
    FeedSiteUrlPiece,
    FeedTitlePiece,
    UrlPiece,
)
from ffun.extractors.errors import UnsupportedDataPiece
from ffun.extractors.rules.assembly import AddToFeed
from ffun.library.entities import Reference, ReferenceKind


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
    async def test_apply__adds_entry_tags_for_the_external_id(self, feed_builder: FeedBuilder) -> None:
        url = AbsoluteUrl("https://news.example/stories/first")
        external_id = EntryExternalId("/first")
        feed_builder.get_or_create(external_id, external_url=url).add_title("First article")
        piece = EntryExternalTagsPiece(external_id=external_id, external_url=url, external_tags={"city"})

        await AddToFeed().apply(piece, feed_builder)

        (entry,) = feed_builder.build().entries
        assert entry.external_tags == {"city"}

    @pytest.mark.asyncio
    async def test_apply__adds_entry_references_for_the_external_id(self, feed_builder: FeedBuilder) -> None:
        url = AbsoluteUrl("https://news.example/stories/first")
        external_id = EntryExternalId("/first")
        reference = Reference(kind=ReferenceKind.page, url=AbsoluteUrl("https://news.example/related"))
        feed_builder.get_or_create(external_id, external_url=url).add_title("First article")
        piece = EntryReferencesPiece(external_id=external_id, external_url=url, references=[reference])

        await AddToFeed().apply(piece, feed_builder)

        (entry,) = feed_builder.build().entries
        assert entry.references == [reference]

    @pytest.mark.asyncio
    async def test_apply__adds_an_entry_title_for_the_external_id(self, feed_builder: FeedBuilder) -> None:
        url = AbsoluteUrl("https://news.example/stories/first")
        external_id = EntryExternalId("/first")
        piece = EntryTitlePiece(external_id=external_id, external_url=url, title="First article")

        await AddToFeed().apply(piece, feed_builder)
        (entry,) = feed_builder.build().entries

        assert entry.external_id == "/first"
        assert entry.external_url == url
        assert entry.title == "First article"

    @pytest.mark.asyncio
    async def test_apply__adds_an_entry_body_for_the_external_id(self, feed_builder: FeedBuilder) -> None:
        url = AbsoluteUrl("https://news.example/stories/first")
        external_id = EntryExternalId("/first")
        feed_builder.get_or_create(external_id, external_url=url).add_title("First article")
        piece = EntryBodyPiece(external_id=external_id, external_url=url, body="<p>Latest reports</p>")

        await AddToFeed().apply(piece, feed_builder)
        (entry,) = feed_builder.build().entries

        assert entry.body == "<p>Latest reports</p>"

    @pytest.mark.asyncio
    async def test_apply__adds_an_entry_publication_time_for_the_external_id(self, feed_builder: FeedBuilder) -> None:
        url = AbsoluteUrl("https://news.example/stories/first")
        external_id = EntryExternalId("/first")
        feed_builder.get_or_create(external_id, external_url=url).add_title("First article")
        published_at = now()

        piece = EntryPublishedAtPiece(external_id=external_id, external_url=url, published_at=published_at)

        await AddToFeed().apply(piece, feed_builder)
        (entry,) = feed_builder.build().entries

        assert entry.published_at == published_at

    @pytest.mark.asyncio
    async def test_apply__combines_fields_with_the_same_id_across_urls(self, feed_builder: FeedBuilder) -> None:
        external_id = EntryExternalId("/article")
        first_url = AbsoluteUrl("https://news.example/stories/first")
        later_url = AbsoluteUrl("https://news.example/stories/updated")
        rule = AddToFeed()

        await rule.apply(
            EntryTitlePiece(external_id=external_id, external_url=first_url, title="First article"), feed_builder
        )
        await rule.apply(
            EntryBodyPiece(external_id=external_id, external_url=later_url, body="<p>Latest reports</p>"), feed_builder
        )

        (entry,) = feed_builder.build().entries
        assert entry.external_id == "/article"
        assert entry.external_url == first_url
        assert entry.title == "First article"
        assert entry.body == "<p>Latest reports</p>"

    @pytest.mark.asyncio
    async def test_apply__records_feed_order_for_existing_entries(self, feed_builder: FeedBuilder) -> None:
        url = AbsoluteUrl("https://news.example/stories/repeated")
        first_id = EntryExternalId("/first")
        second_id = EntryExternalId("/second")
        feed_builder.get_or_create(second_id, external_url=url).add_title("Second")
        feed_builder.get_or_create(first_id, external_url=url).add_title("First")
        rule = AddToFeed()

        await rule.apply(EntryOrderPiece(external_id=first_id), feed_builder)
        await rule.apply(EntryOrderPiece(external_id=second_id), feed_builder)

        assert [entry.external_id for entry in feed_builder.build().entries] == ["/first", "/second"]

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
