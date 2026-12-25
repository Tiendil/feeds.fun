from collections.abc import Iterable, Mapping
from ipaddress import IPv4Address, IPv6Address, ip_address

import httpcore
import httpx

from ffun.core import logging
from ffun.domain import errors

logger = logging.get_module_logger()


_user_agent: str = "unknown"
_ip_whitelist: frozenset[IPv4Address | IPv6Address] = frozenset()

_accept_encoding_header = "br;q=1.0, zstd;q=0.9, gzip;q=0.8, deflate;q=0.7"


def configure(*, user_agent: str, ip_whitelist: frozenset[IPv4Address | IPv6Address]) -> None:
    global _user_agent, _ip_whitelist
    logger.info("configure_http", user_agent=user_agent)
    _user_agent = user_agent
    _ip_whitelist = ip_whitelist


def get_user_agent() -> str:
    return _user_agent


def _is_allowed_peer(peer: object) -> bool:
    if not isinstance(peer, tuple):
        return False

    socket_address: tuple[object, ...] = peer
    if len(socket_address) < 2 or not isinstance(socket_address[0], str):
        return False

    try:
        address = ip_address(socket_address[0])
    except ValueError:
        return False

    if address in _ip_whitelist:
        return True

    is_site_local = isinstance(address, IPv6Address) and address.is_site_local
    return address.is_global and not address.is_multicast and not address.is_reserved and not is_site_local


class _RestrictedNetworkBackend(httpcore.AnyIOBackend):
    __slots__ = ()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[httpcore.SOCKET_OPTION] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        stream = await super().connect_tcp(
            host, port, timeout=timeout, local_address=local_address, socket_options=socket_options
        )
        # Check the connected peer before httpcore starts TLS or writes HTTP, including on redirects.
        try:
            peer: object = stream.get_extra_info("server_addr")
            if not _is_allowed_peer(peer):
                raise errors.HttpPeerRejected()
        except Exception:
            await stream.aclose()
            raise

        return stream


class _RestrictedTransport(httpx.AsyncHTTPTransport):
    __slots__ = ()

    def __init__(self) -> None:
        # HTTPX 0.28 has no network_backend argument. Set its private _pool here
        # to keep HTTPX's request handling, response streaming and exception mapping.
        self._pool = httpcore.AsyncConnectionPool(
            network_backend=_RestrictedNetworkBackend(), ssl_context=httpx.create_ssl_context(), http2=True
        )


def _client(
    *,
    headers: Mapping[str, str] | None,
    timeout: float | None,
    transport: httpx.AsyncHTTPTransport | None,
) -> httpx.AsyncClient:
    client = httpx.AsyncClient(
        http2=True,
        headers={
            "User-Agent": get_user_agent(),
            "Accept-Encoding": _accept_encoding_header,
            **(headers or {}),
        },
        transport=transport,
        # An explicit transport owns routing, including the choice of proxy.
        trust_env=transport is None,
    )
    if timeout is not None:
        client.timeout = timeout
    return client


def trusted_client(*, headers: Mapping[str, str] | None = None, timeout: float | None = None) -> httpx.AsyncClient:
    """Use only for trusted service URLs. This client allows internal destinations."""
    return _client(headers=headers, timeout=timeout, transport=None)


def untrusted_client(
    *, proxy: str | None = None, headers: Mapping[str, str] | None = None, timeout: float | None = None
) -> httpx.AsyncClient:
    """Use for untrusted URLs.

    Direct requests raise HttpPeerRejected unless the peer IP is public or listed in FFUN_IP_WHITELIST.
    Only pass an administrator-configured proxy that enforces its own destination checks.
    """
    transport = _RestrictedTransport() if proxy is None else httpx.AsyncHTTPTransport(proxy=proxy, http2=True)
    return _client(headers=headers, timeout=timeout, transport=transport)
