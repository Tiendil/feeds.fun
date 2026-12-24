import contextlib
import re
import unicodedata
from typing import Annotated, Iterable, Iterator, MutableMapping, Protocol, cast

import pydantic
import tldextract
from furl import furl
from orderedmultidict import omdict

from ffun.core import logging
from ffun.domain import errors
from ffun.domain.entities import AbsoluteUrl, ResourceUrl, SourceUid, UnknownUrl, UrlSimilarityUid, UrlUid

logger = logging.get_module_logger()


# ATTENTION: in case of modification, you MUST check:
#            - that the logic of dependent functions is not broken
#            - that the UIDs generation is not changed (check on backup)
#            - in case UIDs generation is changed, you MUST update all affected entities


###############
# furl Protocol
###############


class FUrlPath(Protocol):
    segments: list[str]

    def __str__(self) -> str:
        pass

    def __eq__(self, other: object) -> bool:
        pass


class FUrlQuery(Protocol):
    params: MutableMapping[str, str]

    def __str__(self) -> str:
        pass


class FUrl(Protocol):
    scheme: str | None
    host: str | None
    port: int | None
    username: str | None
    password: str | None

    fragment: str | None

    path: FUrlPath

    query: FUrlQuery

    def remove(self, *args: object, **kwargs: object) -> "FUrl":
        pass

    def join(self, url: str) -> "FUrl":
        pass

    def __str__(self) -> str:
        pass


###############


RE_SCHEMA = re.compile(r"^(\w+):")


@contextlib.contextmanager
def check_furl_error() -> Iterator[None]:  # noqa: CCR001
    try:
        yield
    except UnicodeEncodeError as e:
        message = str(e)

        if e.encoding == "idna" and e.reason == "label too long":
            # catch broken URLs as `www.iamexpat.dedie-linke-wins-historic-berlin-election-as-cdu-support-collapses`
            # note missed slash after TLD  => too long domain label
            raise errors.ExpectedFUrlError(message=message) from e

        raise
    except ValueError as e:
        message = str(e)

        if "Invalid port" in message:
            raise errors.ExpectedFUrlError(message=message) from e

        if "Invalid host" in message:
            raise errors.ExpectedFUrlError(message=message) from e

        if message == "Invalid IPv6 URL":
            raise errors.ExpectedFUrlError(message=message) from e

        if message == "An IPv4 address cannot be in brackets":
            raise errors.ExpectedFUrlError(message=message) from e

        if message == "IPvFuture address is invalid":
            raise errors.ExpectedFUrlError(message=message) from e

        if message.endswith(" does not appear to be an IPv4 or IPv6 address"):
            raise errors.ExpectedFUrlError(message=message) from e

        if message.endswith(" contains invalid characters under NFKC normalization"):
            raise errors.ExpectedFUrlError(message=message) from e

        raise


def construct_f_url(url: UnknownUrl | AbsoluteUrl | str) -> FUrl | None:
    try:
        with check_furl_error():
            f_url = cast(FUrl, furl(url))

            # We treat HTTP and HTTPS as two ways to load the same feed.
            # We assume port 80 serves HTTP and port 443 serves HTTPS.
            # We drop either port from the URL and the UID even when it conflicts with the scheme.
            # For example, given http://example.com:443/feed, the loader tries HTTPS on 443
            # and falls back to HTTP on 80.
            #
            # A fail to follow this port convention is the problem of the source of the feed, not of FeedFun.
            #
            # A custom port can point to a different feed, so we keep it in the UID
            # and use it for both protocols.
            if schema_supported(f_url.scheme) and f_url.port in (80, 443):
                # With a scheme set, furl would pin its default port when we clear the port.
                scheme = f_url.scheme
                f_url.scheme = None
                f_url.port = None
                f_url.scheme = scheme

            return f_url
    except errors.ExpectedFUrlError:
        return None


def initialize_tld_cache() -> None:
    logger.info("initializing_tld_cache")
    tldextract.extract("example.com")
    logger.info("tld_cache_initialized")


# ATTENTION: see note at the top of the file
def schema_supported(scheme: str | None) -> bool:
    if scheme in (None, "http", "https"):
        return True

    # TODO: When we import OPML files, we may encounter non-standard schemas
    #       such schemas are used by other services to mark special cases, like newsletter-> RSS
    #       we may want to support them in the future
    #
    # Most popular schema is "newsletter" (Inoreader, Feedbin, NewsBlur, Feedly, Readwise Reader, Omnivore, Matter)
    # but there may be others

    return False


