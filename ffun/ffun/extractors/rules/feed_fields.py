from collections.abc import Iterable

from ffun.domain.entities import UnknownUrl
from ffun.domain.urls import adjust_external_url
from ffun.extractors import html
from ffun.extractors.entities import DataPiece, FeedDescriptionPiece, FeedSiteUrlPiece, FeedTitlePiece, HtmlPiece
from ffun.extractors.rules.base import HtmlRule


class ExtractFeedTitle(HtmlRule):
    def transform(self, piece: HtmlPiece) -> Iterable[DataPiece]:
        title = html.first_text(piece.element, self.xpath)
        if title is None:
            return ()
        return (FeedTitlePiece(title=title, tags=self.output_tags, remaining_loads=piece.remaining_loads),)


class ExtractFeedDescription(HtmlRule):
    def transform(self, piece: HtmlPiece) -> Iterable[DataPiece]:
        description = html.first_text(piece.element, self.xpath)
        if description is None:
            return ()
        return (
            FeedDescriptionPiece(
                description=description, tags=self.output_tags, remaining_loads=piece.remaining_loads
            ),
        )


class ExtractFeedSiteUrl(HtmlRule):
    def transform(self, piece: HtmlPiece) -> Iterable[DataPiece]:
        href = html.first_text(piece.element, self.xpath)
        if href is None:
            return ()

        site_url = adjust_external_url(UnknownUrl(href), piece.base_url)
        if site_url is None:
            return ()
        return (FeedSiteUrlPiece(site_url=site_url, tags=self.output_tags, remaining_loads=piece.remaining_loads),)
