from __future__ import annotations

import json
import webbrowser
from dataclasses import dataclass
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

from PyQt5.QtWidgets import QMessageBox, QWidget


def _normalize_version(value: str) -> tuple[int, ...]:
    cleaned = (value or "").strip().lstrip("vV")
    parts = []
    for chunk in cleaned.split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits or 0))
    return tuple(parts) if parts else (0,)


@dataclass
class UpdateManifest:
    latest_version: str
    download_url: str
    notes: str


def fetch_update_manifest(manifest_url: str, timeout: float = 4.0) -> UpdateManifest | None:
    if not manifest_url:
        return None
    try:
        with urlopen(manifest_url, timeout=timeout) as response:
            # Accept UTF-8 BOM-prefixed JSON too (common with some Windows publishing tools).
            payload = json.loads(response.read().decode("utf-8-sig"))
    except (URLError, TimeoutError, ValueError, OSError):
        return None

    latest_version = str(payload.get("latest_version") or "").strip()
    download_url = str(payload.get("download_url") or "").strip()
    notes = str(payload.get("notes") or "").strip()

    if not latest_version:
        return None
    return UpdateManifest(
        latest_version=latest_version,
        download_url=download_url,
        notes=notes,
    )


def check_for_update(current_version: str, manifest_url: str) -> UpdateManifest | None:
    manifest = fetch_update_manifest(manifest_url)
    if not manifest:
        return None
    if _normalize_version(manifest.latest_version) <= _normalize_version(current_version):
        return None
    return manifest


def prompt_update_if_available(
    parent: QWidget | None,
    app_name: str,
    current_version: str,
    manifest_url: str,
) -> bool:
    manifest = check_for_update(current_version, manifest_url)
    if not manifest:
        return False

    notes_block = f"\n\nRelease notes:\n{manifest.notes}" if manifest.notes else ""
    message = (
        f"A new version of {app_name} is available.\n\n"
        f"Current version: {current_version}\n"
        f"Latest version: {manifest.latest_version}"
        f"{notes_block}\n\n"
        "Click Yes to open the download page now."
    )
    answer = QMessageBox.question(
        parent,
        "Update Available",
        message,
        QMessageBox.Yes | QMessageBox.No,
        QMessageBox.Yes,
    )
    if answer == QMessageBox.Yes and manifest.download_url:
        webbrowser.open(manifest.download_url)
    return True