# ATTENTION: see note at the top of the file
def _fix_classic_url_to_absolute(url: str) -> AbsoluteUrl | None:
    domain_part = url.split("/")[0]

    # simple protection from processing special domains
    if "." not in domain_part:
        return None

    # check if url has a proper domain
    if tldextract.extract(domain_part).suffix == "":
        return None

    f_url = construct_f_url(f"//{url}")

    if f_url is None:
        return None

    return normalize_classic_unknown_url(UnknownUrl(str(f_url)))


# ATTENTION: see note at the top of the file
def normalize_classic_unknown_url(url: UnknownUrl) -> AbsoluteUrl | None:  # noqa: CCR001
    url = UnknownUrl(url.strip())

    # check if url is parsable
    f_url = construct_f_url(url)

    if f_url is None:
        return None

    if f_url.path == "/":
        f_url.path = ""  # type: ignore

    if url.startswith("//"):
        return AbsoluteUrl(str(f_url))

    if url.startswith("./") or url.startswith("../"):
        return None

    if match := RE_SCHEMA.match(url):
        if not schema_supported(match.group(1)):
            return None

        return AbsoluteUrl(str(f_url))

    return _fix_classic_url_to_absolute(url)


# ATTENTION: see note at the top of the file
def is_full_url(url: UnknownUrl) -> bool:
    return normalize_classic_unknown_url(url) is not None


# it is a shortcut method for tests
def str_to_absolute_url(url: str) -> AbsoluteUrl:
    """Convert or raise Exception

    It is shortcut method mostly for tests.
    Use `normalize_classic_unknown_url` in the production code.
    """
    absolute_url = normalize_classic_unknown_url(UnknownUrl(url))

    if absolute_url is None:
        raise errors.UrlIsNotAbsolute(url=url)

    return absolute_url


# it is a shortcut method for tests
def str_to_resource_url(url: str) -> ResourceUrl:
    return to_resource_url(str_to_absolute_url(url))


# ATTENTION: see note at the top of the file
def is_absolute_url(url: str) -> bool:
    """Check if the URL is absolute and is normalized"""
    return normalize_classic_unknown_url(UnknownUrl(url)) == url


def _join_url_reference(reference: str, base_url: AbsoluteUrl) -> AbsoluteUrl | None:
    resolved = construct_f_url(base_url)
    if resolved is None:
        return None

    resolved.remove(fragment=True)

    # furl keeps the base query for a blank reference or an explicit empty query.
    if not reference or reference[0] == "?":
        resolved.remove(query_params=True)

    try:
        with check_furl_error():
            resolved.join(reference)
            joined_url = str(resolved)
    except errors.ExpectedFUrlError:
        return None

    return AbsoluteUrl(joined_url)


# ATTENTION: see note at the top of the file
def adjust_classic_full_url(url: UnknownUrl, original_url: AbsoluteUrl) -> AbsoluteUrl | None:
    fixed_url = normalize_classic_unknown_url(url)
    assert fixed_url is not None

    f_original_url = construct_f_url(original_url)
    f_url = construct_f_url(fixed_url)

    if f_original_url is None or f_url is None:
        return None

    # own schema has priority over origin schema
    # we expect that owner of site (who specify urls) know what they are doing
    if not f_url.scheme:
        f_url.scheme = f_original_url.scheme

    return AbsoluteUrl(str(f_url))


# ATTENTION: see note at the top of the file
def adjust_classic_relative_url(url: UnknownUrl, original_url: AbsoluteUrl) -> AbsoluteUrl | None:
    reference = url.strip()
    relative_url = construct_f_url(reference)
    if relative_url is None:
        return None

    if (
        relative_url.scheme is not None
        or relative_url.host is not None
        or relative_url.port is not None
        or relative_url.username is not None
        or relative_url.password is not None
    ):
        return None

    return _join_url_reference(reference, original_url)


# ATTENTION: see note at the top of the file
def _adjust_classic_url(url: UnknownUrl, original_url: AbsoluteUrl) -> AbsoluteUrl | None:
    if is_full_url(url):
        return adjust_classic_full_url(url, original_url)

    return adjust_classic_relative_url(url, original_url)


def is_magnetic_url(url: UnknownUrl) -> bool:
    return url.startswith("magnet:")


def adjust_magnetic_url(url: UnknownUrl) -> AbsoluteUrl:
    return AbsoluteUrl(url)


# ATTENTION: see note at the top of the file
def adjust_external_url(url: UnknownUrl, original_url: AbsoluteUrl) -> AbsoluteUrl | None:
    if is_magnetic_url(url):
        return adjust_magnetic_url(url)

    return _adjust_classic_url(url, original_url)


