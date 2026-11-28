"""Small Windows helpers: DPI awareness, single instance, native messages."""

from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

log = logging.getLogger(__name__)

_IS_WINDOWS = sys.platform == "win32"


def set_dpi_awareness() -> None:
    """Make Tk text crisp on high-DPI displays (Windows 10/11)."""
    if not _IS_WINDOWS:
        return
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE via SetProcessDpiAwarenessContext.
        user32 = ctypes.windll.user32
        context = ctypes.c_void_p(-4)  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
        if user32.SetProcessDpiAwarenessContext(context):
            return
    except (AttributeError, OSError):
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass


def native_message(title: str, text: str, *, error: bool = False) -> None:
    """Show a MessageBox without requiring a Tk root window."""
    if not _IS_WINDOWS:
        print(f"{title}: {text}", file=sys.stderr)
        return
    flags = 0x10 if error else 0x40  # MB_ICONERROR / MB_ICONINFORMATION
    try:
        ctypes.windll.user32.MessageBoxW(None, str(text), str(title), flags)
    except (AttributeError, OSError):
        print(f"{title}: {text}", file=sys.stderr)


class SingleInstance:
    """Named mutex preventing two keyboard hooks / tray icons."""

    def __init__(self, name: str = r"Local\KeyTone.SingleInstance") -> None:
        self._handle: int | None = None
        self.already_running = False
        if not _IS_WINDOWS:
            return
        try:
            kernel32 = ctypes.windll.kernel32
            kernel32.CreateMutexW.argtypes = [
                wintypes.LPVOID,
                wintypes.BOOL,
                wintypes.LPCWSTR,
            ]
            kernel32.CreateMutexW.restype = wintypes.HANDLE
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL
            handle = kernel32.CreateMutexW(None, False, name)
            if handle:
                self._handle = handle
                self.already_running = kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS
        except (AttributeError, OSError):
            log.exception("Could not create single-instance mutex")

    def close(self) -> None:
        if self._handle and _IS_WINDOWS:
            try:
                ctypes.windll.kernel32.CloseHandle(self._handle)
            except (AttributeError, OSError):
                pass
            self._handle = None

    def __enter__(self) -> "SingleInstance":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()
