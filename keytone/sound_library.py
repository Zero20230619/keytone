"""Discovery, naming and import of sound files."""

from __future__ import annotations

import logging
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

SUPPORTED_EXTENSIONS = {".wav", ".mp3"}

BUILTIN_LABELS = {
    "blue_switch": "清脆青轴",
    "red_switch": "低沉红轴",
    "typewriter": "复古打字机",
    "brown_tactile": "段落茶轴",
}

KEY_LABELS = {
    "space": "空格",
    "enter": "回车 Enter",
    "backspace": "退格 Backspace",
}


@dataclass(frozen=True)
class Sound:
    id: str
    name: str
    path: Path
    is_builtin: bool

    @property
    def source_label(self) -> str:
        return "内置" if self.is_builtin else "导入"


def _pretty_name(stem: str) -> str:
    text = re.sub(r"[_-]+", " ", stem).strip()
    return text[:1].upper() + text[1:] if text else stem


def discover_sounds(
    builtin_dir: Path | None,
    user_dir: Path | None,
) -> list[Sound]:
    """Return built-in presets first, then user-imported sounds."""
    sounds: list[Sound] = []

    if builtin_dir and builtin_dir.is_dir():
        for path in sorted(builtin_dir.iterdir(), key=lambda p: p.name.lower()):
            if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            stem = path.stem
            name = BUILTIN_LABELS.get(stem, _pretty_name(stem))
            sounds.append(
                Sound(
                    id=f"builtin:{stem}",
                    name=name,
                    path=path,
                    is_builtin=True,
                )
            )

    if user_dir and user_dir.is_dir():
        for path in sorted(user_dir.iterdir(), key=lambda p: p.name.lower()):
            if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            name = f"自定义 · {_pretty_name(path.stem)}"
            sounds.append(
                Sound(
                    id=f"user:{path.name}",
                    name=name,
                    path=path,
                    is_builtin=False,
                )
            )

    return sounds


def find_sound(sounds: list[Sound], sound_id: str | None) -> Sound | None:
    if not sound_id:
        return None
    return next((sound for sound in sounds if sound.id == sound_id), None)


def default_sound_id(sounds: list[Sound]) -> str:
    preferred = find_sound(sounds, "builtin:blue_switch")
    if preferred:
        return preferred.id
    return sounds[0].id if sounds else ""


def _safe_stem(stem: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem).strip(" .")
    cleaned = cleaned[:80].rstrip(" .")
    return cleaned or "imported"


def unique_destination(user_dir: Path, source: Path) -> Path:
    user_dir.mkdir(parents=True, exist_ok=True)
    stem = _safe_stem(source.stem)
    suffix = source.suffix.lower()
    candidate = user_dir / f"{stem}{suffix}"
    counter = 2
    while candidate.exists():
        candidate = user_dir / f"{stem} ({counter}){suffix}"
        counter += 1
    return candidate


def import_sound_file(source: Path, user_dir: Path) -> Path:
    """Copy a validated WAV/MP3 into the user sound directory."""
    source = Path(source)
    if source.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValueError("仅支持 .wav 和 .mp3 音频文件")
    if not source.is_file():
        raise FileNotFoundError(f"找不到音频文件：{source}")
    if source.stat().st_size > 30 * 1024 * 1024:
        raise ValueError("音频文件过大（最大 30 MB）")

    destination = unique_destination(user_dir, source)
    shutil.copy2(source, destination)
    log.info("Imported sound %s -> %s", source, destination)
    return destination