# ATTENTION: see note at the top of the file
def url_to_uid(url: AbsoluteUrl) -> UrlUid:
    # The goal of this function is to detect URLs that most likely (99.(9)%) point to the same resource
    # It normalizes and simplifies a URL according to heuristics
    # I.e. there is a small possibility that two different URLs will be normalized to the same uid
    #
    # For example, http://example.com/ and http://example.com can return different data
    # In reality, it is mostly impossible and is a sign of bug or hacking on the side of third-party service
    # => We could remove a schema from the resulting uid
    #
    # Some normalization rules are based on personal taste,
    # for example, there are multiple ways to encode a URL or to normalize Unicode
    #
    # The rules are based on the next heuristics:
    #
    # - prefer readable UIDs when doing so preserves the meaning of the URL
    # - it is ok to loss some corner URL forms, unless there is an explicit request to support them

    # Parse before decoding so escaped delimiters in userinfo cannot change the host.
    url_object = construct_f_url(url.strip())

    assert url_object is not None, "url_to_uid should be called only with linted urls, but got unparsable url"

    def normalize_component(value: str) -> str:
        return unicodedata.normalize("NFC", value)

    url_object.scheme = None
    url_object.fragment = None

    # RFC 9110 section 4.2.3 treats only the scheme and host as case-insensitive.
    # Blog platforms and social networks differ in which paths and query parameters are case-sensitive.
    # We prefer duplicate feeds to a risk of silently replacing one feed's content with another's.
    # In the future we can normalize more aggressively in individual integrations
    # when the platform guarantees equivalence.
    if url_object.host is not None:
        url_object.host = normalize_component(url_object.host.lower())

    # Keep userinfo in the UID because private feeds can share a host and path.
    if url_object.username is not None:
        url_object.username = normalize_component(url_object.username)
    if url_object.password is not None:
        url_object.password = normalize_component(url_object.password)

    # Sites sometimes use consecutive slashes deliberately in a feed's path or query.
    # For example, The New York Times embeds the URL of its Fashion section in the feed path.
    # https://www.nytimes.com/svc/collections/v1/publish/http://www.nytimes.com/section/fashion/rss.xml
    #
    # Removing every empty path segment would turn the embedded http:// into http:/ in the UID.
    # Keep trailing slashes too. A site can serve different feeds at /news and /news/.
    # At the root, HTTP treats an empty path and "/" as equivalent for GET requests (RFC 9110, section 4.2.3).
    if url_object.path == "/":
        url_object.remove(path=True)
    else:
        url_object.path.segments = [normalize_component(segment) for segment in url_object.path.segments]

    # We preserve query parameter order in the feed UID.
    # For example, if a site filters posts by the first value of "tag",
    # /feed?tag=python&tag=rust returns Python posts and /feed?tag=rust&tag=python returns Rust posts.
    # Sorting would give both URLs the same UID, so readers would get whichever feed was added first.
    #
    # If a site guarantees that parameter order never changes the feed, we can sort the parameters
    # in that site's integration to avoid duplicate feeds.
    raw_params = cast(list[tuple[str, str | None]], url_object.query.params.allitems())  # type: ignore
    params = [
        (normalize_component(key), normalize_component(value) if value is not None else None)
        for key, value in raw_params
    ]
    url_object.query.params = omdict(params)

    # Keep furl's escaping so data inside a path segment or query value stays distinct from separators.
    # Decoding the whole URL would give ?tag=R%26D (one parameter) and ?tag=R&D (two parameters) the same UID.
    resulted_url = str(url_object)

    # furl adds // at the beginning of the url in some cases
    if resulted_url.startswith("//"):
        resulted_url = resulted_url[2:]

    return UrlUid(resulted_url)


def url_to_similarity_uid(url: AbsoluteUrl) -> UrlSimilarityUid:
    """Group URLs that might serve the same feed.

    Different feeds can share this key. Use url_to_uid() to select a feed for a subscription.
    Like the original URL, the key can contain credentials => pay attention to how you use this key.
    """
    # Parse before decoding so escaped delimiters cannot change the host or split a path segment.
    url_object = construct_f_url(url.strip())
    assert url_object is not None, "url_to_similarity_uid requires linted urls, but got unparsable url"

    def normalize_component(value: str) -> str:
        return unicodedata.normalize("NFC", value.lower())

    url_object.scheme = None
    url_object.port = None
    url_object.fragment = None

    if url_object.host is not None:
        url_object.host = normalize_component(url_object.host)

    # Private feeds can differ only in the case of their credentials.
    if url_object.username is not None:
        url_object.username = unicodedata.normalize("NFC", url_object.username)
    if url_object.password is not None:
        url_object.password = unicodedata.normalize("NFC", url_object.password)

    # Group paths that differ only by extra slashes or by a space written as "+".
    segments = [normalize_component(segment).replace(" ", "+") for segment in url_object.path.segments if segment]
    if segments:
        url_object.path.segments = segments
    else:
        url_object.remove(path=True)

    # Keep repeated parameters and sort a flag (?tag) before an empty value (?tag=).
    def sort_key(pair: tuple[str, str | None]) -> tuple[str, bool, str]:
        name, value = pair
        return name, value is not None, value or ""

    raw_params = cast(list[tuple[str, str | None]], url_object.query.params.allitems())  # type: ignore[attr-defined]
    params = [
        (normalize_component(key), normalize_component(value) if value is not None else None)
        for key, value in raw_params
    ]
    params.sort(key=sort_key)
    url_object.query.params = omdict(params)

    return UrlSimilarityUid(str(url_object).removeprefix("//"))


