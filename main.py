"""KeyTone entry point."""

from __future__ import annotations

import argparse
import ctypes
import logging
import logging.handlers
import sys
import threading
from keytone.app import AppError, KeyToneApp
from keytone.config import ConfigStore
from keytone.paths import ensure_data_dirs, log_path
from keytone.winutil import SingleInstance, native_message, set_dpi_awareness

log = logging.getLogger(__name__)

APP_USER_MODEL_ID = "KeyTone.MechanicalKeyboard.Sound"


def setup_logging() -> None:
    ensure_data_dirs()
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-7s | %(threadName)-16s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.handlers.RotatingFileHandler(
        log_path(),
        maxBytes=1_500_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)
    root.addHandler(file_handler)

    if sys.stderr is not None:
        stream = logging.StreamHandler()
        stream.setFormatter(formatter)
        stream.setLevel(logging.INFO)
        root.addHandler(stream)

    logging.getLogger("PIL").setLevel(logging.WARNING)
    logging.getLogger("pystray").setLevel(logging.WARNING)

    def thread_hook(args: threading.ExceptHookArgs) -> None:
        log.error(
            "Unhandled exception in thread %s",
            args.thread.name if args.thread else "?",
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    threading.excepthook = thread_hook


def set_app_user_model_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            APP_USER_MODEL_ID
        )
    except (AttributeError, OSError):
        pass


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument(
        "--autostart",
        action="store_true",
        help="由登录启动项调用，启动后直接进入托盘",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="即使通过 --autostart 启动也显示设置窗口",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    ensure_data_dirs()
    setup_logging()
    set_dpi_awareness()
    set_app_user_model_id()

    log.info("=" * 60)
    log.info(
        "KeyTone starting (frozen=%s, python=%s)",
        getattr(sys, "frozen", False),
        sys.version.split()[0],
    )

    try:
        from keytone import __version__

        log.info("Version %s", __version__)
    except Exception:
        pass

    with SingleInstance() as guard:
        if guard.already_running:
            log.info("Another KeyTone instance is already running")
            if not args.autostart:
                native_message(
                    "KeyTone",
                    "KeyTone 已经在运行。\n\n请双击系统托盘中的 KeyTone 图标打开设置。",
                )
            return 0

        app: KeyToneApp | None = None
        try:
            app = KeyToneApp(ConfigStore())
            return app.run(show_window=not args.autostart or args.show)
        except AppError as exc:
            log.exception("Startup failed")
            native_message(
                "KeyTone 启动失败",
                f"{exc}\n\n日志文件：\n{log_path()}",
                error=True,
            )
            return 1
        except Exception as exc:
            log.exception("Unexpected startup failure")
            native_message(
                "KeyTone 启动失败",
                f"发生未预期的错误：\n\n{exc}\n\n日志文件：\n{log_path()}",
                error=True,
            )
            return 1
        finally:
            log.info("KeyTone exited")


if __name__ == "__main__":
    raise SystemExit(main())
