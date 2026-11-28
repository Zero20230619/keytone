"""Windows system tray icon and menu."""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

import pystray
from PIL import Image, ImageDraw

from .keyboard_listener import HOTKEY_DISPLAY
from .paths import bundled_tray_icon_path

if TYPE_CHECKING:
    from .app import KeyToneApp

log = logging.getLogger(__name__)


def _fallback_icon() -> Image.Image:
    image = Image.new("RGBA", (64, 64), (31, 41, 55, 255))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((8, 12, 56, 52), radius=10, fill=(249, 250, 251, 255))
    draw.rounded_rectangle((12, 36, 52, 48), radius=6, fill=(47, 111, 237, 255))
    draw.rounded_rectangle((18, 20, 26, 30), radius=2, fill=(31, 41, 55, 255))
    draw.rounded_rectangle((30, 20, 38, 30), radius=2, fill=(31, 41, 55, 255))
    draw.rounded_rectangle((42, 20, 50, 30), radius=2, fill=(31, 41, 55, 255))
    return image


def _load_icon() -> Image.Image:
    path = bundled_tray_icon_path()
    try:
        if path.is_file():
            with Image.open(path) as image:
                return image.convert("RGBA").copy()
    except Exception:
        log.exception("Could not load tray icon %s", path)
    return _fallback_icon()


class TrayIcon:
    def __init__(self, app: "KeyToneApp") -> None:
        self._app = app
        self._icon: pystray.Icon | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._failed = False
        self._ready_ok = False

    def start(self) -> None:
        icon = pystray.Icon(
            "KeyTone",
            _load_icon(),
            "KeyTone 机械键盘音效",
            self._build_menu(),
        )
        self._icon = icon
        self._thread = threading.Thread(
            target=self._run, name="KeyToneTray", daemon=True
        )
        self._thread.start()
        # pystray creates its message window synchronously in run().  Check
        # quickly so the UI can avoid "hide to a tray that does not exist".
        started = self._ready.wait(timeout=2.0)
        if not started or not self._ready_ok or self._failed or not self._thread.is_alive():
            raise RuntimeError("系统托盘初始化失败")
        log.info("Tray icon started")

    def _run(self) -> None:
        def setup(icon: pystray.Icon) -> None:
            try:
                icon.visible = True
            finally:
                self._ready_ok = True
                self._ready.set()

        try:
            assert self._icon is not None
            self._icon.run(setup=setup)
        except Exception:
            self._failed = True
            self._ready.set()
            log.exception("Tray icon thread failed")

    def _build_menu(self) -> pystray.Menu:
        app = self._app

        sound_items = []
        if app.sounds:
            for sound in app.sounds:
                sound_items.append(
                    pystray.MenuItem(
                        sound.name,
                        self._make_select(sound.id),
                        checked=lambda item, sid=sound.id: app.current_sound == sid,
                        radio=True,
                    )
                )
        else:
            sound_items.append(pystray.MenuItem("（没有可用音效）", None, enabled=False))

        return pystray.Menu(
            pystray.MenuItem("打开设置", self._open_settings, default=True),
            pystray.MenuItem(
                "启用音效",
                self._toggle_enabled,
                checked=lambda _item: app.enabled,
            ),
            pystray.MenuItem("选择音效", pystray.Menu(*sound_items)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                f"静音快捷键：{HOTKEY_DISPLAY}", None, enabled=False
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出 KeyTone", self._quit),
        )

    def _make_select(self, sound_id: str):
        def select(_icon: pystray.Icon, _item: pystray.MenuItem) -> None:
            self._app.post(lambda: self._app.select_sound(sound_id))

        return select

    def _open_settings(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self._app.post(self._app.show_window)

    def _toggle_enabled(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self._app.post(lambda: self._app.set_enabled(not self._app.enabled))

    def _quit(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self._app.post(self._app.quit)

    def refresh(self) -> None:
        icon = self._icon
        if icon is None:
            return
        try:
            icon.title = (
                "KeyTone 机械键盘音效 · 已启用"
                if self._app.enabled
                else "KeyTone 机械键盘音效 · 已静音"
            )
            icon.menu = self._build_menu()
            icon.update_menu()
        except Exception:
            log.exception("Could not update tray menu")

    def stop(self) -> None:
        icon = self._icon
        self._icon = None
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                log.exception("Could not stop tray icon")
        thread = self._thread
        self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        log.info("Tray icon stopped")

    @property
    def available(self) -> bool:
        return (
            self._icon is not None
            and self._thread is not None
            and self._thread.is_alive()
            and not self._failed
        )
