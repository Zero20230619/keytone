from __future__ import annotations

import json
from pathlib import Path

from keytone.config import ConfigStore, KEY_OVERRIDE_KEYS, default_config


def test_defaults_and_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    store = ConfigStore(path)
    data = store.load()
    assert data["enabled"] is True
    assert data["volume"] == 72
    assert set(data["key_sounds"]) == set(KEY_OVERRIDE_KEYS)

    data["enabled"] = False
    data["volume"] = 38
    data["current_sound"] = "builtin:red_switch"
    data["key_sounds"]["space"] = "user:space.wav"
    store.save()

    reloaded = ConfigStore(path).load()
    assert reloaded["enabled"] is False
    assert reloaded["volume"] == 38
    assert reloaded["current_sound"] == "builtin:red_switch"
    assert reloaded["key_sounds"]["space"] == "user:space.wav"
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == 1


def test_invalid_values_are_normalised(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "enabled": "false",
                "volume": 999,
                "key_sounds": {"space": "", "enter": 42, "backspace": "x"},
            }
        ),
        encoding="utf-8",
    )
    data = ConfigStore(path).load()
    assert data["enabled"] is False
    assert data["volume"] == 100
    assert data["key_sounds"]["space"] is None
    assert data["key_sounds"]["enter"] is None
    assert data["key_sounds"]["backspace"] == "x"


def test_corrupt_file_is_backed_up(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("{ definitely not json", encoding="utf-8")
    data = ConfigStore(path).load()
    assert data == default_config()
    backups = list(tmp_path.glob("config.broken-*.json"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8").startswith("{ definitely")


def test_missing_file_uses_defaults(tmp_path: Path) -> None:
    store = ConfigStore(tmp_path / "absent" / "config.json")
    assert store.load() == default_config()
    store.save()
    assert store.path.is_file()
