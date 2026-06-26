from __future__ import annotations

import json
import logging
import subprocess
import sys
import time
from pathlib import Path

from .runtime_config import RuntimeConfig


def _resolve_path(base_dir: Path, raw_path: str, fallback: Path) -> Path:
    text = str(raw_path or "").strip()
    if not text:
        return fallback
    candidate = Path(text).expanduser()
    if candidate.is_absolute():
        return candidate
    return (base_dir / candidate).resolve()


def start_api_if_configured(base_dir: Path, config: RuntimeConfig) -> str | None:
    command = str(config.api_start_command or "").strip()
    if not command:
        return None

    working_dir = _resolve_path(base_dir, config.api_start_working_dir, base_dir)
    try:
        creationflags = 0
        if sys.platform.startswith("win"):
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS

        subprocess.Popen(
            command,
            cwd=str(working_dir),
            shell=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        return f"API start command launched from {working_dir}."
    except Exception as exc:
        return f"API start command failed: {exc}"


def run_startup_sync_once(base_dir: Path, config: RuntimeConfig) -> tuple[bool, str]:
    if not config.startup_sync_enabled:
        return True, "Startup sync disabled."

    sync_config_path = _resolve_path(
        base_dir,
        config.startup_sync_config_path,
        base_dir / "sync_service" / "sync_config.json",
    )
    if not sync_config_path.exists():
        return False, f"Startup sync config not found: {sync_config_path}"

    try:
        sync_config = json.loads(sync_config_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, f"Cannot read startup sync config: {exc}"

    backend_url = str(sync_config.get("backend_url", "") or "").strip()
    if not backend_url:
        return False, "Startup sync skipped because backend_url is empty in sync_config.json."

    try:
        if str(base_dir) not in sys.path:
            sys.path.insert(0, str(base_dir))
        from sync_service import tally_sync  # type: ignore[import]
    except Exception as exc:
        return False, f"Cannot import sync_service.tally_sync: {exc}"

    logger = logging.getLogger("startup_sync")
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())

    start = time.time()
    try:
        tally_sync.run_sync(sync_config, once=True, logger=logger)
    except Exception as exc:
        return False, f"Startup sync run failed: {exc}"

    elapsed = time.time() - start
    return True, f"Startup sync completed in {elapsed:.1f}s."


def run_startup_orchestration(base_dir: Path, config: RuntimeConfig) -> list[str]:
    notes: list[str] = []

    api_note = start_api_if_configured(base_dir, config)
    if api_note:
        notes.append(api_note)

    sync_ok, sync_note = run_startup_sync_once(base_dir, config)
    if not sync_ok:
        notes.append(f"Warning: {sync_note}")
    else:
        notes.append(sync_note)

    return notes
