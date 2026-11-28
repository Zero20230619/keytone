from __future__ import annotations

from pathlib import Path

import pytest

from keytone.sound_library import (
    default_sound_id,
    discover_sounds,
    find_sound,
    import_sound_file,
    unique_destination,
)


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"RIFF")
    return path


def test_discover_order_names_and_ids(tmp_path: Path) -> None:
    builtin = tmp_path / "presets"
    user = tmp_path / "user"
    _touch(builtin / "blue_switch.wav")
    _touch(builtin / "mystery-click.mp3")
    _touch(builtin / "ignore.txt")
    _touch(user / "my space.wav")

    sounds = discover_sounds(builtin, user)
    assert [sound.id for sound in sounds] == [
        "builtin:blue_switch",
        "builtin:mystery-click",
        "user:my space.wav",
    ]
    assert sounds[0].name == "清脆青轴"
    assert sounds[1].name == "Mystery click"
    assert sounds[2].name == "自定义 · My space"
    assert sounds[0].is_builtin is True
    assert sounds[2].is_builtin is False


def test_lookup_and_default(tmp_path: Path) -> None:
    _touch(tmp_path / "a.wav")
    _touch(tmp_path / "blue_switch.wav")
    sounds = discover_sounds(tmp_path, None)
    assert find_sound(sounds, "builtin:blue_switch") is not None
    assert find_sound(sounds, "missing") is None
    assert default_sound_id(sounds) == "builtin:blue_switch"
    assert default_sound_id([sounds[0]]) == "builtin:a"
    assert default_sound_id([]) == ""


def test_import_copies_without_overwriting(tmp_path: Path) -> None:
    source = _touch(tmp_path / "source" / "click.wav")
    user_dir = tmp_path / "sounds"
    first = import_sound_file(source, user_dir)
    second = import_sound_file(source, user_dir)
    assert first == user_dir / "click.wav"
    assert second == user_dir / "click (2).wav"
    assert first.read_bytes() == source.read_bytes()
    assert second.is_file()


def test_import_rejects_wrong_type(tmp_path: Path) -> None:
    source = _touch(tmp_path / "click.ogg")
    with pytest.raises(ValueError):
        import_sound_file(source, tmp_path / "sounds")


def test_import_rejects_large_file(tmp_path: Path) -> None:
    source = tmp_path / "big.wav"
    source.write_bytes(b"0" * (31 * 1024 * 1024))
    with pytest.raises(ValueError, match="过大"):
        import_sound_file(source, tmp_path / "sounds")


def test_safe_unique_destination(tmp_path: Path) -> None:
    destination = unique_destination(tmp_path, Path('bad<>:"/\\name?.wav'))
    assert destination.parent == tmp_path
    assert "<" not in destination.name
    assert destination.suffix == ".wav"
