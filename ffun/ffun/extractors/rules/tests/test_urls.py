import httpx
import pytest
from pytest_mock import MockerFixture
from respx.router import MockRouter

from ffun.domain.entities import AbsoluteUrl
from ffun.extractors.builder import FeedBuilder
from ffun.extractors.entities import ContentPiece, LoadBudget, UrlPiece
from ffun.extractors.errors import InvalidLoadedUrl
from ffun.extractors.rules.urls import LoadUrl
from ffun.extractors.tests import make


class TestLoadUrl:
    @pytest.mark.asyncio
    async def test_apply__returns_raw_content_at_the_normalized_effective_url(
        self, feed_builder: FeedBuilder, respx_mock: MockRouter
    ) -> None:
        url = AbsoluteUrl("https://news.example/start")
        effective_url = "https://news.example/"
        content = "<title>Café News</title>".encode("windows-1252")
        respx_mock.get(url).mock(return_value=httpx.Response(302, headers={"Location": effective_url}))
        respx_mock.get(effective_url).mock(
            return_value=httpx.Response(
                200, content=content, headers={"Content-Type": "text/html; charset=windows-1252"}
            )
        )
        rule = LoadUrl(output_tags=make.tags("response"))

        pieces = list(await rule.apply(UrlPiece(url=url, remaining_loads=LoadBudget(1)), feed_builder))

        assert pieces == [
            ContentPiece(
                url=AbsoluteUrl("https://news.example"),
                content=content,
                encoding="windows-1252",
                tags=make.tags("response"),
                remaining_loads=LoadBudget(0),
            )
        ]

    @pytest.mark.asyncio
    async def test_apply__skips_loading_when_the_budget_is_exhausted(
        self, feed_builder: FeedBuilder, respx_mock: MockRouter
    ) -> None:
        piece = UrlPiece(url=AbsoluteUrl("https://news.example/index.html"), remaining_loads=LoadBudget(0))

        pieces = list(await LoadUrl(output_tags=frozenset()).apply(piece, feed_builder))

        assert pieces == []
        assert not respx_mock.calls

    @pytest.mark.asyncio
    async def test_apply__rejects_a_response_url_that_cannot_be_normalized(
        self, feed_builder: FeedBuilder, mocker: MockerFixture
    ) -> None:
        url = AbsoluteUrl("https://news.example/start")
        response_url = "ftp://news.example/archive"
        response = httpx.Response(200, request=httpx.Request("GET", response_url), text="Story preview")
        mocker.patch("ffun.loader.domain.load_content_with_proxies", return_value=response)
        rule = LoadUrl(output_tags=frozenset())

        with pytest.raises(InvalidLoadedUrl) as raised:
            await rule.apply(UrlPiece(url=url, remaining_loads=LoadBudget(1)), feed_builder)

        assert response_url in str(raised.value)
