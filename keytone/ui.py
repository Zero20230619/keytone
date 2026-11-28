"""Tkinter settings window."""

from __future__ import annotations

import logging
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import TYPE_CHECKING

from .keyboard_listener import HOTKEY_DISPLAY
from .paths import bundled_icon_path
from .sound_library import KEY_LABELS

if TYPE_CHECKING:
    from .app import KeyToneApp

log = logging.getLogger(__name__)

BG = "#F2F4F8"
CARD = "#FFFFFF"
TEXT = "#182230"
MUTED = "#667085"
BORDER = "#E4E7EC"
ACCENT = "#2563EB"
ACCENT_ACTIVE = "#1D4ED8"
DARK = "#111827"
GREEN = "#067647"
GREEN_BG = "#ECFDF3"
AMBER = "#B54708"
AMBER_BG = "#FFFAEB"
DANGER = "#B42318"
FONT = "Microsoft YaHei UI"


class ToggleSwitch(tk.Frame):
    """Small, unambiguous on/off switch that follows a BooleanVar."""

    def __init__(
        self,
        master: tk.Misc,
        *,
        text: str,
        variable: tk.BooleanVar,
        command=None,
        scale: float = 1.0,
    ) -> None:
        super().__init__(master, bg=CARD)
        self.variable = variable
        self._command = command
        self._scale = scale
        self._width = int(44 * scale)
        self._height = int(24 * scale)

        self.canvas = tk.Canvas(
            self,
            width=self._width,
            height=self._height,
            bg=CARD,
            highlightthickness=0,
            bd=0,
            takefocus=True,
            cursor="hand2",
        )
        self.canvas.pack(side="left")
        self.label = tk.Label(
            self,
            text=text,
            bg=CARD,
            fg=TEXT,
            font=(FONT, 10),
            cursor="hand2",
        )
        self.label.pack(side="left", padx=(int(10 * scale), 0))

        self.canvas.bind("<Button-1>", self._toggle)
        self.canvas.bind("<space>", self._toggle)
        self.canvas.bind("<Return>", self._toggle)
        self.canvas.bind("<FocusIn>", lambda _e: self._draw())
        self.canvas.bind("<FocusOut>", lambda _e: self._draw())
        self.label.bind("<Button-1>", self._toggle)
        self._trace = self.variable.trace_add("write", self._on_variable)
        self._draw()

    def _on_variable(self, *_args: object) -> None:
        self._draw()

    def _toggle(self, _event: object = None) -> str:
        self.variable.set(not bool(self.variable.get()))
        self.canvas.focus_set()
        if self._command is not None:
            self._command()
        return "break"

    def _draw(self) -> None:
        if not self.winfo_exists():
            return
        c = self.canvas
        c.delete("all")
        s = self._scale
        w, h = self._width, self._height
        pad = max(1, int(2 * s))
        radius = (h - pad * 2) / 2
        on = bool(self.variable.get())
        track = ACCENT if on else "#C7CEDB"
        focused = self.focus_get() == c

        c.create_oval(pad, pad, pad + radius * 2, h - pad, fill=track, outline="")
        c.create_oval(
            w - pad - radius * 2, pad, w - pad, h - pad, fill=track, outline=""
        )
        c.create_rectangle(
            pad + radius, pad, w - pad - radius, h - pad, fill=track, outline=""
        )
        knob_pad = max(1, int(4 * s))
        diameter = h - knob_pad * 2
        knob_x = (w - knob_pad - diameter) if on else knob_pad
        c.create_oval(
            knob_x,
            knob_pad,
            knob_x + diameter,
            h - knob_pad,
            fill="#FFFFFF",
            outline="#FFFFFF",
        )
        if focused:
            c.create_rectangle(
                0,
                0,
                w - 1,
                h - 1,
                outline=ACCENT if not on else "#93B4F8",
                width=max(1, int(1 * s)),
            )

    def destroy(self) -> None:
        try:
            self.variable.trace_remove("write", self._trace)
        except (tk.TclError, ValueError):
            pass
        super().destroy()


