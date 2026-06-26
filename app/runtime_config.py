from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


DEFAULT_UPDATE_MANIFEST_URL = "https://downloads.nextgeneng.co.in/tally/update-manifest.json"


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "on"}:
        return True
    if text in {"0", "false", "no", "n", "off"}:
        return False
    return default


@dataclass
class RuntimeConfig:
    app_name: str
    app_version: str
    db_path: Path
    update_manifest_url: str
    update_check_enabled: bool
    api_base_url: str
    cloud_only: bool = False
    startup_sync_enabled: bool = False
    startup_sync_config_path: str = ""
    api_start_command: str = ""
    api_start_working_dir: str = ""


def _load_json_config(base_dir: Path) -> dict[str, Any]:
    config_path = base_dir / "config" / "runtime_config.json"
    if not config_path.exists():
        return {}
    try:
        return json.loads(config_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _resolve_update_manifest_url(raw_value: Any) -> str:
    url = str(raw_value or "").strip()
    if not url:
        return DEFAULT_UPDATE_MANIFEST_URL
    lowered = url.casefold()
    # Guard older placeholder configs that shipped with example URLs.
    if "your-domain.com" in lowered or "example.com" in lowered:
        return DEFAULT_UPDATE_MANIFEST_URL
    return url


def _default_shared_db_path() -> Path:
    program_data = Path(os.getenv("PROGRAMDATA") or "C:/ProgramData")
    return program_data / "OSFollowUpSuite" / "data" / "payment_followup.db"


def _default_user_db_path() -> Path:
    local_app_data = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    return local_app_data / "OSFollowUpSuite" / "data" / "payment_followup.db"


def _resolve_db_path(base_dir: Path, db_path_raw: str) -> Path:
    expanded = Path(os.path.expandvars(db_path_raw)).expanduser()
    if expanded.is_absolute():
        return expanded
    if getattr(sys, "frozen", False):
        return (_default_shared_db_path().parent / expanded.name).resolve()
    return (base_dir / expanded).resolve()


def _migrate_legacy_local_db(base_dir: Path, db_path: Path) -> None:
    if not getattr(sys, "frozen", False):
        return
    if db_path.exists():
        return
    legacy_db = (base_dir / "data" / "payment_followup.db").resolve()
    if not legacy_db.exists():
        return
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(legacy_db, db_path)
    except Exception:
        # Non-fatal: app can continue and create an empty DB.
        return


def _is_db_path_writable(db_path: Path) -> bool:
    try:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        if db_path.exists():
            with db_path.open("a+b"):
                pass
            return True
        with db_path.open("wb"):
            pass
        db_path.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def _resolve_writable_db_path(base_dir: Path, db_path_raw: str) -> Path:
    configured_path = _resolve_db_path(base_dir, db_path_raw)
    _migrate_legacy_local_db(base_dir, configured_path)
    if _is_db_path_writable(configured_path):
        return configured_path

    user_path = _default_user_db_path()
    if configured_path != user_path and configured_path.exists() and not user_path.exists():
        try:
            user_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(configured_path, user_path)
        except Exception:
            # Non-fatal: continue with an empty DB in the fallback location.
            pass

    if _is_db_path_writable(user_path):
        print(
            f"Configured DB path is not writable: {configured_path}. Falling back to user DB path: {user_path}",
            file=sys.stderr,
        )
        return user_path

    return configured_path


def load_runtime_config(base_dir: Path, app_name: str) -> RuntimeConfig:
    file_config = _load_json_config(base_dir)

    app_version = str(
        os.getenv("TALLY_APP_VERSION")
        or file_config.get("app_version")
        or "0.1.0"
    ).strip()

    update_manifest_url = _resolve_update_manifest_url(
        os.getenv("TALLY_UPDATE_MANIFEST_URL")
        or file_config.get("update_manifest_url")
    )

    update_check_enabled = _as_bool(
        os.getenv("TALLY_UPDATE_CHECK_ENABLED", file_config.get("update_check_enabled", True)),
        default=True,
    )

    api_base_url = str(
        os.getenv("TALLY_API_BASE_URL")
        or file_config.get("api_base_url")
        or ""
    ).strip()

    cloud_only = _as_bool(
        os.getenv("TALLY_CLOUD_ONLY", file_config.get("cloud_only", bool(api_base_url))),
        default=bool(api_base_url),
    )

    startup_sync_enabled = _as_bool(
        os.getenv("TALLY_STARTUP_SYNC_ENABLED", file_config.get("startup_sync_enabled", False)),
        default=False,
    )

    startup_sync_config_path = str(
        os.getenv("TALLY_STARTUP_SYNC_CONFIG_PATH")
        or file_config.get("startup_sync_config_path")
        or ""
    ).strip()

    api_start_command = str(
        os.getenv("TALLY_API_START_COMMAND")
        or file_config.get("api_start_command")
        or ""
    ).strip()

    api_start_working_dir = str(
        os.getenv("TALLY_API_START_WORKING_DIR")
        or file_config.get("api_start_working_dir")
        or ""
    ).strip()

    db_path_raw = str(
        os.getenv("TALLY_DB_PATH")
        or file_config.get("db_path")
        or (_default_shared_db_path() if getattr(sys, "frozen", False) else (base_dir / "data" / "payment_followup.db"))
    ).strip()
    if cloud_only and api_base_url:
        # Cloud-only mode should not probe/create a local SQLite DB file.
        db_path = _resolve_db_path(base_dir, db_path_raw)
    else:
        db_path = _resolve_writable_db_path(base_dir, db_path_raw)

    return RuntimeConfig(
        app_name=app_name,
        app_version=app_version,
        db_path=db_path,
        update_manifest_url=update_manifest_url,
        update_check_enabled=update_check_enabled,
        api_base_url=api_base_url,
        cloud_only=cloud_only,
        startup_sync_enabled=startup_sync_enabled,
        startup_sync_config_path=startup_sync_config_path,
        api_start_command=api_start_command,
        api_start_working_dir=api_start_working_dir,
    )
