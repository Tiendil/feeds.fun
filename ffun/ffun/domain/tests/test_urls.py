import pydantic
import pytest
from furl import furl

from ffun.domain import errors, urls
from ffun.domain.entities import AbsoluteUrl, ResourceUrl, SourceUid, UnknownUrl, UrlSimilarityUid, UrlUid


class TestAdjustClassicUrl:
    @pytest.mark.parametrize(
        "original_url, raw_url, adjusted_url",
        [
            ("https://example.com/feed/", "https://example.com", "https://example.com"),
            ("https://example.com/feed/", "https://example.com/path/a/b?c=d", "https://example.com/path/a/b?c=d"),
            (
                "https://example.com/feed/",
                "http://another.domain.com:666/path/a/b?c=d",
                "http://another.domain.com:666/path/a/b?c=d",
            ),
            (
                "https://example.com/feed/",
                "another.domain.com:666/path/a/b?c=d",
                "https://another.domain.com:666/path/a/b?c=d",
            ),
            (
                "https://example.com/feed/",
                "another.domain.com/path/a/b?c=d",
                "https://another.domain.com/path/a/b?c=d",
            ),
            ("https://example.com/feed/", "/path/a/b?c=d", "https://example.com/path/a/b?c=d"),
            ("https://example.com/feed/", "path/a/b?c=d", "https://example.com/feed/path/a/b?c=d"),
            ("https://example.com/feed/", "path", "https://example.com/feed/path"),
            ("https://example.com/feed/", "?c=d", "https://example.com/feed/?c=d"),
            ("https://example.com/feed/", "another.domain.com", "https://another.domain.com"),
            ("https://example.com", "another.domain.com/path/a/b?c=d", "https://another.domain.com/path/a/b?c=d"),
            ("https://example.com", "/path/a/b?c=d", "https://example.com/path/a/b?c=d"),
            ("https://example.com", "path/a/b?c=d", "https://example.com/path/a/b?c=d"),
            ("https://example.com", "path", "https://example.com/path"),
            ("https://example.com", "?c=d", "https://example.com?c=d"),
            ("https://example.com", "another.domain.com", "https://another.domain.com"),
            ("//example.com/feed/", "https://example.com", "https://example.com"),
            ("//example.com/feed/", "example.com/path/a/b?c=d", "//example.com/path/a/b?c=d"),
            (
                "//example.com/feed/",
                "http://another.domain.com:666/path/a/b?c=d",
                "http://another.domain.com:666/path/a/b?c=d",
            ),
            ("//example.com/feed/", "another.domain.com:666/path/a/b?c=d", "//another.domain.com:666/path/a/b?c=d"),
            ("//example.com/feed/", "another.domain.com/path/a/b?c=d", "//another.domain.com/path/a/b?c=d"),
            ("//example.com/feed/", "/path/a/b?c=d", "//example.com/path/a/b?c=d"),
            ("//example.com/feed/", "path/a/b?c=d", "//example.com/feed/path/a/b?c=d"),
            ("//example.com/feed/", "path", "//example.com/feed/path"),
            ("//example.com/feed/", "?c=d", "//example.com/feed/?c=d"),
            ("//example.com/feed/", "another.domain.com", "//another.domain.com"),
            # test keeping fragment
            (
                "https://example.com/feed/",
                "https://example.com/path/a/b?c=d#fragment",
                "https://example.com/path/a/b?c=d#fragment",
            ),
            ("//example.com/feed/", "/path/a/b?c=d#z=q", "//example.com/path/a/b?c=d#z=q"),
            ("//example.com/feed/", "mailto:me@example.com", None),
            ("https://example.com/feed/", "javascript:alert('Hello!')", None),
        ],
    )
    def test_base_transformations(
        self, original_url: AbsoluteUrl, raw_url: UnknownUrl, adjusted_url: AbsoluteUrl | None
    ) -> None:
        assert urls.is_absolute_url(original_url)
        assert adjusted_url is None or urls.is_absolute_url(adjusted_url)

        assert urls._adjust_classic_url(raw_url, original_url) == adjusted_url


class TestIsMagneticUrl:
    @pytest.mark.parametrize(
        "url, is_magnetic",
        [
            (
                "magnet:?xt=urn:btih:123456789abcdef0123456789abcdef0123456789&dn=Example+File.mp4&tr=udp%3A%2F%2Ftracker.example.com%3A80",  # noqa
                True,
            ),
            ("https://example.com/path/a/b?c=d", False),
            ("http://another.domain.com:666/path/a/b?c=d", False),
        ],
    )
    def test(self, url: UnknownUrl, is_magnetic: bool) -> None:
        assert urls.is_magnetic_url(url) == is_magnetic


class TestAdjustMagneticUrl:
    def test(self) -> None:
        url = "magnet:?xt=urn:btih:123456789abcdef0123456789abcdef0123456789&dn=Example+File.mp4&tr=udp%3A%2F%2Ftracker.example.com%3A80"  # noqa
        assert urls.adjust_magnetic_url(UnknownUrl(url)) == url


