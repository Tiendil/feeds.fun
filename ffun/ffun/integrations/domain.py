from ffun.integrations.settings import Integration, settings

__all__ = ("Integration", "get_integration")

get_integration = settings.get_integration_by_source
