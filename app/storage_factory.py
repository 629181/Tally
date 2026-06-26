from __future__ import annotations

import sys

from app.remote_storage import RemoteDatabaseManager
from app.storage import DatabaseManager
from app.runtime_config import RuntimeConfig


def create_storage_manager(config: RuntimeConfig):
    api_base_url = str(config.api_base_url or '').strip()
    if api_base_url:
        remote = RemoteDatabaseManager(config.api_base_url, config.db_path)
        try:
            remote.initialize()
            return remote
        except Exception as exc:
            if bool(getattr(config, 'cloud_only', False)):
                raise RuntimeError(
                    f"Cloud-only mode is enabled and cloud API is unavailable at {config.api_base_url}: {exc}"
                ) from exc
            print(
                f"Cloud API unavailable at {config.api_base_url}; falling back to local SQLite. Details: {exc}",
                file=sys.stderr,
            )
    elif bool(getattr(config, 'cloud_only', False)):
        raise RuntimeError("Cloud-only mode is enabled but api_base_url is not configured.")
    return DatabaseManager(config.db_path)