class TestAdjustExternalUrl:
    @pytest.mark.parametrize(
        "url, adjusted_url",
        [
            ("https://example.com/path/a/b?c=d", "https://example.com/path/a/b?c=d"),
            ("http://another.domain.com:666/path/a/b?c=d", "http://another.domain.com:666/path/a/b?c=d"),
            ("/path/a/b?c=d", "https://example.com/path/a/b?c=d"),
            (
                "magnet:?xt=urn:btih:123456789abcdef0123456789abcdef0123456789&dn=Example+File.mp4&tr=udp%3A%2F%2Ftracker.example.com%3A80",  # noqa
                "magnet:?xt=urn:btih:123456789abcdef0123456789abcdef0123456789&dn=Example+File.mp4&tr=udp%3A%2F%2Ftracker.example.com%3A80",  # noqa
            ),
            ("http://www.usinenouvelle.comhttps://www.usine-digitale.fr/article/christophe", None),
            ("x" * 100, "https://example.com/" + "x" * 100),  # noqa
            ("x-x" * 100, "https://example.com/" + "x-x" * 100),  # noqa
            ("xxx.com", "https://xxx.com"),  # noqa
            ("x" * 100 + ".html", "https://example.com/" + "x" * 100 + ".html"),  # noqa
            ("x.html", "https://example.com/x.html"),  # noqa
            ("mailto:", None),
            ("mailto:me@example.com", None),
            ("javascript:alert('Hello!')", None),
            # TODO: what if IP addresses?
        ],
    )
    def test(self, url: UnknownUrl, adjusted_url: AbsoluteUrl) -> None:
        assert (
            adjusted_url is None or urls.is_absolute_url(adjusted_url) or urls.is_magnetic_url(url)
        ), "Wrong test parameters"

        original_url = urls.normalize_classic_unknown_url(UnknownUrl("https://example.com"))

        assert original_url is not None

        assert urls.adjust_external_url(url, original_url=original_url) == adjusted_url

    def test_keeps_the_base_query_for_a_fragment_reference(self) -> None:
        original_url = AbsoluteUrl("https://example.com/articles?edition=weekly#previous")

        assert (
            urls.adjust_external_url(UnknownUrl("#latest"), original_url)
            == "https://example.com/articles?edition=weekly#latest"
        )


class TestUrlToUid:
    # This parameters are a bit excessive
    # Current implementation of url_to_uid expects already normalized AbsoluteUrl
    @pytest.mark.parametrize(
        "url, uid",
        [  # strip spaces
            ("   //example.com", "example.com"),
            ("//example.com   ", "example.com"),
            # trailing slash
            ("//example.com/", "example.com"),
            ("//example.com//", "example.com//"),
            ("//example.com/news", "example.com/news"),
            ("//example.com/news/", "example.com/news/"),
            ("//example.com/news//", "example.com/news//"),
            # uppercase
            ("//EXAMPLE.COM", "example.com"),
            ("//exaMple.com/somE/pAth", "example.com/somE/pAth"),
            ("//example.com/%C3%89", "example.com/%C3%89"),
            ("//example.com/É", "example.com/%C3%89"),
            ("//example.com/feed?Tag=News", "example.com/feed?Tag=News"),
            ("//User:Pass@EXAMPLE.COM/feed", "User:Pass@example.com/feed"),
            # pluses and spaces
            ("//example.com/with+plus", "example.com/with+plus"),
            ("//example.com/with%20plus", "example.com/with%20plus"),
            ("//example.com/with plus", "example.com/with%20plus"),
            ("//example.com/feed?a=x%2By", "example.com/feed?a=x%2By"),
            ("//example.com/feed?a=x%20y", "example.com/feed?a=x+y"),
            ("//example.com/feed?a=x+y", "example.com/feed?a=x+y"),
            # escaped delimiters
            ("//example.com/news%2Ffeed", "example.com/news%2Ffeed"),
            ("//example.com/news/feed", "example.com/news/feed"),
            ("//example.com/feed?a=x%26b%3Dy", "example.com/feed?a=x%26b%3Dy"),
            ("//example.com/feed?a=x&b=y", "example.com/feed?a=x&b=y"),
            # quotes
            ("//example.com/with%22quote", "example.com/with%22quote"),
            ("//example.com/with%27quote", "example.com/with'quote"),
            # query
            ("//example.com?a=b&c=d", "example.com?a=b&c=d"),
            ("//example.com/?a=b&c=d", "example.com?a=b&c=d"),
            ("//example.com//?a=b&c=d", "example.com//?a=b&c=d"),
            ("//example.com/?c=d&a=b", "example.com?c=d&a=b"),
            ("//example.com/feed?a&b=", "example.com/feed?a&b="),
            # query with quotes
            ("//example.com/?a=%22b%22", "example.com?a=%22b%22"),
            ("//example.com/?a=%27b%27", "example.com?a=%27b%27"),
            # preserve the order of repeated query parameters
            ("//example.com/feed?b=2&a=1&b=1", "example.com/feed?b=2&a=1&b=1"),
            ("//example.com/feed?tag=a!b&tag=a+b", "example.com/feed?tag=a%21b&tag=a+b"),
            ("//example.com/feed?tag=a+b&tag=a!b", "example.com/feed?tag=a+b&tag=a%21b"),
            # double slashes
            ("//example.com//path//to//resource", "example.com//path//to//resource"),
            (
                "https://www.nytimes.com/svc/collections/v1/publish/http://www.nytimes.com/section/fashion/rss.xml",
                "www.nytimes.com/svc/collections/v1/publish/http://www.nytimes.com/section/fashion/rss.xml",
            ),
            ("//example.com/feed?url=http://news.example", "example.com/feed?url=http%3A%2F%2Fnews.example"),
            # unicode normalization
            ("//example.com/привет", "example.com/%D0%BF%D1%80%D0%B8%D0%B2%D0%B5%D1%82"),
            # unicode complex symbols
            ("//example.com/%E2%98%83", "example.com/%E2%98%83"),
            # Keep decomposed Unicode in the path, query name and query value.
            ("//example.com/и\u0306", "example.com/%D0%B8%CC%86"),
            ("//example.com/E\u0301?E\u0301=e\u0301", "example.com/E%CC%81?E%CC%81=e%CC%81"),
            ("//example.com/E%CC%81?E%CC%81=e%CC%81", "example.com/E%CC%81?E%CC%81=e%CC%81"),
            # remove schema
            ("http://example.com", "example.com"),
            ("https://example.com", "example.com"),
            ("ftp://example.com", "example.com"),
            ("//example.com", "example.com"),
            # remove fragment
            ("//example.com#fragment", "example.com"),
            ("//example.com/path#fragment", "example.com/path"),
            ("//example.com/path#fragment?query", "example.com/path"),
            ("//example.com/path?query#", "example.com/path?query"),
        ],
    )
    def test(self, url: AbsoluteUrl, uid: UrlUid) -> None:
        assert urls.url_to_uid(url) == uid

    @pytest.mark.parametrize(
        "url, uid",
        [
            ("http://example.com/feed", "example.com/feed"),
            ("https://example.com/feed", "example.com/feed"),
            ("//example.com/feed", "example.com/feed"),
            ("http://example.com:80/feed", "example.com/feed"),
            ("https://example.com:443/feed", "example.com/feed"),
            ("http://example.com:443/feed", "example.com/feed"),
            ("//example.com:443/feed", "example.com/feed"),
            ("https://example.com:80/feed", "example.com/feed"),
            ("//example.com:80/feed", "example.com/feed"),
            ("http://example.com:8000/feed", "example.com:8000/feed"),
            ("https://example.com:8000/feed", "example.com:8000/feed"),
            ("//example.com:8001/feed", "example.com:8001/feed"),
            ("//example.com:8000", "example.com:8000"),
        ],
    )
    def test_port_normalization(self, url: AbsoluteUrl, uid: UrlUid) -> None:
        assert urls.url_to_uid(url) == uid

    def test_distinguishes_hosts_with_encoded_delimiters_in_user_info(self) -> None:
        feed_url = urls.str_to_resource_url("http://realnews:8000/feed.xml")
        other_url = urls.str_to_resource_url("http://realnews:8000%2Ffeed.xml%23@evil:8000/hijack.xml")

        assert urls.url_to_host(feed_url) == "realnews"
        assert urls.url_to_host(other_url) == "evil"
        assert urls.url_to_uid(feed_url) != urls.url_to_uid(other_url)

    def test_unsupported_representation(self) -> None:
        with pytest.raises(AssertionError, match="linted urls"):
            urls.url_to_uid(AbsoluteUrl("at://did:plc:fakeperson000000000000000/app.bsky.actor.profile/self"))


