from collections.abc import Iterable

from ffun.extractors import errors
from ffun.extractors.builder import FeedBuilder
from ffun.extractors.entities import (
    DataPiece,
    EntryBodyPiece,
    EntryExternalTagsPiece,
    EntryOrderPiece,
    EntryPublishedAtPiece,
    EntryReferencesPiece,
    EntryTitlePiece,
    FeedDescriptionPiece,
    FeedSiteUrlPiece,
    FeedTitlePiece,
)
from ffun.extractors.rules.base import ExtractionRule


class AddToFeed(ExtractionRule):
    input_type = (
        FeedTitlePiece,
        FeedDescriptionPiece,
        FeedSiteUrlPiece,
        EntryOrderPiece,
        EntryTitlePiece,
        EntryBodyPiece,
        EntryPublishedAtPiece,
        EntryExternalTagsPiece,
        EntryReferencesPiece,
    )

    async def apply(self, piece: DataPiece, feed: FeedBuilder) -> Iterable[DataPiece]:
        match piece:
            case FeedTitlePiece(title=title):
                feed.add_title(title)
            case FeedDescriptionPiece(description=description):
                feed.add_description(description)
            case FeedSiteUrlPiece(site_url=site_url):
                feed.add_site_url(site_url)
            case EntryOrderPiece(external_id=external_id):
                feed.record_feed_entry(external_id)
            case EntryTitlePiece():
                feed.get_or_create(piece.external_id, external_url=piece.external_url).add_title(piece.title)
            case EntryBodyPiece():
                feed.get_or_create(piece.external_id, external_url=piece.external_url).add_body(piece.body)
            case EntryPublishedAtPiece():
                entry = feed.get_or_create(piece.external_id, external_url=piece.external_url)
                entry.add_published_at(piece.published_at)
            case EntryExternalTagsPiece():
                entry = feed.get_or_create(piece.external_id, external_url=piece.external_url)
                entry.add_external_tags(piece.external_tags)
            case EntryReferencesPiece():
                entry = feed.get_or_create(piece.external_id, external_url=piece.external_url)
                entry.add_references(piece.references)
            case _:
                raise errors.UnsupportedDataPiece(rule=type(self).__name__, piece_type=type(piece).__name__)
        return ()
