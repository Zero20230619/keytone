"""Manage the per-user Windows "Run at login" entry."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "KeyTone"


def startup_command() -> str:
    """Command written to HKCU\\...\\Run."""
    if getattr(sys, "frozen", False):
        return f'"{Path(sys.executable).resolve()}" --autostart'

    python_exe = Path(sys.executable).resolve()
    pythonw = python_exe.with_name("pythonw.exe")
    runner = pythonw if pythonw.exists() else python_exe

    script = Path(sys.argv[0]).resolve()
    if not script.is_file() or script.suffix.lower() != ".py":
        fallback = Path(__file__).resolve().parent.parent / "main.py"
        if fallback.is_file():
            script = fallback
    return f'"{runner}" "{script}" --autostart'


def is_enabled() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _kind = winreg.QueryValueEx(key, VALUE_NAME)
            return bool(value)
    except FileNotFoundError:
        return False
    except OSError:
        log.exception("Could not read autostart registry value")
        return False


def set_enabled(enabled: bool) -> None:
    """Create or remove the login entry. Raises OSError on failure."""
    if sys.platform != "win32":
        raise OSError("开机自启动仅支持 Windows")

    import winreg

    if enabled:
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(
                key, VALUE_NAME, 0, winreg.REG_SZ, startup_command()
            )
        log.info("Autostart enabled: %s", startup_command())
    else:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, VALUE_NAME)
        except FileNotFoundError:
            pass
        log.info("Autostart disabled")
