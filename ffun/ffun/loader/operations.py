import asyncio
import datetime
import ssl
from collections.abc import Iterator
from itertools import zip_longest
from typing import Mapping

import anyio
import h2
import httpx
import sentry_sdk
from pypika import PostgreSQLQuery
from pypika import functions as pypika_fn

from ffun.core import logging, utils
from ffun.core.postgresql import execute
from ffun.domain import http
from ffun.domain.entities import AbsoluteUrl, ResourceUrl, SourceUid
from ffun.domain.errors import HttpPeerRejected
from ffun.feeds.entities import FeedError
from ffun.loader import errors
from ffun.loader.entities import ProxyState
from ffun.loader.settings import Proxy, settings
from ffun.parsers import entities as p_entities
from ffun.parsers.domain import parse_feed

logger = logging.get_module_logger()


_load_semaphor = asyncio.Semaphore(settings.max_concurrent_http_requests)

_ParseTimes = tuple[datetime.datetime, datetime.datetime, datetime.datetime]


async def load_content(  # noqa: CFQ001, CCR001, C901 # pylint: disable=R0912, R0915
    url: AbsoluteUrl,
    proxy: Proxy,
    semaphore: asyncio.Semaphore = _load_semaphor,
    headers: Mapping[str, str] | None = None,
) -> httpx.Response:
    error_code = FeedError.network_unknown

    log = logger.bind(url=url, proxy=proxy.name, function="load_content")

    try:
        log.info("loading_feed")

        async with semaphore:
            async with http.untrusted_client(proxy=proxy.url, headers=headers) as client:
                response = await client.get(url, follow_redirects=True)

    except HttpPeerRejected as e:
        log.warning("feed_peer_rejected")
        raise errors.LoadError(feed_error_code=FeedError.network_peer_rejected) from e

    # This long list of exceptions works as a knowledge base for possible errors
    # Later we may want to:
    # - add some smart handling for some errors
    # - build a dashboard to monitor errors and react on their spikes
    except httpx.LocalProtocolError as e:
        message = str(e)

        if any(
            m in message
            for m in [
                # It is strange that the same error is raised
                # as LocalProtocolError and ProtocolError and h2.ProtocolError
                "Invalid input ConnectionInputs.RECV_DATA in state ConnectionState.CLOSED",
                "Invalid input ConnectionInputs.RECV_PING in state ConnectionState.CLOSED",
            ]
        ):
            # Normally, httpx.LocalProtocolError is a client error
            # but in that cases it is more likely that server closed connection too early
            # and, thus, caused the client error
            log.warning("network_server_closed_connection_too_early")
            error_code = FeedError.network_server_closed_connection_too_early
        elif "InvalidBodyLengthError" in message:
            log.warning("network_body_length_error")
            error_code = FeedError.network_body_length_error
        else:
            log.exception("local_protocol_error_while_loading_feed")

        raise errors.LoadError(feed_error_code=error_code) from e
    except httpx.RemoteProtocolError as e:
        message = str(e)

        if "illegal request line" in message:
            # TODO: at least part of such errors are caused by wrong HTTP protocol
            #       for example `http://gopractice.ru/feed/` tries to redirect to use HTTP/0.9
            log.warning("network_illegal_request_line")
            error_code = FeedError.network_illegal_request_line
        elif "illegal header line" in message:
            log.warning("network_illegal_header_line")
            error_code = FeedError.network_illegal_header_line
        elif "Server disconnected without sending a response" in message:
            log.warning("network_disconection_without_response")
            error_code = FeedError.network_disconection_without_response
        elif "peer closed connection without sending complete message body" in message:
            log.warning("network_received_unkomplete_body")
            error_code = FeedError.network_received_unkomplete_body
        elif "Invalid URL in location header" in message:
            # Handle some incorrect redirects, for example, caused by the Great China Firewall
            # in the case of GCF you can see the "fzyujing" in new location, but it does not returned by httpx
            # => we just check the base message
            # Details: https://chatgpt.com/share/6855377e-4828-800d-a4cb-1ea924cd6286
            log.warning("network_wrong_redirect")
            error_code = FeedError.network_wrong_redirect
        elif "Receive buffer too long" in message:
            # HTTPX does not allow configuring the buffer size
            # We may want to increase it in the future, when HTTPX will allow it
            log.warning("network_receive_buffer_too_long")
            error_code = FeedError.network_receive_buffer_too_long
        elif "Server disconnected" in message:
            log.warning("network_server_disconnected")
            error_code = FeedError.network_server_disconnected
        elif "StreamReset" in message:
            # This is HTTP/2 specific error
            # It appeared after HTTPX was updated, and the support of HTTP/2 was turned on
            # There are quite a lot of such errors (~1000 in a week)
            # But it seems they are random (feeds with errors loaded successfully later)
            # => we should monitor the situation, maybe it will be fixed in the future HTTPX releases
            # Also, this error may be caused by our protocol-loop logic.
            log.warning("network_server_reset_http2_stream")
            error_code = FeedError.network_server_reset_http2_stream
        elif "ConnectionTerminated" in message:
            # This is HTTP/2 specific error
            # It appeared after HTTPX was updated, and the support of HTTP/2 was turned on
            # There are quite a lot of such errors (~100 in a week)
            # Currently, all such errors are with error_code:0 => we may just reconnect later
            # Also, it seems they are caused by our protocol-loop logic.
            log.warning("network_server_terminated_connection")
            error_code = FeedError.network_server_terminated_connection
        else:
            log.exception("remote_protocol_error_while_loading_feed")

        raise errors.LoadError(feed_error_code=error_code) from e

    except httpx.ProtocolError as e:
        message = str(e)

        if any(
            m in message
            for m in [
                # It is strange that the same error is raised
                # as LocalProtocolError and ProtocolError and h2.ProtocolError
                "Invalid input ConnectionInputs.RECV_DATA in state ConnectionState.CLOSED",
            ]
        ):
            log.warning("network_server_closed_connection_too_early")
            error_code = FeedError.network_server_closed_connection_too_early
        else:
            log.exception("protocol_error_while_loading_feed")

        raise errors.LoadError(feed_error_code=error_code) from e

    except httpx.ReadError as e:
        message = str(e)

        if message == "":
            error_code = FeedError.network_read_error
            log.warning("network_read_error")
        else:
            log.exception("unknown_read_error_while_loading_feed")

        raise errors.LoadError(feed_error_code=error_code) from e

    except httpx.WriteError as e:
        message = str(e)

        if message == "":
            error_code = FeedError.network_write_error
            log.warning("network_write_error")
        else:
            log.exception("unknown_write_error_while_loading_feed")

        raise errors.LoadError(feed_error_code=error_code) from e

    except httpx.ConnectError as e:
        message = str(e)

        if "[Errno -2]" in message:
            log.warning("network_name_or_service_not_known")
            error_code = FeedError.network_name_or_service_not_known
        elif "[Errno -3]" in message:
            log.warning("network_temporary_failure_in_name_resolution")
            error_code = FeedError.network_temporary_failure_in_name_resolution
        elif "[Errno -5]" in message:
            log.warning("no_address_associated_with_hostname")
            error_code = FeedError.network_no_address_associated_with_hostname
        elif message == "":
            log.warning("undetected_connection_error")
            error_code = FeedError.network_undetected_connection_error
        elif message == "All connection attempts failed":
            log.warning("network_all_connection_attempts_failed")
            error_code = FeedError.network_all_connection_attempts_failed
        elif "[SSL" in message:
            # catch all SSL errors
            log.warning("network_ssl_connection_error")
            error_code = FeedError.network_ssl_connection_error
        else:
            log.exception("connection_error_while_loading_feed")

        raise errors.LoadError(feed_error_code=error_code) from e

    except ssl.SSLError as e:
        # TODO: it is possible, that httpx started to wrap ssl errors into httpx.ConnectError
        #       for example, see CERTIFICATE_VERIFY_FAILED.
        #       If it is true, we may remove this block
        log.warning("network_certificate_verify_failed")
        error_code = FeedError.network_ssl_connection_error
        raise errors.LoadError(feed_error_code=error_code) from e

    except ssl.SSLCertVerificationError as e:
        message = str(e)

        # TODO: it is possible, that httpx started to wrap ssl errors into httpx.ConnectError
        #       for example, see CERTIFICATE_VERIFY_FAILED.
        #       If it is true, we may remove this block
        if "CERTIFICATE_VERIFY_FAILED" in message:
            log.warning("network_certificate_verify_failed")
            error_code = FeedError.network_certificate_verify_failed
        else:
            log.exception("ssl_cert_verification_error_while_loading_feed")

        raise errors.LoadError(feed_error_code=error_code) from e

    except httpx.ConnectTimeout as e:
        log.warning("network_connect_timeout")
        error_code = FeedError.network_connection_timeout
        raise errors.LoadError(feed_error_code=error_code) from e

    except httpx.ReadTimeout as e:
        log.warning("network_read_timeout")
        error_code = FeedError.network_read_timeout
        raise errors.LoadError(feed_error_code=error_code) from e

    except httpx.UnsupportedProtocol as e:
        log.warning("network_unsupported_protocol")
        error_code = FeedError.network_unsupported_protocol
        raise errors.LoadError(feed_error_code=error_code) from e

    except httpx.TooManyRedirects as e:
        log.warning("network_too_many_redirects")
        error_code = FeedError.network_too_many_redirects
        raise errors.LoadError(feed_error_code=error_code) from e

    except anyio.EndOfStream as e:
        log.warning("server_breaks_connection")
        error_code = FeedError.network_server_breaks_connection
        raise errors.LoadError(feed_error_code=error_code) from e

    except httpx.ProxyError as e:
        message = str(e)

        if message.startswith("502 Could not resolve host"):
            log.warning("proxy_could_not_resolve_host")
            error_code = FeedError.proxy_could_not_resolve_host
        elif "TUN_ERR" in message and "ECONNREFUSED" in message:
            log.warning("proxy_connection_refused")
            error_code = FeedError.proxy_connection_refused
        elif "TUN_ERR" in message and "EHOSTUNREACH" in message:
            log.warning("proxy_no_route_to_host")
            error_code = FeedError.proxy_no_route_to_host
        elif "TUN_ERR" in message and "DNS resolution failed" in message:
            log.warning("proxy_dns_resolution_failed")
            error_code = FeedError.proxy_dns_resolution_failed
        elif "400" in message:
            log.warning("proxy_connection_400")
            error_code = FeedError.proxy_connection_400
        elif "403" in message:
            log.warning("proxy_connection_403")
            error_code = FeedError.proxy_connection_403
        elif "429" in message:
            log.warning("proxy_connection_429")
            error_code = FeedError.proxy_connection_429
        elif "502" in message:
            log.warning("proxy_connection_502")
            error_code = FeedError.proxy_connection_502
        else:
            log.exception("unknown_proxy_error_while_loading_feed")

        raise errors.LoadError(feed_error_code=error_code) from e

    except httpx.DecodingError as e:
        log.warning("network_decoding_error")
        error_code = FeedError.network_decoding_error
        raise errors.LoadError(feed_error_code=error_code) from e

    # It looks like httpx does not catch all h2.ProtocolError exceptions
    # most likely it is specific to HTTP/2 implementation in httpx
    except h2.exceptions.ProtocolError as e:
        message = str(e)

        if any(
            m in message
            for m in [
                # It is strange that the same error is raised
                # as LocalProtocolError and ProtocolError and h2.ProtocolError
                "Invalid input ConnectionInputs.RECV_DATA in state ConnectionState.CLOSED",
            ]
        ):
            log.warning("network_server_closed_connection_too_early")
            error_code = FeedError.network_server_closed_connection_too_early
        else:
            log.exception("protocol_error_while_loading_feed")

        raise errors.LoadError(feed_error_code=error_code) from e

    except Exception as e:
        log.exception("error_while_loading_feed")
        raise errors.LoadError(feed_error_code=error_code) from e

    if response.status_code != 200:
        log.warning("network_non_200_status_code", status_code=response.status_code)
        error_code = FeedError.network_non_200_status_code
        raise errors.LoadError(feed_error_code=error_code)

    log.info("feed_loaded", url=url, proxy=proxy.name)

    return response