class TestUrlToSimilarityUid:
    @pytest.mark.parametrize(
        ("raw_url", "expected_uid"),
        [
            ("http://EXAMPLE.COM:8080//News///Feed//?B=2&A=1#latest", "example.com/news/feed?a=1&b=2"),
            ("https://example.com:8443///", "example.com"),
            ("//example.com/feed?Tag=Z&b=2&tag=A&Tag=A", "example.com/feed?b=2&tag=a&tag=a&tag=z"),
            ("//example.com/feed?tag=one&tag&tag=", "example.com/feed?tag&tag=&tag=one"),
            ("//example.com/feed?tag=&tag&tag=one", "example.com/feed?tag&tag=&tag=one"),
            ("//example.com/E%CC%81?E%CC%81=E%CC%81", "example.com/%C3%A9?%C3%A9=%C3%A9"),
        ],
    )
    def test_normalizes_candidates(self, raw_url: str, expected_uid: UrlSimilarityUid) -> None:
        assert urls.url_to_similarity_uid(urls.str_to_absolute_url(raw_url)) == expected_uid

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            ("//example.com/%C3%89", "//example.com/E%CC%81"),
            ("//example.com/feed?%C3%89=1", "//example.com/feed?E%CC%81=1"),
            ("//example.com/feed?Tag=%C3%89", "//example.com/feed?Tag=E%CC%81"),
            ("//example.com/news%20feed", "//example.com/news+feed"),
            ("https://example.com:8080/News//Feed/", "https://example.com/news/feed"),
        ],
    )
    def test_groups_urls_with_distinct_uids(self, first: str, second: str) -> None:
        first_url = urls.str_to_absolute_url(first)
        second_url = urls.str_to_absolute_url(second)

        assert urls.url_to_uid(first_url) != urls.url_to_uid(second_url)
        assert urls.url_to_similarity_uid(first_url) == urls.url_to_similarity_uid(second_url)

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            ("//example.com/news", "//other.example.com/news"),
            ("//User:Pass@example.com/feed", "//user:Pass@example.com/feed"),
            ("//User:Pass@example.com/feed", "//User:pass@example.com/feed"),
            ("//%C3%89:Pass@example.com/feed", "//E%CC%81:Pass@example.com/feed"),
            ("//User:%C3%89@example.com/feed", "//User:E%CC%81@example.com/feed"),
            ("//example.com/news", "//example.com/sports"),
            ("//example.com/news%2Ffeed", "//example.com/news/feed"),
            ("//example.com/feed?a=x%26b%3Dy", "//example.com/feed?a=x&b=y"),
            ("//example.com/feed?a=1", "//example.com/feed?a=2"),
            ("//example.com/feed?a=1", "//example.com/feed?b=1"),
            ("//example.com/feed?a=1", "//example.com/feed?a=1&a=1"),
            ("http://realnews:8000/feed.xml", "http://realnews:8000%2Ffeed.xml%23@evil:8000/hijack.xml"),
        ],
    )
    def test_keeps_distinct_groups(self, first: str, second: str) -> None:
        first_url = urls.str_to_absolute_url(first)
        second_url = urls.str_to_absolute_url(second)

        assert urls.url_to_uid(first_url) != urls.url_to_uid(second_url)
        assert urls.url_to_similarity_uid(first_url) != urls.url_to_similarity_uid(second_url)

    def test_unsupported_representation(self) -> None:
        url = AbsoluteUrl("at://did:plc:fakeperson000000000000000/app.bsky.actor.profile/self")

        with pytest.raises(AssertionError, match="linted urls"):
            urls.url_to_similarity_uid(url)


