from collections import deque
from collections.abc import Sequence

from ffun.domain.entities import ResourceUrl, SourceUid
from ffun.extractors import builder, errors
from ffun.extractors.entities import ContentPiece, DataPiece, PieceLimit
from ffun.extractors.rules import base
from ffun.parsers.entities import FeedInfo

# Public import facade for builder types used by custom extraction rules.
EntryBuilder = builder.EntryBuilder
FeedBuilder = builder.FeedBuilder


class Extractor:
    """Process the queue up to a per-extraction piece limit.

    The extractor uses rules and initial pieces in the supplied order.
    """

    __slots__ = ("rules", "max_pieces")

    def __init__(self, rules: Sequence[base.ExtractionRule], *, max_pieces: PieceLimit = PieceLimit(100_000)) -> None:
        if max_pieces < 1:
            raise errors.InvalidPieceLimit(limit=max_pieces)
        self.rules = tuple(rules)
        self.max_pieces = max_pieces

    async def _derive_pieces(self, piece: DataPiece, feed: FeedBuilder) -> list[DataPiece]:
        derived: list[DataPiece] = []
        for rule in self.rules:
            if rule.matches(piece):
                derived.extend(await rule.apply(piece, feed))
        return derived

    async def extract(
        self, feed_url: ResourceUrl, initial_pieces: Sequence[DataPiece], *, source: SourceUid | None = None
    ) -> FeedInfo:
        feed = FeedBuilder(feed_url, source=source)
        pending = deque(initial_pieces)

        for _ in range(self.max_pieces):
            if not pending:
                break
            piece = pending.popleft()
            try:
                # Queue the results only after every rule for this piece has succeeded.
                derived = await self._derive_pieces(piece, feed)
            except errors.SkipPiece:
                continue
            pending.extend(derived)

        if pending:
            raise errors.PieceLimitExceeded(limit=self.max_pieces)

        return feed.build()


async def extract_feed(
    content: bytes | str, original_url: ResourceUrl, source: SourceUid | None = None
) -> FeedInfo | None:
    """Extract feed metadata and entries from an already loaded RSS or Atom document."""
    from ffun.extractors.rules.feed import ParseFeed, channel_rules

    try:
        piece = ContentPiece(url=original_url, content=content)
        channel = ParseFeed(output_tags=frozenset()).parse_content(piece)
        extractor = Extractor(channel_rules())
        return await extractor.extract(original_url, [channel], source=source)
    except errors.InvalidFeed:
        return None
