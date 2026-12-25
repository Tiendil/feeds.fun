from collections.abc import Iterator
from ipaddress import ip_address

import httpcore
import httpx
import pytest
from pytest_mock import MockerFixture
from respx.router import MockRouter

from ffun.domain import errors, http
from ffun.domain.tests import make


@pytest.fixture()
def configured_http() -> Iterator[None]:
    previous_user_agent = http._user_agent
    previous_whitelist = http._ip_whitelist
    http.configure(
        user_agent="test-user-agent/1.0",
        ip_whitelist=frozenset(ip_address(ip) for ip in ("10.1.1.1", "::ffff:10.1.1.3", "fd00::1")),
    )
    yield
    http.configure(user_agent=previous_user_agent, ip_whitelist=previous_whitelist)


@pytest.mark.usefixtures("configured_http")
class TestConfigure:
    def test_clears_previous_whitelist(self) -> None:
        assert http._is_allowed_peer(("10.1.1.1", 443))

        http.configure(user_agent="updated", ip_whitelist=frozenset())

        assert not http._is_allowed_peer(("10.1.1.1", 443))


class TestIsAllowedPeer:
    @pytest.mark.parametrize("peer", [("1.1.1.1", 443), ("::ffff:1.1.1.1", 443), ("2606:4700:4700::1111", 443, 0, 0)])
    def test_allows_public_addresses(self, peer: object) -> None:
        assert http._is_allowed_peer(peer)

    @pytest.mark.parametrize(
        "peer",
        [
            None,
            ("1.1.1.1",),
            (b"\x01\x01\x01\x01", 443),
            ("invalid", 443),
            ("0.0.0.0", 443),  # noqa: S104  # The test rejects this peer without binding a socket.
            ("127.0.0.1", 443),
            ("10.1.1.2", 443),
            ("100.64.0.1", 443),
            ("169.254.1.1", 443),
            ("224.0.0.1", 443),
            ("::1", 443),
            ("::ffff:10.1.1.2", 443),
            ("fd00::2", 443),
            ("fec0::1", 443),
            ("ff02::1", 443),
        ],
    )
    def test_rejects_missing_malformed_and_non_public_peers(self, peer: object) -> None:
        assert not http._is_allowed_peer(peer)

    @pytest.mark.usefixtures("configured_http")
    @pytest.mark.parametrize("peer", ["10.1.1.1", "::ffff:10.1.1.3", "fd00::1"])
    def test_allows_a_configured_ip(self, peer: str) -> None:
        assert http._is_allowed_peer((peer, 443))

    @pytest.mark.usefixtures("configured_http")
    @pytest.mark.parametrize("peer", ["::ffff:10.1.1.1", "10.1.1.3"])
    def test_requires_separate_ipv4_and_mapped_ipv6_exceptions(self, peer: str) -> None:
        assert not http._is_allowed_peer((peer, 443))


class TestRestrictedNetworkBackend:
    @pytest.mark.asyncio
    async def test_connect_tcp__returns_the_checked_stream(self, mocker: MockerFixture) -> None:
        stream = make.FeedStream(("1.1.1.1", 443))
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", return_value=stream)
        close = mocker.spy(stream, "aclose")

        assert await http._RestrictedNetworkBackend().connect_tcp("news.example", 443) is stream
        close.assert_not_called()

    @pytest.mark.asyncio
    async def test_connect_tcp__closes_stream_if_peer_is_missing(self, mocker: MockerFixture) -> None:
        stream = make.FeedStream(None)
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", return_value=stream)
        close = mocker.spy(stream, "aclose")

        with pytest.raises(errors.HttpPeerRejected):
            await http._RestrictedNetworkBackend().connect_tcp("news.example", 443)

        close.assert_called_once()

    @pytest.mark.asyncio
    async def test_connect_tcp__closes_stream_if_peer_inspection_fails(self, mocker: MockerFixture) -> None:
        stream = make.FeedStream(("1.1.1.1", 443))
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", return_value=stream)
        mocker.patch.object(stream, "get_extra_info", side_effect=OSError("peer unavailable"))
        close = mocker.spy(stream, "aclose")

        with pytest.raises(OSError, match="peer unavailable"):
            await http._RestrictedNetworkBackend().connect_tcp("news.example", 443)

        close.assert_called_once()


class TestRestrictedTransport:
    @pytest.mark.asyncio
    async def test_handle_async_request__blocks_head_to_private_peer(self, mocker: MockerFixture) -> None:
        stream = make.FeedStream(("10.1.1.2", 80))
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", return_value=stream)

        async with http._RestrictedTransport() as transport:
            with pytest.raises(errors.HttpPeerRejected):
                await transport.handle_async_request(httpx.Request("HEAD", "http://news.example/feed"))

        assert not stream.sent