class TestUrlToSourceUid:

    # This parameters are a bit excessive
    # Current implementation of url_to_uid expects already normalized AbsoluteUrl
    @pytest.mark.parametrize(
        "url, source_uid",
        [
            ("   //example.com   ", "example.com"),
            ("//example.com/path/a/b?x=y", "example.com"),
            ("//ExamPle.com", "example.com"),
            ("//www.example.com", "example.com"),
            ("//subdomain.example.com", "subdomain.example.com"),
            ("//old.reddit.com", "reddit.com"),
            ("//api.reddit.com", "reddit.com"),
            ("http://api.reddit.com", "reddit.com"),
            ("https://api.reddit.com", "reddit.com"),
            ("ftp://api.reddit.com", "reddit.com"),
            ("//programming.reddit.com", "reddit.com"),
            ("//anotherreddit.com", "anotherreddit.com"),
            ("//xxx.anotherreddit.com", "xxx.anotherreddit.com"),
            # unicode normalization
            ("//фвыа.com", "фвыа.com"),
        ],
    )
    def test(self, url: AbsoluteUrl, source_uid: SourceUid) -> None:
        assert urls.url_to_source_uid(url) == source_uid

    def test_unsupported_representation(self) -> None:
        with pytest.raises(AssertionError, match="linted urls"):
            urls.url_to_source_uid(AbsoluteUrl("at://did:plc:fakeperson000000000000000/app.bsky.actor.profile/self"))


class TestSourceUidField:
    class Model(pydantic.BaseModel):
        source: urls.SourceUidField

    @pytest.mark.parametrize(
        "value, source_uid",
        [
            ("https://www.example.com/path/a/b", "example.com"),
            ("https://old.reddit.com/r/feedsfun/", "reddit.com"),
            ("https://api.reddit.com/r/python", "reddit.com"),
        ],
    )
    def test_parses_source_uid(self, value: str, source_uid: SourceUid) -> None:
        model = self.Model(source=value)

        assert model.source == source_uid

    def test_invalid_url(self) -> None:
        with pytest.raises(pydantic.ValidationError, match="Invalid URL for source uid"):
            self.Model(source="wrong_url")


class TestCheckFurlError:

    def test_invalid_port(self) -> None:
        with pytest.raises(errors.ExpectedFUrlError):
            with urls.check_furl_error():
                furl("https://example.com:666666")

    def test_invalid_host(self) -> None:
        with pytest.raises(errors.ExpectedFUrlError):
            with urls.check_furl_error():
                furl("https://visit%20borkensite.com%20for%20test%20or%not%21/")

    @pytest.mark.parametrize(
        "url",
        [
            "https://[broken",
            "https://[broken]/",
            "https://[127.0.0.1]/",
            "https://[vxyz.foo]/",
            "https://exam／ple.com/",
        ],
    )
    def test_invalid_authority(self, url: str) -> None:
        with pytest.raises(errors.ExpectedFUrlError):
            with urls.check_furl_error():
                furl(url)

    def test_domain_label_too_long(self) -> None:
        with pytest.raises(errors.ExpectedFUrlError, match="label too long") as exc_info:
            with urls.check_furl_error():
                furl(f"https://www.{'x' * 64}.com")

        assert isinstance(exc_info.value.__cause__, UnicodeEncodeError)

    @pytest.mark.parametrize("encoding, reason", [("ascii", "label too long"), ("idna", "label empty")])
    def test_unrelated_unicode_encode_error(self, encoding: str, reason: str) -> None:
        with pytest.raises(UnicodeEncodeError, match=reason):
            with urls.check_furl_error():
                raise UnicodeEncodeError(encoding, "x", 0, 1, reason)

    def test_propagates_an_unrelated_value_error(self) -> None:
        error = ValueError("unrelated value error")

        with pytest.raises(ValueError) as raised:
            with urls.check_furl_error():
                raise error

        assert raised.value is error

    def test_another_error(self) -> None:
        with pytest.raises(ZeroDivisionError):
            with urls.check_furl_error():
                1 / 0


