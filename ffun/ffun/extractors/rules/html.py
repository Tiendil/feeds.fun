from collections.abc import Iterable
from copy import deepcopy

from ffun.domain.entities import ResourceUrl, UnknownUrl
from ffun.domain.urls import adjust_external_url, to_resource_url
from ffun.extractors import html
from ffun.extractors.builder import FeedBuilder
from ffun.extractors.entities import ContentPiece, DataPiece, HtmlPiece, UrlPiece
from ffun.extractors.rules.base import HtmlRule, TransformRule


class ParseHtml(TransformRule):
    input_type = ContentPiece

    async def apply(self, piece: DataPiece, feed: FeedBuilder) -> Iterable[DataPiece]:
        assert isinstance(piece, ContentPiece)

        element = html.parse_document(piece.content, piece.url, piece.encoding)
        base_href = html.first_text(element, "(//head/base[@href])[1]/@href")
        base_url = piece.url
        if base_href is not None:
            base_url = adjust_external_url(UnknownUrl(base_href), piece.url) or piece.url
        return (
            HtmlPiece(
                tags=self.output_tags,
                remaining_loads=piece.remaining_loads,
                url=piece.url,
                base_url=base_url,
                element=element,
            ),
        )


class RemoveHtml(HtmlRule):
    def transform(self, piece: HtmlPiece) -> Iterable[DataPiece]:
        cleaned_piece = piece.replace(tags=self.output_tags)
        element = cleaned_piece.element
        matches = list(html.select_elements(element, self.xpath))

        if any(match is element for match in matches):
            return ()

        for match in matches:
            match.drop_tree()

        return (cleaned_piece,)


class ExtractHtml(HtmlRule):
    def transform(self, piece: HtmlPiece) -> Iterable[DataPiece]:
        for element in html.select_elements(piece.element, self.xpath):
            yield piece.replace(tags=self.output_tags, element=deepcopy(element))


class ExtractUrls(HtmlRule):
    def transform(self, piece: HtmlPiece) -> Iterable[DataPiece]:  # noqa: CCR001
        seen: set[ResourceUrl] = set()
        for result in html.select(piece.element, self.xpath):
            if not isinstance(result, str) or not result.strip():
                continue
            url = adjust_external_url(UnknownUrl(result), piece.base_url)
            if url is None:
                continue

            resource_url = to_resource_url(url)
            if resource_url not in seen:
                seen.add(resource_url)
                yield UrlPiece(url=resource_url, tags=self.output_tags, remaining_loads=piece.remaining_loads)
