from __future__ import annotations

from keytone.app import KeyToneApp
from keytone.config import KEY_OVERRIDE_KEYS


class _FakeAudio:
    def __init__(self) -> None:
        self.played: list[str] = []

    def trigger(self, sound_id: str, gain: float = 1.0) -> bool:
        self.played.append(sound_id)
        return True


def _fake_app() -> KeyToneApp:
    app = KeyToneApp.__new__(KeyToneApp)
    app._enabled = True
    app.current_sound = "builtin:blue_switch"
    app.key_sounds = {key: None for key in KEY_OVERRIDE_KEYS}
    app.audio = _FakeAudio()
    return app


def test_global_and_per_key_routing() -> None:
    app = _fake_app()
    app._on_key(None)
    assert app.audio.played == ["builtin:blue_switch"]

    app.key_sounds["space"] = "builtin:red_switch"
    app._on_key("space")
    assert app.audio.played[-1] == "builtin:red_switch"

    app._on_key("enter")
    assert app.audio.played[-1] == "builtin:blue_switch"


def test_disabled_app_does_not_trigger() -> None:
    app = _fake_app()
    app._enabled = False
    app._on_key("space")
    assert app.audio.played == []