class TestConstructFUrl:

    @pytest.mark.parametrize("prefix", ["https://", "//"])
    def test_domain_label_too_long(self, prefix: str) -> None:
        assert urls.construct_f_url(f"{prefix}{'x' * 64}.com") is None

    @pytest.mark.parametrize("prefix", ["https://", "//"])
    def test_maximum_domain_label_length(self, prefix: str) -> None:
        url = f"{prefix}{'x' * 63}.com"

        f_url = urls.construct_f_url(url)

        assert f_url is not None
        assert str(f_url) == url

    @pytest.mark.parametrize(
        ("url", "expected_url"),
        [
            ("http://example.com:443", "http://example.com"),
            ("https://example.com:80", "https://example.com"),
            ("//example.com:80", "//example.com"),
            ("ftp://example.com:80", "ftp://example.com:80"),
        ],
    )
    def test_port_normalization(self, url: str, expected_url: str) -> None:
        assert str(urls.construct_f_url(url)) == expected_url


class TestSchemaSupported:

    @pytest.mark.parametrize(
        "schema, supported", [("https", True), ("http", True), (None, True), ("newsletter", False)]
    )
    def test(self, schema: str | None, supported: bool) -> None:
        assert urls.schema_supported(schema) == supported, f"Expected {supported} for schema {schema}"

    @pytest.mark.parametrize(
        "url, schema",
        [
            ("https://example.com", "https"),
            ("http://example.com", "http"),
            ("example.com", None),
            ("newsletter:666:noreply@example.com", "newsletter"),
        ],
    )
    def test_furl_detects_schema(self, url: UnknownUrl, schema: str | None) -> None:
        f_url = urls.construct_f_url(url)
        assert f_url is not None
        assert f_url.scheme == schema, f"Expected {schema}, got {f_url.scheme} for {url}"


class TestFixClassicUrlToAbsolute:

    def test_no_dot_in_domain(self) -> None:
        assert urls._fix_classic_url_to_absolute("localhost") is None
        assert urls._fix_classic_url_to_absolute("examplecom") is None

    def test_no_public_suffix(self) -> None:
        assert urls._fix_classic_url_to_absolute("example") is None
        assert urls._fix_classic_url_to_absolute("example.myprivatezone") is None

    def test_can_not_construct_furl(self) -> None:
        assert urls._fix_classic_url_to_absolute("example.com:666666") is None

    def test_ok(self) -> None:
        assert urls._fix_classic_url_to_absolute("example.com") == "//example.com"
        assert urls._fix_classic_url_to_absolute("example.com/path") == "//example.com/path"
        assert urls._fix_classic_url_to_absolute("example.com/path?x=y") == "//example.com/path?x=y"
        assert urls._fix_classic_url_to_absolute("example.com/path?x=y#fragment") == "//example.com/path?x=y#fragment"


class TestNormalizeClassicUnknownUrl:

    def test_general_sceme(self) -> None:
        assert urls.normalize_classic_unknown_url(UnknownUrl("//example.com?")) == "//example.com"

    @pytest.mark.parametrize("prefix", ["http://", "https://", "//"])
    @pytest.mark.parametrize(("port", "suffix"), [(80, ""), (443, ""), (8000, ":8000")])
    def test_port_normalization(self, prefix: str, port: int, suffix: str) -> None:
        url = UnknownUrl(f"{prefix}example.com:{port}/feed")

        assert urls.normalize_classic_unknown_url(url) == f"{prefix}example.com{suffix}/feed"

    def test_relative_same_level(self) -> None:
        assert urls.normalize_classic_unknown_url(UnknownUrl("./a/b?x=y")) is None

    def test_relative_upper_level(self) -> None:
        assert urls.normalize_classic_unknown_url(UnknownUrl("../a/b?x=y")) is None
        assert urls.normalize_classic_unknown_url(UnknownUrl("../../a/b?x=y")) is None

    def test_furl_error(self) -> None:
        assert urls.normalize_classic_unknown_url(UnknownUrl("//example.com:9999999?")) is None

    def test_has_scheme(self) -> None:
        assert urls.normalize_classic_unknown_url(UnknownUrl("http://example.com?")) == "http://example.com"
        assert urls.normalize_classic_unknown_url(UnknownUrl("https://example.com?")) == "https://example.com"

    def test_no_domain(self) -> None:
        assert urls.normalize_classic_unknown_url(UnknownUrl("a/b?x=y")) is None
        assert urls.normalize_classic_unknown_url(UnknownUrl("localhost/x/y?a=b")) is None

    def test_ok(self) -> None:
        assert urls.normalize_classic_unknown_url(UnknownUrl("example.com/a/b/c?x=y")) == "//example.com/a/b/c?x=y"

    def test_keepsegment(self) -> None:
        # short logic path
        assert (
            urls.normalize_classic_unknown_url(UnknownUrl("//example.com/a/b/c?x=y#z")) == "//example.com/a/b/c?x=y#z"
        )

        # longest logic path
        assert urls.normalize_classic_unknown_url(UnknownUrl("example.com/a/b/c?x=y#z")) == "//example.com/a/b/c?x=y#z"

    def test_removes_only_a_single_root_slash(self) -> None:
        assert urls.normalize_classic_unknown_url(UnknownUrl("example.com")) == "//example.com"
        assert urls.normalize_classic_unknown_url(UnknownUrl("example.com/")) == "//example.com"
        assert urls.normalize_classic_unknown_url(UnknownUrl("example.com//")) == "//example.com//"
        assert urls.normalize_classic_unknown_url(UnknownUrl("example.com///")) == "//example.com///"
        assert urls.normalize_classic_unknown_url(UnknownUrl("example.com////")) == "//example.com////"

    def test_non_standard_schema(self) -> None:
        assert urls.normalize_classic_unknown_url(UnknownUrl("newsletter:666:noreply@example.com")) is None