# IMPORTANT: Bump the corresponding version when a change to these functions, the URL parser or a
# dependency can change stored UIDs. The feed migration checks both versions on every fresh install.
url_to_uid._version: int = 1  # type: ignore[misc, attr-defined]
url_to_similarity_uid._version: int = 1  # type: ignore[misc, attr-defined]


# ATTENTION: see note at the top of the file
def url_to_source_uid(url: AbsoluteUrl) -> SourceUid:
    # Because some portals (Reddit, ArXiv) provide customizable feed URLs,
    # we could see the same news entry in different feeds
    # => we should track the entry's source not by feed but by the portal
    # that will help us to ensure the entry's uniqueness.

    normalized_url = unicodedata.normalize("NFC", url).lower().strip()

    url_object = construct_f_url(normalized_url)

    assert url_object is not None, "url_to_source_uid should be called only with linted urls, but got unparsable url"

    domain = url_object.host

    assert domain is not None

    # TODO: move rules to settings

    if domain.startswith("www."):
        domain = domain[4:]

    if domain.endswith(".reddit.com"):
        # xxx.reddit.com domains are just the old GUI version of reddit.com, or API, or old RSS urls
        domain = "reddit.com"

    assert isinstance(domain, str)

    return SourceUid(domain)


def url_to_host(url: AbsoluteUrl) -> str:
    f_url = construct_f_url(url)

    if f_url is None or f_url.host in (None, ""):
        raise NotImplementedError("AbsoluteUrl must always have a host")

    host = f_url.host

    assert isinstance(host, str)

    return host


def host_to_registered_domain(host: str) -> str:
    extracted = tldextract.extract(host)

    if extracted.suffix == "":
        return host

    return f"{extracted.domain}.{extracted.suffix}"


def url_has_extension(url: AbsoluteUrl, expected_extensions: list[str]) -> bool:
    f_url = construct_f_url(url)

    assert f_url is not None, "AbsoluteUrl must always be parsable by furl"

    if not f_url.path.segments:
        return "" in expected_extensions

    last_segment = f_url.path.segments[-1]

    if "." not in last_segment:
        return "" in expected_extensions

    extension = last_segment.rsplit(".")[-1].strip()

    return f".{extension}" in expected_extensions


def filter_out_duplicated_urls(urls: Iterable[AbsoluteUrl]) -> list[AbsoluteUrl]:
    seen = set()

    result = []

    for url in urls:
        uid = url_to_uid(url)

        if uid in seen:
            continue

        seen.add(uid)
        result.append(url)

    return result


def get_parent_url(url: AbsoluteUrl) -> AbsoluteUrl | None:
    f_url = construct_f_url(url)

    assert f_url is not None, "AbsoluteUrl must always be parsable by furl"

    if not f_url.path.segments or f_url.path == "/":
        return None

    f_url.remove(query_params=True, fragment=True)

    if f_url.path.segments[-1] == "":
        f_url.path.segments = f_url.path.segments[:-1]
    else:
        f_url.path.segments[-1] = ""

    return normalize_classic_unknown_url(UnknownUrl(str(f_url)))


def construct_resource_f_url(url: AbsoluteUrl) -> FUrl:
    """Build the parsed URL of the whole resource."""
    f_url = construct_f_url(url)
    assert f_url is not None, "AbsoluteUrl must always be parsable by furl"

    f_url.fragment = None
    return f_url


def to_resource_url(url: AbsoluteUrl) -> ResourceUrl:
    """Return the URL of the whole resource."""
    f_url = construct_resource_f_url(url)
    return ResourceUrl(AbsoluteUrl(str(f_url)))


#################
# Pydantic Fields
#################


def _pydantic_source_uid_validator(value: str) -> SourceUid:
    absolute_url = normalize_classic_unknown_url(UnknownUrl(value))

    if absolute_url is None:
        raise ValueError(f"Invalid URL for source uid: {value}")

    return url_to_source_uid(absolute_url)


SourceUidField = Annotated[str, pydantic.AfterValidator(_pydantic_source_uid_validator)]
