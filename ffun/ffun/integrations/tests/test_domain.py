from typing import cast

from ffun.integrations.domain import Integration, get_integration
from ffun.integrations.settings import Integration as SettingsIntegration
from ffun.integrations.settings import settings


class TestGetIntegration:
    def test_reexports_the_lookup_method(self) -> None:
        assert get_integration == settings.get_integration_by_source


class TestIntegration:
    def test_reexports_the_settings_class(self) -> None:
        assert cast(type[object], Integration) is cast(type[object], SettingsIntegration)