class TestIsFullUrl:

    def test(self) -> None:
        assert urls.is_full_url(UnknownUrl("http://example.com"))
        assert not urls.is_full_url(UnknownUrl("abc"))


class TestStrToAbsoluteUrl:

    def test_ok(self) -> None:
        assert urls.str_to_absolute_url("http://example.com?") == "http://example.com"

    def test_not_ok(self) -> None:
        with pytest.raises(errors.UrlIsNotAbsolute):
            assert urls.str_to_absolute_url("example_com")

    def test_raises_for_an_invalid_port(self) -> None:
        url = "https://example.com:65536/articles"

        with pytest.raises(errors.UrlIsNotAbsolute) as raised:
            urls.str_to_absolute_url(url)

        assert url in str(raised.value)


class TestStrToResourceUrl:

    def test_ok(self) -> None:
        assert urls.str_to_resource_url("http://example.com?") == "http://example.com"

    def test_normalizes_the_root_path(self) -> None:
        assert urls.str_to_resource_url("http://example.com/") == "http://example.com"

    def test_keeps_the_query(self) -> None:
        assert urls.str_to_resource_url("http://example.com?edition=weekly") == "http://example.com?edition=weekly"

    def test_removes_the_fragment(self) -> None:
        assert urls.str_to_resource_url("http://example.com/articles#latest") == "http://example.com/articles"

    def test_not_ok(self) -> None:
        with pytest.raises(errors.UrlIsNotAbsolute):
            assert urls.str_to_resource_url("example_com")


class TestIsAbsoluteUrl:

    def test_ok(self) -> None:
        assert urls.is_absolute_url("http://example.com")

    def test_not_ok(self) -> None:
        assert not urls.is_absolute_url("http://example.com?")


class TestJoinUrlReference:
    def test_preserves_an_explicit_root_path(self) -> None:
        base_url = AbsoluteUrl("https://example.com/articles/index.html")

        assert urls._join_url_reference("/", base_url) == "https://example.com/"

    def test_clears_the_base_query_for_an_explicit_empty_query(self) -> None:
        base_url = AbsoluteUrl("https://example.com/articles?edition=weekly")

        assert urls._join_url_reference("?", base_url) == "https://example.com/articles"

    def test_clears_the_base_query_for_a_blank_reference(self) -> None:
        base_url = AbsoluteUrl("https://example.com/articles?edition=weekly")

        assert urls._join_url_reference("", base_url) == "https://example.com/articles"

    def test_clears_the_base_fragment_for_a_blank_reference(self) -> None:
        base_url = AbsoluteUrl("https://example.com/articles#latest")

        assert urls._join_url_reference("", base_url) == "https://example.com/articles"

    def test_rejects_an_overlong_hostname_label(self) -> None:
        base_url = AbsoluteUrl("https://example.com/articles/index.html")
        reference = f"https://{'x' * 64}.example/posts"

        assert urls._join_url_reference(reference, base_url) is None


class TestAdjustClassicFullUrl:

    def test_no_schema(self) -> None:
        assert (
            urls.adjust_classic_full_url(UnknownUrl("example.com"), urls.str_to_absolute_url("https://example.com"))
            == "https://example.com"
        )
        assert (
            urls.adjust_classic_full_url(UnknownUrl("example.com"), urls.str_to_absolute_url("http://example.com"))
            == "http://example.com"
        )

        assert (
            urls.adjust_classic_full_url(UnknownUrl("abc.com"), urls.str_to_absolute_url("http://example.com"))
            == "http://abc.com"
        )
        assert (
            urls.adjust_classic_full_url(UnknownUrl("abc.com"), urls.str_to_absolute_url("https://example.com"))
            == "https://abc.com"
        )

    def test_has_schema(self) -> None:
        assert (
            urls.adjust_classic_full_url(
                UnknownUrl("https://example.com"), urls.str_to_absolute_url("https://example.com")
            )
            == "https://example.com"
        )
        assert (
            urls.adjust_classic_full_url(
                UnknownUrl("https://example.com"), urls.str_to_absolute_url("http://example.com")
            )
            == "https://example.com"
        )

        assert (
            urls.adjust_classic_full_url(UnknownUrl("http://abc.com"), urls.str_to_absolute_url("http://example.com"))
            == "http://abc.com"
        )
        assert (
            urls.adjust_classic_full_url(UnknownUrl("http://abc.com"), urls.str_to_absolute_url("https://example.com"))
            == "http://abc.com"
        )