class SettingsWindow:
    """Builds and owns the only Tk toplevel."""

    def __init__(self, app: "KeyToneApp", root: tk.Tk) -> None:
        self.app = app
        self.root = root
        self._sound_ids: list[str] = []
        self._choice_names: list[str] = []
        self._notice_job: str | None = None
        self._syncing = False
        self.scale = max(1.0, self.root.winfo_fpixels("1i") / 96.0)

        self.enabled_var = tk.BooleanVar(value=app.enabled)
        self.sound_var = tk.StringVar()
        self.volume_var = tk.DoubleVar(value=app.volume)
        self.volume_text = tk.StringVar(value=f"{app.volume}%")
        self.autostart_var = tk.BooleanVar(value=app.autostart_enabled)
        self.key_vars = {
            key: tk.StringVar(value="跟随全局") for key in KEY_LABELS
        }
        self.key_combos: dict[str, ttk.Combobox] = {}
        self.status_var = tk.StringVar(value=app.audio.description)
        self.status_header_var = tk.StringVar(value="已启用")

        self._configure_root()
        self._configure_styles()
        self._build()
        self.root.report_callback_exception = self._report_callback_exception
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind("<Unmap>", self._on_unmap, add="+")
        self.sync_all()
        self._fit_and_center()

    # --------------------------------------------------------------- window
    def _configure_root(self) -> None:
        self.root.title("KeyTone · 机械键盘音效")
        self.root.configure(bg=BG)
        self.root.option_add("*Font", (FONT, 10))
        icon = bundled_icon_path()
        try:
            if icon.is_file():
                self.root.iconbitmap(default=str(icon))
        except tk.TclError:
            pass

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(".", font=(FONT, 10), background=BG, foreground=TEXT)
        style.configure("App.TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD)
        style.configure("Footer.TFrame", background=BG)
        style.configure(
            "Body.TLabel", background=CARD, foreground=TEXT, font=(FONT, 10)
        )
        style.configure(
            "Muted.TLabel", background=CARD, foreground=MUTED, font=(FONT, 9)
        )
        style.configure(
            "Hint.TLabel", background=CARD, foreground=MUTED, font=(FONT, 9)
        )
        style.configure(
            "Footer.TLabel", background=BG, foreground=MUTED, font=(FONT, 9)
        )
        style.configure(
            "Value.TLabel",
            background=CARD,
            foreground=TEXT,
            font=(FONT, 10, "bold"),
        )
        style.configure(
            "Card.TLabelframe",
            background=CARD,
            bordercolor=BORDER,
            borderwidth=1,
            relief="solid",
            padding=(
                int(12 * self.scale),
                int(7 * self.scale),
                int(12 * self.scale),
                int(9 * self.scale),
            ),
        )
        style.configure(
            "Card.TLabelframe.Label",
            background=CARD,
            foreground=TEXT,
            font=(FONT, 10, "bold"),
        )
        style.configure(
            "Card.TCheckbutton",
            background=CARD,
            foreground=TEXT,
            font=(FONT, 10),
        )
        style.map(
            "Card.TCheckbutton",
            background=[("active", CARD)],
            foreground=[("disabled", MUTED)],
        )
        style.configure(
            "TCombobox",
            fieldbackground=CARD,
            background=CARD,
            foreground=TEXT,
            padding=int(4 * self.scale),
        )
        style.map(
            "TCombobox",
            fieldbackground=[("readonly", CARD), ("disabled", BG)],
            foreground=[("readonly", TEXT), ("disabled", MUTED)],
        )
        style.configure(
            "Accent.TButton",
            background=ACCENT,
            foreground="#FFFFFF",
            bordercolor=ACCENT,
            focusthickness=0,
            padding=(int(12 * self.scale), int(6 * self.scale)),
            font=(FONT, 9, "bold"),
        )
        style.map(
            "Accent.TButton",
            background=[("active", ACCENT_ACTIVE), ("pressed", ACCENT_ACTIVE)],
            foreground=[("disabled", "#D0D5DD")],
        )
        style.configure(
            "Secondary.TButton",
            background=CARD,
            foreground=TEXT,
            bordercolor=BORDER,
            padding=(int(12 * self.scale), int(6 * self.scale)),
            font=(FONT, 9),
        )
        style.map(
            "Secondary.TButton",
            background=[("active", "#F9FAFB"), ("pressed", "#F2F4F7")],
            bordercolor=[("active", "#D0D5DD")],
        )
        style.configure(
            "Danger.TButton",
            background="#FEF3F2",
            foreground=DANGER,
            bordercolor="#FECDCA",
            padding=(int(12 * self.scale), int(6 * self.scale)),
            font=(FONT, 9),
        )
        style.map(
            "Danger.TButton",
            background=[("active", "#FEE4E2"), ("pressed", "#FEE4E2")],
        )
        style.configure(
            "Link.TButton",
            background=CARD,
            foreground=ACCENT,
            bordercolor=CARD,
            padding=(int(2 * self.scale), int(2 * self.scale)),
            font=(FONT, 9, "underline"),
        )
        style.map(
            "Link.TButton",
            background=[("active", CARD), ("pressed", CARD)],
            foreground=[("active", ACCENT_ACTIVE)],
        )
        style.configure(
            "Accent.Horizontal.TScale",
            background=CARD,
            troughcolor="#E9EDF5",
        )

    def _fit_and_center(self) -> None:
        """Size the client area from DPI-scaled content, then centre it."""
        self.root.update_idletasks()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        req_w = self.root.winfo_reqwidth()
        req_h = self.root.winfo_reqheight()
        width = max(590, req_w + int(24 * self.scale))
        height = max(620, req_h + int(12 * self.scale))
        # Do not let the window exceed the usable desktop on small displays.
        width = min(width, screen_w - 20)
        height = min(height, max(520, screen_h - 80))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2 - int(20 * self.scale))
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(
            min(width, int(560 * self.scale)),
            min(height, int(650 * self.scale)),
        )

    # ------------------------------------------------------------------ ui
    def _build(self) -> None:
        header = tk.Frame(self.root, bg=DARK, height=int(92 * self.scale))
        header.pack(fill="x", side="top")
        header.pack_propagate(False)

        tk.Label(
            header,
            text="KeyTone",
            bg=DARK,
            fg="#FFFFFF",
            font=(FONT, 20, "bold"),
        ).place(x=int(24 * self.scale), y=int(11 * self.scale))
        tk.Label(
            header,
            text="机械键盘音效反馈 · 全局低延迟",
            bg=DARK,
            fg="#98A2B3",
            font=(FONT, 9),
        ).place(x=int(26 * self.scale), y=int(56 * self.scale))

        self.status_pill = tk.Label(
            header,
            textvariable=self.status_header_var,
            bg=GREEN_BG,
            fg=GREEN,
            font=(FONT, 9, "bold"),
            padx=12,
            pady=4,
        )
        self.status_pill.place(
            relx=1.0, x=-int(24 * self.scale), y=int(26 * self.scale), anchor="ne"
        )

        accent_line = tk.Frame(self.root, bg=ACCENT, height=3)
        accent_line.pack(fill="x", side="top")

        content = ttk.Frame(
            self.root,
            style="App.TFrame",
            padding=(
                int(20 * self.scale),
                int(10 * self.scale),
                int(20 * self.scale),
                int(4 * self.scale),
            ),
        )
        content.pack(fill="both", expand=True)
        content.columnconfigure(0, weight=1)
        content.rowconfigure(3, weight=1)

        self._build_sound_card(content)
        self._build_key_card(content)
        self._build_startup_card(content)
        self._build_footer(content)

    def _build_sound_card(self, parent: ttk.Frame) -> None:
        card = ttk.LabelFrame(
            parent, text="音效反馈", style="Card.TLabelframe"
        )
        card.grid(row=0, column=0, sticky="ew")
        card.columnconfigure(1, weight=1)

        self.enable_check = ToggleSwitch(
            card,
            text="启用按键音效",
            variable=self.enabled_var,
            command=self._on_enabled_changed,
            scale=self.scale,
        )
        self.enable_check.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))

        ttk.Label(card, text="当前音效", style="Body.TLabel").grid(
            row=1, column=0, sticky="w", padx=(0, 10)
        )

        selector = ttk.Frame(card, style="Card.TFrame")
        selector.grid(row=1, column=1, columnspan=2, sticky="ew")
        selector.columnconfigure(0, weight=1)

        self.sound_combo = ttk.Combobox(
            selector,
            textvariable=self.sound_var,
            state="readonly",
            width=24,
        )
        self.sound_combo.grid(row=0, column=0, sticky="ew")
        self.sound_combo.bind("<<ComboboxSelected>>", self._on_sound_selected)

        self.preview_button = ttk.Button(
            selector,
            text="试听",
            style="Secondary.TButton",
            command=self._on_preview,
            width=6,
        )
        self.preview_button.grid(row=0, column=1, padx=(8, 0))
        self.import_button = ttk.Button(
            selector,
            text="导入音频…",
            style="Accent.TButton",
            command=self._on_import,
        )
        self.import_button.grid(row=0, column=2, padx=(8, 0))

        ttk.Label(card, text="音量", style="Body.TLabel").grid(
            row=2, column=0, sticky="w", padx=(0, 10), pady=(8, 0)
        )
        volume_row = ttk.Frame(card, style="Card.TFrame")
        volume_row.grid(row=2, column=1, columnspan=2, sticky="ew", pady=(8, 0))
        volume_row.columnconfigure(0, weight=1)
        self.volume_scale = ttk.Scale(
            volume_row,
            from_=0,
            to=100,
            variable=self.volume_var,
            command=self._on_volume_changed,
            style="Accent.Horizontal.TScale",
        )
        self.volume_scale.grid(row=0, column=0, sticky="ew")
        ttk.Label(
            volume_row,
            textvariable=self.volume_text,
            style="Value.TLabel",
            width=5,
            anchor="e",
        ).grid(row=0, column=1, padx=(10, 0))

        links = ttk.Frame(card, style="Card.TFrame")
        links.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(6, 0))
        ttk.Button(
            links,
            text="打开音效文件夹",
            style="Link.TButton",
            command=self._on_open_folder,
        ).pack(side="left")
        ttk.Button(
            links,
            text="刷新列表",
            style="Link.TButton",
            command=self._on_refresh_library,
        ).pack(side="left", padx=(12, 0))

    def _build_key_card(self, parent: ttk.Frame) -> None:
        card = ttk.LabelFrame(
            parent, text="按键独立音效（可选）", style="Card.TLabelframe"
        )
        card.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        card.columnconfigure(1, weight=1)

        for index, (key, label) in enumerate(KEY_LABELS.items()):
            ttk.Label(card, text=label, style="Body.TLabel").grid(
                row=index, column=0, sticky="w", padx=(0, 12), pady=2
            )
            combo = ttk.Combobox(
                card,
                textvariable=self.key_vars[key],
                state="readonly",
                width=28,
            )
            combo.grid(row=index, column=1, sticky="ew", pady=2)
            self.key_combos[key] = combo
            combo.bind(
                "<<ComboboxSelected>>",
                lambda _event, name=key: self._on_key_sound_selected(name),
            )

        ttk.Label(
            card,
            text="留空（跟随全局）即可让此按键与当前音效保持一致。",
            style="Hint.TLabel",
        ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))

    def _build_startup_card(self, parent: ttk.Frame) -> None:
        card = ttk.LabelFrame(
            parent, text="启动与托盘", style="Card.TLabelframe"
        )
        card.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        card.columnconfigure(1, weight=1)

        self.autostart_check = ToggleSwitch(
            card,
            text="开机时自动启动（登录后静默进入托盘）",
            variable=self.autostart_var,
            command=self._on_autostart_changed,
            scale=self.scale,
        )
        self.autostart_check.grid(row=0, column=0, sticky="w", columnspan=2)
        ttk.Label(
            card,
            text=(
                f"关闭或最小化窗口后继续在后台运行；{HOTKEY_DISPLAY} 可随时静音/恢复。"
            ),
            style="Hint.TLabel",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 0))

    def _build_footer(self, parent: ttk.Frame) -> None:
        footer = ttk.Frame(parent, style="Footer.TFrame")
        footer.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        footer.columnconfigure(0, weight=1)

        ttk.Label(
            footer,
            textvariable=self.status_var,
            style="Footer.TLabel",
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(
            footer,
            text=f"{HOTKEY_DISPLAY} 静音",
            style="Footer.TLabel",
            anchor="e",
        ).grid(row=0, column=1, sticky="e", padx=(12, 0))

        buttons = ttk.Frame(parent, style="App.TFrame")
        buttons.grid(row=5, column=0, sticky="ew", pady=(6, 0))
        ttk.Button(
            buttons,
            text="隐藏到托盘",
            style="Secondary.TButton",
            command=self.app.hide_window,
        ).pack(side="right")
        ttk.Button(
            buttons,
            text="退出",
            style="Danger.TButton",
            command=self.app.quit,
        ).pack(side="right", padx=(0, 8))

    # --------------------------------------------------------------- events
    def _on_enabled_changed(self) -> None:
        if self._syncing:
            return
        self.app.set_enabled(bool(self.enabled_var.get()))

    def _on_sound_selected(self, _event: tk.Event) -> None:
        if self._syncing:
            return
        index = self.sound_combo.current()
        if 0 <= index < len(self._sound_ids):
            self.app.select_sound(self._sound_ids[index])

    def _on_preview(self) -> None:
        self.app.preview_sound()

    def _on_import(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="选择按键音效",
            filetypes=[
                ("音频文件（WAV / MP3）", "*.wav *.mp3"),
                ("WAV 音频", "*.wav"),
                ("MP3 音频", "*.mp3"),
            ],
        )
        if not path:
            return
        try:
            sound = self.app.import_sound(Path(path))
        except Exception as exc:
            log.exception("Sound import failed")
            messagebox.showerror(
                "导入失败",
                f"无法导入这个音频文件：\n\n{exc}",
                parent=self.root,
            )
            return
        self.app.set_notice(f"已导入并应用：{sound.name}")

    def _on_key_sound_selected(self, key: str) -> None:
        if self._syncing:
            return
        index = self.key_combos[key].current()
        sound_id = None if index <= 0 else self._sound_ids[index - 1]
        self.app.set_key_sound(key, sound_id)

    def _on_volume_changed(self, value: str) -> None:
        try:
            volume = max(0, min(100, int(round(float(value)))))
        except (TypeError, ValueError):
            return
        self.volume_text.set(f"{volume}%")
        if not self._syncing:
            self.app.set_volume(volume)

    def _on_autostart_changed(self) -> None:
        if self._syncing:
            return
        if not self.app.set_autostart(bool(self.autostart_var.get())):
            self._syncing = True
            self.autostart_var.set(not self.autostart_var.get())
            self._syncing = False

    def _on_open_folder(self) -> None:
        try:
            self.app.open_sound_folder()
        except Exception as exc:
            messagebox.showerror("无法打开文件夹", str(exc), parent=self.root)

    def _on_refresh_library(self) -> None:
        try:
            self.app.refresh_library()
        except Exception as exc:
            messagebox.showerror("刷新失败", str(exc), parent=self.root)

    def _on_close(self) -> None:
        if self.app.tray_available:
            self.app.hide_window()
        else:
            self.app.quit()

    def _on_unmap(self, event: tk.Event) -> None:
        if event.widget is not self.root:
            return
        if self.app.tray_available:
            self.root.after(80, self._hide_if_minimised)

    def _hide_if_minimised(self) -> None:
        try:
            if self.root.state() == "iconic":
                self.app.hide_window()
        except tk.TclError:
            pass

    def _report_callback_exception(self, exc_type, exc_value, exc_traceback) -> None:
        log.error(
            "Unhandled Tk callback exception",
            exc_info=(exc_type, exc_value, exc_traceback),
        )
        try:
            messagebox.showerror(
                "KeyTone 出错",
                f"操作失败：{exc_value}\n\n详情见日志文件。",
                parent=self.root,
            )
        except tk.TclError:
            pass

    # ---------------------------------------------------------------- state
    def _make_choice_names(self) -> None:
        sounds = list(self.app.sounds)
        used: set[str] = set()
        names: list[str] = []
        for sound in sounds:
            base = sound.name
            label = base
            suffix = 2
            while label in used:
                label = f"{base} ({suffix})"
                suffix += 1
            used.add(label)
            names.append(label)
        self._choice_names = names
        self._sound_ids = [sound.id for sound in sounds]
        self.sound_combo["values"] = names
        for combo in self.key_combos.values():
            combo["values"] = ["跟随全局"] + names

    def sync_sound_choices(self) -> None:
        self._syncing = True
        try:
            self._make_choice_names()
            current = self.app.current_sound
            if current in self._sound_ids:
                self.sound_var.set(
                    self._choice_names[self._sound_ids.index(current)]
                )
            elif self._choice_names:
                self.sound_var.set(self._choice_names[0])
            else:
                self.sound_var.set("")

            key_sounds = self.app.key_sounds
            for key, var in self.key_vars.items():
                sound_id = key_sounds.get(key)
                if sound_id and sound_id in self._sound_ids:
                    var.set(self._choice_names[self._sound_ids.index(sound_id)])
                else:
                    var.set("跟随全局")
        finally:
            self._syncing = False

    def sync_enabled(self) -> None:
        self._syncing = True
        try:
            self.enabled_var.set(bool(self.app.enabled))
            if self.app.enabled:
                self.status_header_var.set("●  已启用")
                self.status_pill.configure(bg=GREEN_BG, fg=GREEN)
            else:
                self.status_header_var.set("●  已静音")
                self.status_pill.configure(bg=AMBER_BG, fg=AMBER)
        finally:
            self._syncing = False

    def sync_volume(self) -> None:
        self._syncing = True
        try:
            self.volume_var.set(float(self.app.volume))
            self.volume_text.set(f"{self.app.volume}%")
        finally:
            self._syncing = False

    def sync_autostart(self) -> None:
        self._syncing = True
        try:
            self.autostart_var.set(bool(self.app.autostart_enabled))
        finally:
            self._syncing = False

    def sync_all(self) -> None:
        self.sync_sound_choices()
        self.sync_enabled()
        self.sync_volume()
        self.sync_autostart()
        self.status_var.set(self.app.audio.description)

    def set_notice(self, text: str, *, error: bool = False) -> None:
        self.status_var.set(text)
        if self._notice_job is not None:
            try:
                self.root.after_cancel(self._notice_job)
            except tk.TclError:
                pass
        self._notice_job = self.root.after(5000, self._clear_notice)

    def _clear_notice(self) -> None:
        self._notice_job = None
        self.status_var.set(self.app.audio.description)

    # ---------------------------------------------------------------- window
    def show(self) -> None:
        self.root.deiconify()
        try:
            self.root.state("normal")
        except tk.TclError:
            pass
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(120, lambda: self.root.attributes("-topmost", False))
        self.root.after(150, self.root.focus_force)

    def hide(self) -> None:
        self.root.withdraw()

    @property
    def visible(self) -> bool:
        try:
            return self.root.state() != "withdrawn"
        except tk.TclError:
            return False
