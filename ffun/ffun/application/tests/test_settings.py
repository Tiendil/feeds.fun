from ipaddress import ip_address

import pydantic
import pytest
from pytest_mock import MockerFixture

from ffun.application.settings import Settings


class TestSettings:
    def test_origin_must_be_redefined_in_prod(self) -> None:
        with pytest.raises(ValueError):
            Settings(environment="prod")

        settings = Settings(environment="prod", origins=("http://localhost:3000", "http://localhost:3001"))

        assert settings.origins == ("http://localhost:3000", "http://localhost:3001")

    def test_ip_whitelist__deduplicates_exact_addresses(self, mocker: MockerFixture) -> None:
        mocker.patch.dict(
            "os.environ", {"FFUN_IP_WHITELIST": '["10.1.1.1", "::ffff:10.1.1.1", "10.1.1.1", "fd00::1"]'}
        )

        assert Settings().ip_whitelist == {
            ip_address("10.1.1.1"),
            ip_address("::ffff:10.1.1.1"),
            ip_address("fd00::1"),
        }

    @pytest.mark.parametrize("value", ['["10.1.1.0/24"]', '["news.example"]'])
    def test_ip_whitelist__rejects_invalid_entries(self, mocker: MockerFixture, value: str) -> None:
        mocker.patch.dict("os.environ", {"FFUN_IP_WHITELIST": value})

        with pytest.raises(pydantic.ValidationError, match="ip_whitelist"):
            Settings()