class TestAdjustClassicRelativeUrl:

    def test_cleanup_original(self) -> None:
        assert (
            urls.adjust_classic_relative_url(UnknownUrl("a/b"), urls.str_to_absolute_url("https://example.com?x=y#z"))
            == "https://example.com/a/b"
        )

    def test_clears_the_base_query_for_an_explicit_empty_query(self) -> None:
        original_url = AbsoluteUrl("https://example.com/articles?edition=weekly")

        assert urls.adjust_classic_relative_url(UnknownUrl("?"), original_url) == "https://example.com/articles"

    def test_clears_the_base_query_for_a_blank_reference(self) -> None:
        original_url = AbsoluteUrl("https://example.com/articles?edition=weekly")

        assert urls.adjust_classic_relative_url(UnknownUrl(""), original_url) == "https://example.com/articles"

    def test_same_level(self) -> None:
        assert (
            urls.adjust_classic_relative_url(
                UnknownUrl("./a/b"), urls.str_to_absolute_url("https://example.com/feed/part?x=y#z")
            )
            == "https://example.com/feed/a/b"
        )

    def test_upper_level(self) -> None:
        assert (
            urls.adjust_classic_relative_url(
                UnknownUrl("../a/b"), urls.str_to_absolute_url("https://example.com/feed/part?x=y#z")
            )
            == "https://example.com/a/b"
        )

    @pytest.mark.parametrize("wrong_url", ["mailto:", "mailto:me@example.com", "javascript:alert('Hello!')"])
    def test_not_so_relative(self, wrong_url: UnknownUrl) -> None:
        assert (
            urls.adjust_classic_relative_url(
                wrong_url, urls.str_to_absolute_url("https://example.com/feed/part?x=y#z")
            )
            is None
        )


class TestUrlHasExtension:

    def test_no_path(self) -> None:
        assert not urls.url_has_extension(urls.str_to_absolute_url("https://example.com/"), [".xml"])
        assert not urls.url_has_extension(urls.str_to_absolute_url("https://example.com"), [".xml"])
        assert urls.url_has_extension(urls.str_to_absolute_url("https://example.com/"), [""])
        assert urls.url_has_extension(urls.str_to_absolute_url("https://example.com"), [""])
        assert not urls.url_has_extension(urls.str_to_absolute_url("https://example.com/"), [])
        assert not urls.url_has_extension(urls.str_to_absolute_url("https://example.com"), [])

    def test_has(self) -> None:
        assert urls.url_has_extension(urls.str_to_absolute_url("https://example.com/feed.xml"), [".xml"])
        assert urls.url_has_extension(urls.str_to_absolute_url("https://example.com/feed.second..xml"), [".xml"])
        assert urls.url_has_extension(
            urls.str_to_absolute_url("https://example.com/feed.second.xml"), [".rss", ".xml", ".html"]
        )
        assert urls.url_has_extension(urls.str_to_absolute_url("https://example.com/feed/second"), [""])

    def test_has_no(self) -> None:
        assert not urls.url_has_extension(urls.str_to_absolute_url("https://example.com/feed.xml"), [])
        assert not urls.url_has_extension(urls.str_to_absolute_url("https://example.com/feed.second..xml"), [])
        assert not urls.url_has_extension(
            urls.str_to_absolute_url("https://example.com/feed.second.xml"), [".rss", ".html"]
        )
        assert not urls.url_has_extension(urls.str_to_absolute_url("https://example.com/feed/second"), [])

    def test_empty_extensions(self) -> None:
        assert not urls.url_has_extension(urls.str_to_absolute_url("https://example.com/feed.xml"), [""])
        assert urls.url_has_extension(urls.str_to_absolute_url("https://example.com/feed/second"), [""])
        assert urls.url_has_extension(urls.str_to_absolute_url("https://example.com/feed/second/"), [""])


class TestFilterOutDuplicatedUrls:

    def test_no_urls(self) -> None:
        assert urls.filter_out_duplicated_urls([]) == []

    def test_keeps_distinct_unicode_sequences_and_literal_pluses(self) -> None:
        readable = urls.str_to_absolute_url("https://example.com/café noir")
        escaped = urls.str_to_absolute_url("https://example.com/%63%61%66%C3%A9%20noir")
        decomposed = urls.str_to_absolute_url("https://example.com/cafe%CC%81%20noir")
        literal_plus = urls.str_to_absolute_url("https://example.com/café+noir")

        assert urls.filter_out_duplicated_urls([readable, escaped, decomposed, literal_plus]) == [
            readable,
            decomposed,
            literal_plus,
        ]

    def test_keeps_urls_with_distinct_trailing_slashes(self) -> None:
        news = urls.str_to_absolute_url("https://example.com/news")
        single = urls.str_to_absolute_url("https://example.com/news/")
        double = urls.str_to_absolute_url("https://example.com/news//")

        assert urls.filter_out_duplicated_urls([news, single, double]) == [news, single, double]

    def test_keeps_paths_with_different_slash_counts(self) -> None:
        single_slash = urls.str_to_absolute_url("https://example.com/news/feed")
        double_slash = urls.str_to_absolute_url("https://example.com/news//feed")

        assert urls.filter_out_duplicated_urls([single_slash, double_slash]) == [single_slash, double_slash]

    def test_keeps_distinct_query_orders_when_removing_duplicates(self) -> None:
        original = urls.str_to_absolute_url("https://example.com/feed?a=b&c=d")
        reordered = urls.str_to_absolute_url("https://example.com/feed?c=d&a=b")
        same_uid = urls.str_to_absolute_url("http://example.com/feed?a=b&c=d")

        assert urls.filter_out_duplicated_urls([original, reordered, same_uid, original]) == [original, reordered]