class TestClient:
    @pytest.mark.asyncio
    async def test_accept_encoding_header(self, respx_mock: MockRouter) -> None:
        respx_mock.get("/test").mock()

        async with http._client(headers=None, timeout=None, transport=None) as client:
            response = await client.get("http://example.com/test")

        expected_encoding = "br;q=1.0, zstd;q=0.9, gzip;q=0.8, deflate;q=0.7"
        assert response.request.headers["Accept-Encoding"] == expected_encoding

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("configured_http")
    async def test_user_agent_header(self, respx_mock: MockRouter) -> None:
        respx_mock.get("/test").mock()

        async with http._client(headers=None, timeout=None, transport=None) as client:
            response = await client.get("http://example.com/test")

        assert response.request.headers["User-Agent"] == "test-user-agent/1.0"


class TestTrustedClient:
    @pytest.mark.parametrize(
        "bytes_content, expected_headers",
        [
            (b"test-response", {}),
            (
                b"\x1f\x8b\x08\x00v\x18Sf\x02\xff+I-.\xd1-J-.\xc8\xcf+N\x05\x00\xfe\xebMu\r\x00\x00\x00",
                {"Content-Encoding": "gzip"},
            ),
            (b"x\x9c+I-.\xd1-J-.\xc8\xcf+N\x05\x00%A\x05]", {"Content-Encoding": "deflate"}),
            (b"(\xb5/\xfd \ri\x00\x00test-response", {"Content-Encoding": "zstd"}),
            (b"\x1b\x0c\x00\xf8\xa5[\xca\xe6\xe8\x84+\xa1\xc66", {"Content-Encoding": "br"}),
        ],
        ids=["plain", "gzip", "deflate", "zstd", "br"],
    )
    @pytest.mark.asyncio
    async def test_compressing_support(
        self, respx_mock: MockRouter, bytes_content: bytes, expected_headers: dict[str, str]
    ) -> None:
        expected_content = "test-response"

        mocked_response = httpx.Response(200, headers=expected_headers, content=bytes_content)

        respx_mock.get("/test").mock(return_value=mocked_response)

        async with http.trusted_client() as client:
            response = await client.get("http://example.com/test")

        assert response.text == expected_content

    @pytest.mark.asyncio
    async def test_allows_private_peer(self, mocker: MockerFixture) -> None:
        stream = make.FeedStream(("10.1.1.2", 80))
        mocker.patch.dict("os.environ", {"no_proxy": "*"})
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", return_value=stream)

        async with http.trusted_client() as client:
            response = await client.get("http://trusted.example/service")

        assert response.content == b"feed"

    @pytest.mark.asyncio
    async def test_applies_request_options(self) -> None:
        async with http.trusted_client(headers={"Accept": "application/json"}, timeout=2.5) as client:
            assert client.headers["Accept"] == "application/json"
            assert client.timeout == httpx.Timeout(2.5)


class TestUntrustedClient:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("proxy_url", "expected_host", "peer"),
        [(None, "news.example", "1.1.1.1"), ("http://proxy.example", "proxy.example", "10.1.1.2")],
    )
    async def test_uses_only_explicitly_configured_proxies(
        self, mocker: MockerFixture, proxy_url: str | None, expected_host: str, peer: str
    ) -> None:
        connected_hosts: list[str] = []

        async def connect(host: str, port: int, **kwargs: object) -> make.FeedStream:
            connected_hosts.append(host)
            return make.FeedStream((peer, port))

        mocker.patch.dict("os.environ", {"http_proxy": "http://implicit.example", "no_proxy": ""})
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", side_effect=connect)

        async with http.untrusted_client(proxy=proxy_url) as client:
            response = await client.get("http://news.example/feed")

        assert connected_hosts == [expected_host]
        assert response.content == b"feed"

    @pytest.mark.asyncio
    async def test_closes_rejected_direct_peer_before_tls(self, mocker: MockerFixture) -> None:
        stream = make.FeedStream(("127.0.0.1", 443))
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", return_value=stream)
        close = mocker.spy(stream, "aclose")
        tls = mocker.spy(stream, "start_tls")

        async with http.untrusted_client() as client:
            with pytest.raises(errors.HttpPeerRejected):
                await client.get("https://news.example/feed")

        close.assert_called_once()
        tls.assert_not_called()
        assert not stream.sent

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("configured_http")
    async def test_allows_whitelisted_peer(self, mocker: MockerFixture) -> None:
        stream = make.FeedStream(("10.1.1.1", 80))
        mocker.patch.object(httpcore.AnyIOBackend, "connect_tcp", return_value=stream)

        async with http.untrusted_client() as client:
            response = await client.get("http://news.example/feed")

        assert response.content == b"feed"

    @pytest.mark.asyncio
    async def test_applies_request_options(self) -> None:
        async with http.untrusted_client(headers={"User-Agent": "custom"}, timeout=3.5) as client:
            assert client.headers["User-Agent"] == "custom"
            assert client.timeout == httpx.Timeout(3.5)
