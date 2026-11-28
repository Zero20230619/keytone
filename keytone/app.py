"""Application orchestration: settings, audio, keyboard hook and tray."""

from __future__ import annotations

import logging
import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox
from typing import Callable

from . import autostart
from .audio import AudioDecodeError, AudioEngine, decode_audio_file
from .config import ConfigStore, KEY_OVERRIDE_KEYS
from .keyboard_listener import KeyboardHook, MAPPABLE_KEYS
from .paths import (
    bundled_presets_dir,
    ensure_data_dirs,
    user_sounds_dir,
)
from .sound_library import (
    Sound,
    default_sound_id,
    discover_sounds,
    import_sound_file,
)
from .tray import TrayIcon
from .ui import SettingsWindow

log = logging.getLogger(__name__)


class AppError(RuntimeError):
    pass


class KeyToneApp:
    def __init__(self, config_store: ConfigStore | None = None) -> None:
        ensure_data_dirs()
        self.config_store = config_store or ConfigStore()
        self.config = self.config_store.load()

        self._lock = threading.RLock()
        self._ui_queue: queue.SimpleQueue[Callable[[], None]] = queue.SimpleQueue()
        self._quitting = False
        self._shutdown_done = False
        self._poll_job: str | None = None
        self._volume_save_job: str | None = None
        self._load_failures: list[tuple[Sound, str]] = []

        self.sounds: list[Sound] = []
        self._sound_by_id: dict[str, Sound] = {}
        self.current_sound = ""
        self._enabled = bool(self.config["enabled"])
        self.volume = max(0, min(100, int(self.config["volume"])))
        self.key_sounds: dict[str, str | None] = {
            key: self.config["key_sounds"].get(key) for key in KEY_OVERRIDE_KEYS
        }
        self.autostart_enabled = autostart.is_enabled()

        self.audio = AudioEngine()
        self.window: SettingsWindow | None = None
        self.tray: TrayIcon | None = None
        self.hook: KeyboardHook | None = None
        self.root: tk.Tk | None = None

        try:
            self._initialise_audio_and_library()
        except Exception:
            self.audio.close()
            raise
        self._normalise_state()
        self._save_config(silent=True)

    # ------------------------------------------------------------- startup
    def _initialise_audio_and_library(self) -> None:
        try:
            self.audio.start()
        except Exception as exc:
            self.audio.close()
            raise AppError(
                "无法初始化音频输出。请确认扬声器/耳机已连接，且未被其他程序独占。\n\n"
                f"{exc}"
            ) from exc

        self.audio.set_master_volume(self.volume / 100.0)
        discovered = discover_sounds(bundled_presets_dir(), user_sounds_dir())
        if not discovered:
            raise AppError(
                "没有找到任何音效文件。\n\n"
                f"内置目录：{bundled_presets_dir()}\n"
                f"自定义目录：{user_sounds_dir()}"
            )
        report = self.audio.load_library(discovered)
        self._load_failures = report.failed
        if not report.loaded:
            raise AppError(
                "所有音效文件都无法解码。请查看日志，或重新安装 KeyTone。"
            )
        self._set_library(discovered)

    def _normalise_state(self) -> None:
        loaded_ids = set(self._sound_by_id)
        current = self.config.get("current_sound", "")
        if current not in loaded_ids:
            current = default_sound_id(self.sounds)
        self.current_sound = current

        for key in KEY_OVERRIDE_KEYS:
            value = self.key_sounds.get(key)
            if value and value not in loaded_ids:
                self.key_sounds[key] = None

        self.config["current_sound"] = self.current_sound
        self.config["enabled"] = self._enabled
        self.config["volume"] = self.volume
        self.config["key_sounds"] = dict(self.key_sounds)
        self.config["autostart"] = self.autostart_enabled

    def _set_library(self, discovered: list[Sound]) -> None:
        loaded = [sound for sound in discovered if sound.id in self.audio.sound_ids]
        if not loaded:
            raise AppError("没有可用的音效文件。")
        self.sounds = loaded
        self._sound_by_id = {sound.id: sound for sound in loaded}

    # ------------------------------------------------------------- runtime
    def run(self, *, show_window: bool = True) -> int:
        try:
            self.root = tk.Tk()
            self.root.withdraw()
            self.window = SettingsWindow(self, self.root)
        except Exception:
            log.exception("Could not create the settings window")
            self._shutdown()
            raise

        tray_ok = self._start_tray()
        try:
            self.hook = KeyboardHook(
                on_key=self._on_key,
                on_hotkey=self.toggle_enabled,
            )
            self.hook.start()
        except Exception as exc:
            log.exception("Could not start global keyboard hook")
            messagebox.showerror(
                "KeyTone 启动失败",
                f"无法安装全局键盘监听：\n\n{exc}",
                parent=self.root,
            )
            self._shutdown()
            return 1

        self._poll_ui_queue()
        if show_window:
            self.root.after(0, self.window.show)
        elif not tray_ok:
            self.root.after(0, self.window.show)
            self.root.after(
                250,
                lambda: messagebox.showwarning(
                    "托盘不可用",
                    "系统托盘初始化失败，窗口将保持显示。关闭窗口会退出 KeyTone。",
                    parent=self.root,
                ),
            )

        if self._load_failures:
            count = len(self._load_failures)
            self.root.after(
                500,
                lambda: self.window and self.window.set_notice(
                    f"{count} 个音效文件加载失败，详见日志"
                ),
            )

        try:
            self.root.mainloop()
        finally:
            if not self._shutdown_done:
                self._shutdown()
        return 0

    def _start_tray(self) -> bool:
        try:
            self.tray = TrayIcon(self)
            self.tray.start()
            return True
        except Exception:
            log.exception("Could not create tray icon")
            self.tray = None
            return False

    @property
    def tray_available(self) -> bool:
        return self.tray is not None and self.tray.available

    # --------------------------------------------------------------- audio
    def _on_key(self, key: str | None) -> None:
        if not self._enabled:
            return
        sound_id = self.current_sound
        if key in MAPPABLE_KEYS:
            override = self.key_sounds.get(key)
            if override:
                sound_id = override
        if sound_id:
            self.audio.trigger(sound_id)

    def preview_sound(self, sound_id: str | None = None) -> bool:
        target = sound_id or self.current_sound
        if not target or target not in self._sound_by_id:
            return False
        return self.audio.trigger(target)

    def set_volume(self, volume: int) -> None:
        self.volume = max(0, min(100, int(volume)))
        self.audio.set_master_volume(self.volume / 100.0)
        self.config["volume"] = self.volume
        if self.root is None:
            self._save_config()
            return
        if self._volume_save_job is not None:
            try:
                self.root.after_cancel(self._volume_save_job)
            except tk.TclError:
                pass
        self._volume_save_job = self.root.after(300, self._flush_volume)

    def _flush_volume(self) -> None:
        self._volume_save_job = None
        self._save_config()

    # --------------------------------------------------------------- state
    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._enabled = bool(enabled)
        self.post(self._after_enabled_changed)

    def toggle_enabled(self) -> None:
        with self._lock:
            self._enabled = not self._enabled
        self.post(self._after_enabled_changed)

    def _after_enabled_changed(self) -> None:
        self.config["enabled"] = bool(self._enabled)
        self._save_config()
        if self.window:
            self.window.sync_enabled()
        if self.tray:
            self.tray.refresh()

    def select_sound(self, sound_id: str, *, preview: bool = False) -> bool:
        if sound_id not in self._sound_by_id:
            log.warning("Tried to select unknown sound %s", sound_id)
            return False
        self.current_sound = sound_id
        self.config["current_sound"] = sound_id
        self._save_config()
        if self.window:
            self.window.sync_sound_choices()
        if self.tray:
            self.tray.refresh()
        if preview:
            self.preview_sound(sound_id)
        return True

    def set_key_sound(self, key: str, sound_id: str | None) -> None:
        if key not in KEY_OVERRIDE_KEYS:
            return
        if sound_id and sound_id not in self._sound_by_id:
            sound_id = None
        self.key_sounds[key] = sound_id
        self.config["key_sounds"] = dict(self.key_sounds)
        self._save_config()
        if self.window:
            self.window.sync_sound_choices()

    def set_autostart(self, enabled: bool) -> bool:
        try:
            autostart.set_enabled(bool(enabled))
        except Exception as exc:
            log.exception("Could not change autostart")
            if self.root:
                messagebox.showerror(
                    "无法修改开机自启动",
                    f"写入注册表失败：\n\n{exc}",
                    parent=self.root,
                )
            return False
        self.autostart_enabled = bool(enabled)
        self.config["autostart"] = self.autostart_enabled
        self._save_config()
        if self.window:
            self.window.sync_autostart()
        return True

    # ------------------------------------------------------------- library
    def import_sound(self, source: Path) -> Sound:
        source = Path(source)
        # Validate before copying anything into the library.
        try:
            decode_audio_file(source, self.audio.samplerate)
        except AudioDecodeError:
            raise
        except Exception as exc:
            raise AudioDecodeError(f"无法读取音频：{exc}") from exc

        destination = import_sound_file(source, user_sounds_dir())
        discovered = discover_sounds(bundled_presets_dir(), user_sounds_dir())
        report = self.audio.load_library(discovered)
        self._set_library(discovered)
        self._load_failures = report.failed

        imported = next(
            (sound for sound in self.sounds if sound.path == destination), None
        )
        if imported is None:
            raise AppError("音频已复制，但无法加入音效列表，请查看日志。")

        self.current_sound = imported.id
        self.config["current_sound"] = imported.id
        self._save_config()
        if self.window:
            self.window.sync_sound_choices()
            self.window.sync_all()
        if self.tray:
            self.tray.refresh()
        self.preview_sound(imported.id)
        return imported

    def refresh_library(self) -> None:
        discovered = discover_sounds(bundled_presets_dir(), user_sounds_dir())
        report = self.audio.load_library(discovered)
        self._set_library(discovered)
        self._load_failures = report.failed

        if self.current_sound not in self._sound_by_id:
            self.current_sound = default_sound_id(self.sounds)
        for key in KEY_OVERRIDE_KEYS:
            value = self.key_sounds.get(key)
            if value and value not in self._sound_by_id:
                self.key_sounds[key] = None
        self.config["current_sound"] = self.current_sound
        self.config["key_sounds"] = dict(self.key_sounds)
        self._save_config()

        if self.window:
            self.window.sync_all()
            message = f"已刷新：{len(self.sounds)} 个音效"
            if report.failed:
                message += f"，{len(report.failed)} 个加载失败"
            self.window.set_notice(message)
        if self.tray:
            self.tray.refresh()

    def open_sound_folder(self) -> None:
        path = user_sounds_dir()
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(str(path))  # type: ignore[attr-defined]

    # -------------------------------------------------------------- window
    def show_window(self) -> None:
        if self._quitting or self.window is None:
            return
        self.window.show()

    def hide_window(self) -> None:
        if not self.tray_available:
            if self.window:
                messagebox.showwarning(
                    "无法隐藏",
                    "系统托盘不可用，关闭窗口将退出程序。",
                    parent=self.root,
                )
            return
        if self.window:
            self.window.hide()

    def set_notice(self, text: str, *, error: bool = False) -> None:
        if self.window:
            self.window.set_notice(text, error=error)

    # ----------------------------------------------------------- ui thread
    def post(self, callback: Callable[[], None]) -> None:
        """Run ``callback`` on the Tk main thread."""
        self._ui_queue.put(callback)

    def _poll_ui_queue(self) -> None:
        self._poll_job = None
        for _ in range(100):
            try:
                callback = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                callback()
            except Exception:
                log.exception("UI queue callback failed")
            if self._shutdown_done:
                break
        if self.root is not None:
            try:
                self._poll_job = self.root.after(30, self._poll_ui_queue)
            except tk.TclError:
                self._poll_job = None

    # -------------------------------------------------------------- config
    def _save_config(self, *, silent: bool = False) -> None:
        try:
            self.config_store.save()
        except Exception as exc:
            log.exception("Could not save config")
            if not silent and self.window:
                self.window.set_notice(f"设置保存失败：{exc}")

    # -------------------------------------------------------------- shutdown
    def quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        if self.root is not None:
            try:
                self.post(self._shutdown)
            except Exception:
                self._shutdown()
        else:
            self._shutdown()

    def _shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._quitting = True
        log.info("Shutting down")
        if self.root is not None and self._poll_job is not None:
            try:
                self.root.after_cancel(self._poll_job)
            except tk.TclError:
                pass
            self._poll_job = None
        if self.root is not None and self._volume_save_job is not None:
            try:
                self.root.after_cancel(self._volume_save_job)
            except tk.TclError:
                pass
            self._volume_save_job = None

        self.config["enabled"] = bool(self._enabled)
        self.config["volume"] = int(self.volume)
        self.config["current_sound"] = self.current_sound
        self.config["key_sounds"] = dict(self.key_sounds)
        self.config["autostart"] = self.autostart_enabled
        self._save_config(silent=True)

        if self.hook is not None:
            self.hook.stop()
            self.hook = None
        if self.tray is not None:
            self.tray.stop()
            self.tray = None
        self.audio.close()
        if self.window is not None:
            try:
                self.window.hide()
            except Exception:
                pass
        if self.root is not None:
            try:
                self.root.destroy()
            except tk.TclError:
                pass
            self.root = None
        log.info("Shutdown complete")