class TestGetParentUrl:

    def test_no_parent(self) -> None:
        assert urls.get_parent_url(urls.str_to_absolute_url("https://example.com")) is None
        assert urls.get_parent_url(urls.str_to_absolute_url("https://example.com/")) is None
        assert urls.get_parent_url(urls.str_to_absolute_url("https://subdomain.example.com")) is None

    def test_unsupported_representation(self) -> None:
        with pytest.raises(AssertionError, match="must always be parsable"):
            urls.get_parent_url(AbsoluteUrl("at://did:plc:fakeperson000000000000000/app.bsky.actor.profile/self"))

    def test_has_parent(self) -> None:
        assert urls.get_parent_url(urls.str_to_absolute_url("https://example.com/feed")) == "https://example.com"
        assert urls.get_parent_url(urls.str_to_absolute_url("https://example.com/feed/")) == "https://example.com/feed"
        assert (
            urls.get_parent_url(urls.str_to_absolute_url("https://example.com/feed/part"))
            == "https://example.com/feed/"
        )
        assert urls.get_parent_url(urls.str_to_absolute_url("https://example.com/feed/")) == "https://example.com/feed"
        assert (
            urls.get_parent_url(urls.str_to_absolute_url("https://subdomain.example.com/feed/part"))
            == "https://subdomain.example.com/feed/"
        )
        assert (
            urls.get_parent_url(urls.str_to_absolute_url("https://example.com/feed/part/second"))
            == "https://example.com/feed/part/"
        )


class TestConstructResourceFUrl:
    def test_keeps_the_query(self) -> None:
        url = AbsoluteUrl("https://example.com/articles?edition=weekly")

        assert str(urls.construct_resource_f_url(url)) == url

    def test_removes_the_fragment(self) -> None:
        url = AbsoluteUrl("https://example.com/articles#latest")

        assert str(urls.construct_resource_f_url(url)) == "https://example.com/articles"

    @pytest.mark.parametrize(
        ("raw_url", "expected_url"),
        [
            ("http://example.com/articles", "https://example.com/articles"),
            ("//example.com:80/articles", "https://example.com/articles"),
            ("//example.com:8000/articles", "https://example.com:8000/articles"),
        ],
    )
    def test_port_when_setting_the_scheme(self, raw_url: AbsoluteUrl, expected_url: str) -> None:
        resource = urls.construct_resource_f_url(raw_url)
        resource.scheme = "https"

        assert str(resource) == expected_url


class TestToResourceUrl:

    @pytest.mark.parametrize(
        "url, resource_url",
        [
            ("https://example.com/feed", "https://example.com/feed"),
            ("https://example.com/feed/", "https://example.com/feed/"),
            ("https://example.com/feed#fragment", "https://example.com/feed"),
        ],
    )
    def test(self, url: AbsoluteUrl, resource_url: ResourceUrl) -> None:
        assert urls.to_resource_url(url) == resource_url

    def test_keeps_the_query(self) -> None:
        url = AbsoluteUrl("https://example.com/feed?edition=weekly")

        assert urls.to_resource_url(url) == url


class TestUrlToHost:

    @pytest.mark.parametrize(
        "url, host",
        [
            ("https://example.com/feed", "example.com"),
            ("http://subdomain.example.com/path/a/b?c=d", "subdomain.example.com"),
            ("//another.domain.com:666/path/a/b?c=d", "another.domain.com"),
            ("ftp://example.co.uk/resource", "example.co.uk"),
        ],
    )
    def test_has_host(self, url: AbsoluteUrl, host: str) -> None:
        assert urls.url_to_host(url) == host

    def test_unsupported_representation(self) -> None:
        with pytest.raises(NotImplementedError):
            urls.url_to_host(AbsoluteUrl("at://did:plc:fakeperson000000000000000/app.bsky.actor.profile/self"))


class TestHostToRegisteredDomain:

    @pytest.mark.parametrize(
        "host, registered_domain",
        [
            ("arxiv.org", "arxiv.org"),
            ("rss.arxiv.org", "arxiv.org"),
            ("cs.arxiv.org", "arxiv.org"),
            ("abc.xxx.com", "xxx.com"),
            ("rss.xxx.com", "xxx.com"),
            ("deep.a.b.xxx.com", "xxx.com"),
            ("foo.co.uk", "foo.co.uk"),
            ("rss.foo.co.uk", "foo.co.uk"),
            ("localhost", "localhost"),
            ("api.localhost", "api.localhost"),
            ("deep.api.localhost", "deep.api.localhost"),
            ("internal", "internal"),
            ("dev.internal", "dev.internal"),
            ("svc.cluster.local", "svc.cluster.local"),
            ("127.0.0.1", "127.0.0.1"),
            ("10.10.10.10", "10.10.10.10"),
        ],
    )
    def test(self, host: str, registered_domain: str) -> None:
        assert urls.host_to_registered_domain(host) == registered_domain
