"""Global low-level keyboard hook built on pynput."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from pynput import keyboard

log = logging.getLogger(__name__)

HOTKEY_DISPLAY = "Ctrl+Alt+M"
MAPPABLE_KEYS = {
    "space": "space",
    "enter": "enter",
    "backspace": "backspace",
}

_MODIFIER_GROUPS = {
    "ctrl": "ctrl",
    "ctrl_l": "ctrl",
    "ctrl_r": "ctrl",
    "alt": "alt",
    "alt_l": "alt",
    "alt_r": "alt",
    "alt_gr": "alt",
    "shift": "shift",
    "shift_l": "shift",
    "shift_r": "shift",
}


def _key_vk(key: object) -> int | None:
    vk = getattr(key, "vk", None)
    if vk is None:
        value = getattr(key, "value", None)
        vk = getattr(value, "vk", None)
    try:
        return int(vk) if vk is not None else None
    except (TypeError, ValueError):
        return None


def key_identity(key: object) -> str:
    vk = _key_vk(key)
    if vk is not None:
        return f"vk:{vk}"
    char = getattr(key, "char", None)
    if char:
        return f"char:{char.lower()}"
    return f"key:{key}"


def _key_name(key: object) -> str | None:
    if isinstance(key, keyboard.Key):
        return key.name
    return None


def _modifier_group(key: object) -> str | None:
    name = _key_name(key)
    return _MODIFIER_GROUPS.get(name) if name else None


def _is_hotkey_letter(key: object) -> bool:
    if _key_vk(key) == 0x4D:  # VK_M
        return True
    char = getattr(key, "char", None)
    return isinstance(char, str) and char.lower() == "m"


def mappable_key_name(key: object) -> str | None:
    name = _key_name(key)
    if name in MAPPABLE_KEYS:
        return MAPPABLE_KEYS[name]
    return None


class KeyboardHook:
    """Listens globally and calls ``on_key`` for each non-repeat key press.

    Holding a key down produces one sound, matching the physical feel of a
    mechanical switch rather than machine-gun auto-repeat.
    """

    def __init__(
        self,
        on_key: Callable[[str | None], None],
        on_hotkey: Callable[[], None],
    ) -> None:
        self._on_key = on_key
        self._on_hotkey = on_hotkey
        self._listener: keyboard.Listener | None = None
        self._pressed: set[str] = set()
        self._modifiers: set[str] = set()
        self._lock = threading.Lock()

    def start(self) -> None:
        if self._listener is not None:
            return
        self._listener = keyboard.Listener(
            on_press=self._handle_press,
            on_release=self._handle_release,
        )
        self._listener.daemon = True
        self._listener.start()
        # Give the low-level hook a moment to become ready without blocking
        # the UI indefinitely if Windows refuses the hook.
        time.sleep(0.05)
        if not self._listener.is_alive():
            raise RuntimeError("键盘监听线程启动失败")
        log.info("Global keyboard hook started (hotkey %s)", HOTKEY_DISPLAY)

    def _handle_press(self, key: object) -> None:
        try:
            identity = key_identity(key)
            group = _modifier_group(key)
            with self._lock:
                if group:
                    self._modifiers.add(group)
                repeated = identity in self._pressed
                self._pressed.add(identity)
                hotkey = (
                    _is_hotkey_letter(key)
                    and "ctrl" in self._modifiers
                    and "alt" in self._modifiers
                )
            if repeated:
                return

            if hotkey:
                try:
                    self._on_hotkey()
                except Exception:
                    log.exception("Global hotkey callback failed")
                return

            try:
                self._on_key(mappable_key_name(key))
            except Exception:
                log.exception("Keyboard sound callback failed")
        except Exception:
            log.exception("Keyboard press handler failed")

    def _handle_release(self, key: object) -> None:
        try:
            identity = key_identity(key)
            group = _modifier_group(key)
            with self._lock:
                self._pressed.discard(identity)
                if group:
                    self._modifiers.discard(group)
        except Exception:
            log.exception("Keyboard release handler failed")

    def stop(self) -> None:
        listener = self._listener
        self._listener = None
        if listener is not None:
            try:
                listener.stop()
            except Exception:
                log.exception("Could not stop keyboard listener")
            try:
                listener.join(timeout=1.0)
            except Exception:
                pass
        with self._lock:
            self._pressed.clear()
            self._modifiers.clear()
        log.info("Global keyboard hook stopped")