# TODO: tests
async def decode_content(response: httpx.Response) -> str:
    error_code = FeedError.parsing_base_error

    encoding = response.encoding or "utf-8"

    try:
        return response.content.decode(encoding)
    except UnicodeDecodeError as e:
        logger.warning("unicode_decode_error_while_decoding_feed")
        error_code = FeedError.parsing_unicode_decode_error
        raise errors.LoadError(feed_error_code=error_code) from e
    except Exception as e:
        logger.exception("error_while_decoding_feed")
        raise errors.LoadError(feed_error_code=error_code) from e


def _tmp_duplicate_entry_ids(entries: list[p_entities.EntryInfo]) -> Iterator[str]:
    seen: set[str] = set()
    for entry in entries:
        if entry.external_id in seen:
            yield entry.external_id
        else:
            seen.add(entry.external_id)


def _tmp_generated_publication_time(
    value: datetime.datetime, started_at: datetime.datetime, finished_at: datetime.datetime
) -> bool:
    # Feedparser dates have second precision. The fallback timestamps use the system clock.
    return value.microsecond != 0 and value.utcoffset() is not None and started_at <= value <= finished_at


def _tmp_first_changed_entry_field(
    legacy: p_entities.EntryInfo, extracted: p_entities.EntryInfo, parse_times: _ParseTimes | None
) -> str | None:
    changed_fields = (
        field for field in p_entities.EntryInfo.model_fields if getattr(legacy, field) != getattr(extracted, field)
    )
    field = next(changed_fields, None)
    if field != "published_at" or parse_times is None:
        return field

    legacy_started, legacy_finished, extractor_finished = parse_times
    if _tmp_generated_publication_time(
        legacy.published_at, legacy_started, legacy_finished
    ) and _tmp_generated_publication_time(extracted.published_at, legacy_finished, extractor_finished):
        return next(changed_fields, None)
    return field


