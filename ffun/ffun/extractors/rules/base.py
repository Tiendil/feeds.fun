from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import ClassVar

from ffun.core.entities import BaseEntity
from ffun.extractors.builder import FeedBuilder
from ffun.extractors.entities import DataPiece, ExtractionTag, HtmlPiece, XPath


class ExtractionRule(BaseEntity, ABC):
    """An executable extraction step that selects pieces by type and required tags."""

    input_type: ClassVar[type[DataPiece] | tuple[type[DataPiece], ...]] = DataPiece
    required_tags: frozenset[ExtractionTag] = frozenset()

    def matches(self, piece: DataPiece) -> bool:
        return isinstance(piece, self.input_type) and self.required_tags <= piece.tags

    @abstractmethod
    async def apply(self, piece: DataPiece, feed: FeedBuilder) -> Iterable[DataPiece]:
        """Process a piece accepted by `matches()` and return any derived pieces for the queue.

        Derived pieces inherit the input's load budget unless the rule loads a URL.
        """


class TransformRule(ExtractionRule):
    """An extraction rule with configured output tags for derived pieces."""

    output_tags: frozenset[ExtractionTag]


class HtmlRule(TransformRule):
    """A base for rules that select or transform HTML pieces using XPath."""

    input_type = HtmlPiece
    xpath: XPath

    async def apply(self, piece: DataPiece, feed: FeedBuilder) -> Iterable[DataPiece]:
        assert isinstance(piece, HtmlPiece)
        return self.transform(piece)

    @abstractmethod
    def transform(self, piece: HtmlPiece) -> Iterable[DataPiece]:
        """Return the data pieces selected or constructed from the HTML context."""
