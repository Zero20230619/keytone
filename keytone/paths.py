"""Filesystem locations used by KeyTone.

The application keeps all mutable data in ``%APPDATA%\\KeyTone`` so that the
one-file executable can live in a read-only folder such as Program Files.
Bundled presets are read from the PyInstaller extraction directory (or the
source tree during development).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "KeyTone"
ENV_DATA_DIR = "KEYTONE_DATA_DIR"


def _bundle_root() -> Path:
    """Return the root that contains bundled resources."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    # <project>/keytone/paths.py -> <project>
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    return _bundle_root().joinpath(*parts)


def bundled_presets_dir() -> Path:
    return resource_path("assets", "presets")


def bundled_icon_path() -> Path:
    return resource_path("assets", "icon.ico")


def bundled_tray_icon_path() -> Path:
    return resource_path("assets", "icon.png")


def data_dir() -> Path:
    """Directory for settings, logs and imported sounds."""
    override = os.environ.get(ENV_DATA_DIR)
    if override:
        return Path(override).expanduser().resolve()

    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    return base / APP_DIR_NAME


def ensure_data_dirs() -> Path:
    root = data_dir()
    (root / "sounds").mkdir(parents=True, exist_ok=True)
    (root / "logs").mkdir(parents=True, exist_ok=True)
    return root


def config_path() -> Path:
    return data_dir() / "config.json"


def log_dir() -> Path:
    return data_dir() / "logs"


def log_path() -> Path:
    return log_dir() / "keytone.log"


def user_sounds_dir() -> Path:
    return data_dir() / "sounds"
