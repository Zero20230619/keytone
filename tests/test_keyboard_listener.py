from __future__ import annotations

from pynput import keyboard

from keytone.keyboard_listener import (
    KeyboardHook,
    key_identity,
    mappable_key_name,
)


def test_key_identity_and_mappable_names() -> None:
    assert key_identity(keyboard.Key.space) == "vk:32"
    assert key_identity(keyboard.Key.enter) == "vk:13"
    assert key_identity(keyboard.KeyCode.from_vk(65)) == "vk:65"
    assert mappable_key_name(keyboard.Key.space) == "space"
    assert mappable_key_name(keyboard.Key.enter) == "enter"
    assert mappable_key_name(keyboard.Key.backspace) == "backspace"
    assert mappable_key_name(keyboard.Key.shift) is None


def test_repeat_and_hotkey_handling() -> None:
    keys: list[str | None] = []
    hotkeys: list[int] = []
    hook = KeyboardHook(keys.append, lambda: hotkeys.append(1))

    hook._handle_press(keyboard.Key.space)
    hook._handle_press(keyboard.Key.space)  # OS auto-repeat
    hook._handle_release(keyboard.Key.space)
    hook._handle_press(keyboard.Key.space)
    hook._handle_release(keyboard.Key.space)
    assert keys == ["space", "space"]

    m = keyboard.KeyCode.from_vk(0x4D)
    hook._handle_press(keyboard.Key.ctrl_l)
    hook._handle_press(keyboard.Key.alt_l)
    hook._handle_press(m)
    hook._handle_press(m)  # auto-repeat while held
    assert hotkeys == [1]
    hook._handle_release(m)
    hook._handle_press(m)
    assert hotkeys == [1, 1]

    # The hotkey itself must not add another key click for "m".
    before = len(keys)
    hook._handle_press(keyboard.KeyCode.from_vk(0x41))
    assert len(keys) == before + 1

    hook._handle_release(m)
    hook._handle_release(keyboard.Key.alt_l)
    hook._handle_release(keyboard.Key.ctrl_l)
    hook.stop()


def test_m_alone_is_not_a_hotkey() -> None:
    keys: list[str | None] = []
    hotkeys: list[int] = []
    hook = KeyboardHook(keys.append, lambda: hotkeys.append(1))
    m = keyboard.KeyCode.from_vk(0x4D)
    hook._handle_press(m)
    hook._handle_release(m)
    assert hotkeys == []
    assert keys == [None]
    hook.stop()
