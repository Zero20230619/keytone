"""Persistent application settings."""

from __future__ import annotations

import json
import logging
import os
import shutil
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from .paths import config_path

log = logging.getLogger(__name__)

CONFIG_VERSION = 1
DEFAULT_VOLUME = 72
KEY_OVERRIDE_KEYS = ("space", "enter", "backspace")


def default_config() -> dict[str, Any]:
    return {
        "version": CONFIG_VERSION,
        "enabled": True,
        "volume": DEFAULT_VOLUME,
        "current_sound": "",
        "key_sounds": {key: None for key in KEY_OVERRIDE_KEYS},
        "autostart": False,
    }


def _as_bool(value: Any, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes", "on"}:
            return True
        if lowered in {"false", "0", "no", "off"}:
            return False
    return fallback


def _normalise(raw: Any) -> dict[str, Any]:
    config = default_config()
    if not isinstance(raw, dict):
        return config

    config["enabled"] = _as_bool(raw.get("enabled"), config["enabled"])

    try:
        volume = int(raw.get("volume", config["volume"]))
    except (TypeError, ValueError):
        volume = config["volume"]
    config["volume"] = max(0, min(100, volume))

    current = raw.get("current_sound")
    if isinstance(current, str):
        config["current_sound"] = current.strip()

    key_sounds = raw.get("key_sounds")
    if isinstance(key_sounds, dict):
        for key in KEY_OVERRIDE_KEYS:
            value = key_sounds.get(key)
            config["key_sounds"][key] = value.strip() if isinstance(value, str) and value.strip() else None

    config["autostart"] = _as_bool(raw.get("autostart"), config["autostart"])
    return config


class ConfigStore:
    """Loads and atomically saves ``config.json``."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else config_path()
        self.data = default_config()
        self._lock = threading.RLock()

    def load(self) -> dict[str, Any]:
        with self._lock:
            if not self.path.exists():
                self.data = default_config()
                return self.data

            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                self.data = _normalise(raw)
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                log.warning("Could not read config %s: %s", self.path, exc)
                self._backup_broken_file()
                self.data = default_config()
            return self.data

    def save(self) -> None:
        """Write settings atomically so a crash cannot truncate the file."""
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "version": CONFIG_VERSION,
                "enabled": bool(self.data["enabled"]),
                "volume": int(self.data["volume"]),
                "current_sound": str(self.data["current_sound"]),
                "key_sounds": {
                    key: self.data["key_sounds"].get(key)
                    for key in KEY_OVERRIDE_KEYS
                },
                "autostart": bool(self.data["autostart"]),
            }
            text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
            fd, temp_name = tempfile.mkstemp(
                prefix="config-", suffix=".tmp", dir=str(self.path.parent)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(text)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temp_name, self.path)
            except Exception:
                try:
                    os.unlink(temp_name)
                except OSError:
                    pass
                raise

    def _backup_broken_file(self) -> None:
        try:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            backup = self.path.with_name(f"config.broken-{stamp}.json")
            shutil.copyfile(self.path, backup)
            log.warning("Backed up unreadable config to %s", backup)
        except OSError:
            pass