def _tmp_report_feed_differences(feed_url: ResourceUrl, details: dict[str, object]) -> None:
    with sentry_sdk.new_scope() as scope:
        scope.set_context("feed_comparison", {"feed_url": feed_url, **details})
        sentry_sdk.capture_message("feed_extractor_mismatch", level="warning")


def tmp_compare_feeds(  # noqa: CCR001
    old_parser_feed: p_entities.FeedInfo | None,
    new_extractor_feed: p_entities.FeedInfo | None,
    *,
    parse_times: _ParseTimes | None = None,
) -> None:
    """Report the first inconsistency in the feed comparison when enabled."""
    if not settings.enable_parsers_comparison:
        return

    if new_extractor_feed is not None:
        extractor_duplicate_id = next(_tmp_duplicate_entry_ids(new_extractor_feed.entries), None)
        if extractor_duplicate_id is not None:
            _tmp_report_feed_differences(new_extractor_feed.url, {"duplicate_entry_ids": [extractor_duplicate_id]})
            return

    if old_parser_feed is new_extractor_feed:
        return

    if old_parser_feed is None or new_extractor_feed is None:
        feed = old_parser_feed or new_extractor_feed
        assert feed is not None
        _tmp_report_feed_differences(
            feed.url,
            {"legacy_has_feed": old_parser_feed is not None, "extractor_has_feed": new_extractor_feed is not None},
        )
        return

    for field in p_entities.FeedInfo.model_fields:
        if field != "entries" and getattr(old_parser_feed, field) != getattr(new_extractor_feed, field):
            _tmp_report_feed_differences(old_parser_feed.url, {"feed_fields": [field]})
            return

    legacy_duplicate_ids = set(_tmp_duplicate_entry_ids(old_parser_feed.entries))
    legacy_entries = {
        entry.external_id: entry for entry in old_parser_feed.entries if entry.external_id not in legacy_duplicate_ids
    }
    extractor_entries = {
        entry.external_id: entry
        for entry in new_extractor_feed.entries
        if entry.external_id not in legacy_duplicate_ids
    }
    for legacy_id, extractor_id in zip_longest(legacy_entries, extractor_entries):
        if legacy_id != extractor_id:
            if legacy_id is not None and legacy_id not in extractor_entries:
                details: dict[str, object] = {"missing_entry_ids": [legacy_id]}
            elif extractor_id is not None and extractor_id not in legacy_entries:
                details = {"extra_entry_ids": [extractor_id]}
            else:
                details = {"reordered_entry_ids": [legacy_id]}
            _tmp_report_feed_differences(old_parser_feed.url, details)
            return

        assert legacy_id is not None
        entry_field = _tmp_first_changed_entry_field(
            legacy_entries[legacy_id], extractor_entries[legacy_id], parse_times
        )
        if entry_field is not None:
            _tmp_report_feed_differences(old_parser_feed.url, {"entry_fields": {legacy_id: [entry_field]}})
            return


