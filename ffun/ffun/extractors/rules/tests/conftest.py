import pytest

from ffun.extractors.builder import FeedBuilder
from ffun.extractors.entities import HtmlPiece
from ffun.extractors.tests import make


@pytest.fixture()
def feed_builder() -> FeedBuilder:
    return make.feed_builder()


@pytest.fixture()
def article_piece() -> HtmlPiece:
    return make.article_piece()
