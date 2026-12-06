from .server_manager import ServerManager
from .api_key_manager import (
    APIKeyManager,
    get_api_key_manager,
    create_api_keys_config_template,
)

__all__ = [
    "SweepManager",
    "SweepConfig",
    "ServerManager",
    "APIKeyManager",
    "get_api_key_manager",
    "create_api_keys_config_template",
]


def __getattr__(name: str):
    if name in {"SweepManager", "SweepConfig"}:
        from . import sweep_manager

        return getattr(sweep_manager, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