async def parse_content(content: str, original_url: ResourceUrl, source: SourceUid) -> p_entities.FeedInfo:
    legacy_started = utils.now()
    try:
        feed_info = parse_feed(content, original_url=original_url, source=source)
    except Exception as e:
        logger.exception("error_while_parsing_feed")
        raise errors.LoadError(feed_error_code=FeedError.parsing_format_error) from e

    # TODO: Check that the extractor produces the same feed data as the legacy parser before switching.
    # Remove this comparison when the extractor becomes the loader's primary parser.
    try:
        from ffun.extractors.domain import extract_feed

        legacy_finished = utils.now()
        extracted_feed = await extract_feed(content, original_url=original_url, source=source)
        tmp_compare_feeds(feed_info, extracted_feed, parse_times=(legacy_started, legacy_finished, utils.now()))
    except Exception:
        logger.exception("error_while_comparing_feed_extractor", feed_url=original_url)

    if feed_info is None:
        raise errors.LoadError(feed_error_code=FeedError.parsing_feed_content_not_found)

    if not feed_info.entries:
        raise errors.LoadError(feed_error_code=FeedError.protocol_no_entries_in_feed)

    return feed_info


async def check_proxy(proxy: Proxy, url: str) -> bool:
    try:
        async with http.untrusted_client(proxy=proxy.url) as client:
            response = await client.head(url)
    except Exception as e:
        logger.info("proxy_check_error", proxy=proxy.name, url=url, error=str(e))
        return False

    logger.info("proxy_check", proxy=proxy.name, url=url, status_code=response.status_code)

    return response.status_code == 200


async def is_proxy_available(proxy: Proxy, anchors: list[str]) -> bool:
    tasks = [check_proxy(proxy, url) for url in anchors]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    return any(result for result in results)


async def get_proxy_states(names: list[str]) -> dict[str, ProxyState]:
    sql = """
    SELECT name, state
    FROM lr_proxy_states
    WHERE name = ANY(%(names)s)
    """

    rows = await execute(sql, {"names": names})

    states = {name: ProxyState.available for name in names}

    for row in rows:
        states[row["name"]] = ProxyState(row["state"])

    return states


async def update_proxy_states(states: dict[str, ProxyState]) -> None:
    if not states:
        return

    query = PostgreSQLQuery.into("lr_proxy_states").columns("name", "state", "updated_at")

    for name, state in states.items():
        query = query.insert(name, state, pypika_fn.Now())

    query = query.on_conflict("name").do_update("state").do_update("updated_at", pypika_fn.Now())

    await execute(str(query))
