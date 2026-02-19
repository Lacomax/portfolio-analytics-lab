"""
Thread-safe singleton for the Config instance.
"""

import logging
import threading
import warnings

from .loader import Config

logger = logging.getLogger(__name__)

_config: Config | None = None
_config_lock = threading.Lock()


def get_config(reload: bool = False) -> Config:
    """
    Get the global configuration instance (thread-safe).

    Args:
        reload: If True, forces reload from disk even if already loaded.
                Useful for hot-reload functionality.

    Returns:
        Config instance with settings from config.yaml
    """
    global _config
    with _config_lock:
        if _config is None or reload:
            _config = Config()
            if reload:
                logger.info("Configuration reloaded from config.yaml")
        return _config


def reload_config() -> Config:
    """
    Force reload configuration from disk.

    Deprecated: Use get_config(reload=True) instead.
    """
    warnings.warn(
        "reload_config() is deprecated, use get_config(reload=True) instead",
        DeprecationWarning,
        stacklevel=2,
    )
    return get_config(reload=True)
