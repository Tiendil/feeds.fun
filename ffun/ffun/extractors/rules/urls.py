from collections.abc import Iterable

from ffun.domain.entities import UnknownUrl
from ffun.domain.urls import normalize_classic_unknown_url
from ffun.extractors import errors
from ffun.extractors.builder import FeedBuilder
from ffun.extractors.entities import ContentPiece, DataPiece, LoadBudget, UrlPiece
from ffun.extractors.rules.base import TransformRule
from ffun.loader import domain as loader


class LoadUrl(TransformRule):
    input_type = UrlPiece

    async def apply(self, piece: DataPiece, feed: FeedBuilder) -> Iterable[DataPiece]:
        assert isinstance(piece, UrlPiece)

        if piece.remaining_loads == 0:
            return ()

        response = await loader.load_content_with_proxies(piece.url)
        response_url = UnknownUrl(str(response.url))
        url = normalize_classic_unknown_url(response_url)
        if url is None:
            raise errors.InvalidLoadedUrl(url=response_url)

        return (
            ContentPiece(
                tags=self.output_tags,
                remaining_loads=LoadBudget(piece.remaining_loads - 1),
                url=url,
                content=response.content,
                encoding=response.charset_encoding,
            ),
        )
