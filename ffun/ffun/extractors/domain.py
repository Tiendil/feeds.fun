from collections import deque
from collections.abc import Sequence

from ffun.domain.entities import ResourceUrl
from ffun.extractors import builder, errors
from ffun.extractors.entities import DataPiece, PieceLimit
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

    def __init__(self, rules: Sequence[base.ExtractionRule], *, max_pieces: PieceLimit = PieceLimit(10_000)) -> None:
        if max_pieces < 1:
            raise errors.InvalidPieceLimit(limit=max_pieces)
        self.rules = tuple(rules)
        self.max_pieces = max_pieces

    async def extract(self, feed_url: ResourceUrl, initial_pieces: Sequence[DataPiece]) -> FeedInfo:
        feed = FeedBuilder(feed_url)
        pending = deque(initial_pieces)

        for _ in range(self.max_pieces):
            if not pending:
                break
            piece = pending.popleft()
            matching_rules = (rule for rule in self.rules if rule.matches(piece))
            for rule in matching_rules:
                pending.extend(await rule.apply(piece, feed))

        if pending:
            raise errors.PieceLimitExceeded(limit=self.max_pieces)

        return feed.build()
