"""라스트 오리진 PC 헬퍼 화면 (tkinter).

정보 조회만 돕는다. 게임 조작·자동 입력 기능은 없다.
캡처는 PC 게임 창(Last Origin) / 휴대폰과 연결 창(Phone Link) /
scrcpy 미러링 창(읽기 전용 --no-control) / 전체 화면 /
ADB 화면 읽기(exec-out screencap -p)만 쓴다.
"""

import datetime
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

from . import (__version__, advisor, capture, data, imaging, ocr,
               search, storage, updater, viewmodel)

# ---------- 글꼴 (맑은 고딕 통일) ----------
FONT_FAMILY = "맑은 고딕"
FONT = (FONT_FAMILY, 10)
FONT_BOLD = (FONT_FAMILY, 10, "bold")
FONT_HEAD = (FONT_FAMILY, 11, "bold")
FONT_MED = (FONT_FAMILY, 12, "bold")
FONT_BIG = (FONT_FAMILY, 15, "bold")
FONT_SMALL = (FONT_FAMILY, 9)
FONT_BTN = (FONT_FAMILY, 10, "bold")
FONT_MAIN_BTN = (FONT_FAMILY, 13, "bold")
FONT_ENTRY = (FONT_FAMILY, 11)

# ---------- 색 ----------
BG = "#EEF2F7"
CARD = "#FFFFFF"
BORDER = "#D6DEE8"
TEXT = "#1B2733"
MUTED = "#5B6B7C"
ACCENT = "#1F5F8B"
ACCENT_DARK = "#16486B"
ACCENT_SOFT = "#E4EEF7"
TEAL = "#0E7C86"
STRIPE = "#F4F7FB"
TOP_EVEN = "#E1F2E8"
TOP_ODD = "#D5ECDD"
TOP_FG = "#0F5132"
BASE_EVEN = "#EAF3FC"
BASE_ODD = "#DEEBF8"
BASE_FG = "#16486B"
WARN_BG = "#FFF4E0"
WARN = "#A4550A"
OK = "#1A7F37"
DANGER = "#C0392B"

TARGET_ORDER = [capture.TARGET_AUTO, capture.TARGET_PHONE_LINK, capture.TARGET_WINDOW,
                capture.TARGET_GAME, capture.TARGET_SCRCPY, capture.TARGET_FULL]
TARGET_LABEL_TO_CODE = {capture.TARGET_LABELS[t]: t for t in TARGET_ORDER}
TARGET_LABEL_LIST = [capture.TARGET_LABELS[t] for t in TARGET_ORDER]

RARITY_FILTERS = list(data.RARITY_FILTERS)
UNIT_TYPE_FILTERS = ["전체"] + data.UNIT_TYPES
ROLE_FILTERS = ["전체"] + data.UNIT_ROLES

AUTO_MATERIAL_CHOICES = ["전체"] + [data.AUTO_MATERIAL_LABELS[k]
                                    for k in data.AUTO_MATERIAL_KEYS[1:]]
AUTO_MATERIAL_LABEL_TO_KEY = {data.AUTO_MATERIAL_LABELS[k]: k
                              for k in data.AUTO_MATERIAL_KEYS[1:]}
AUTO_MATERIAL_LABEL_TO_KEY["전체"] = ""

MANUAL_PLACEHOLDER = "화면 문구를 그대로 입력 — 예: 04:30 또는 콘스탄챠  (Enter로 바로 찾기)"
SEARCH_PLACEHOLDER = viewmodel.SEARCH_PLACEHOLDER

AUTO_HAVE_UPDATE = "update"


def settings_path():
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
        if not os.access(base, os.W_OK):
            appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
            base = os.path.join(appdata, "LastOriginHelper")
            try:
                os.makedirs(base, exist_ok=True)
            except OSError:
                pass
    else:
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "lastorigin-helper-settings.json")


class LastOriginHelper(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"라스트 오리진 PC 헬퍼 v{__version__}")
        self.settings_file = settings_path()
        self.guide_file = os.path.join(os.path.dirname(os.path.abspath(self.settings_file)),
                                       storage.GUIDE_STATE_FILENAME)
        raw = storage.load_json(self.settings_file, {})
        self.settings = storage.normalize_settings(raw)
        self.mini_mode = False
        self._last_result = None
        self._normal_geometry = None
        self._advanced_visible = False
        self._pending_release = None
        self._update_checking = False
        self._usage_win = None
        self._guide_after = None
        self._guide_date = viewmodel.guide_reset_date()
        self.guide_checked = set()
        self.guide_vars = {}

        self.target_var = tk.StringVar(
            value=capture.TARGET_LABELS[self.settings["target"]])
        self.adb_capture_var = tk.BooleanVar(value=self.settings["adb_capture"])
        self.topmost_var = tk.BooleanVar(value=self.settings["topmost"])
        self.scrcpy_var = tk.StringVar(value=self.settings.get("scrcpy_path", ""))
        self._selected_window_hwnd = int(self.settings.get("window_hwnd") or 0)
        self._selected_window_title = self.settings.get("window_title", "")
        self.window_choice_var = tk.StringVar()
        self.window_choices = {}
        self.auto_speed_var = tk.StringVar(value=self.settings.get("auto_speed", "x3"))
        self.auto_material_var = tk.StringVar(
            value="전체" if not self.settings.get("auto_material") else
            data.AUTO_MATERIAL_LABELS.get(self.settings["auto_material"], "전체"))

        saved_material = self.settings.get("auto_material") or ""
        self._auto_sort_col = (saved_material
                               if saved_material in viewmodel.AUTO_METRIC_KEYS else None)
        self._auto_sort_desc = True
        self._auto_rows = []
        self._auto_display_rows = []
        self._auto_sash_done = False

        self._mfg_rows_data = []
        self._mfg_sort_col = None
        self._mfg_sort_desc = False
        self._mfg_selected = None

        try:
            self.geometry(self.settings.get("geometry") or storage.DEFAULT_GEOMETRY)
        except tk.TclError:
            self.geometry(storage.DEFAULT_GEOMETRY)
        self.minsize(storage.MIN_WINDOW_WIDTH, storage.MIN_WINDOW_HEIGHT)
        self.attributes("-topmost", self.topmost_var.get())

        self._apply_style()
        self.main_frame = ttk.Frame(self)
        self.main_frame.pack(fill="both", expand=True)
        self._build_top_bar()
        self._build_update_banner()
        notebook = ttk.Notebook(self.main_frame)
        notebook.pack(fill="both", expand=True, padx=8, pady=(6, 8))
        self.notebook = notebook
        self._build_capture_tab(notebook)
        self._build_search_tab(notebook)
        self._build_manufacturing_tab(notebook)
        self._build_auto_tab(notebook)
        self._build_guide_tab(notebook)
        self._build_mini_bar()
        try:
            notebook.select(int(self.settings.get("tab", 0)))
        except (tk.TclError, ValueError, TypeError):
            pass
        notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.run_search()
        self.show_manufacturing()
        self.refresh_auto()
        self.refresh_guide()
        self.load_guide_state()
        self._update_window_picker_visibility()
        self._guide_after = self.after(30000, self._guide_tick)
        self._auto_update_after = self.after(1200, self._auto_check_update)

    # ---------- 공통 스타일 ----------
    def _apply_style(self):
        style = ttk.Style(self)
        try:
            if "clam" in style.theme_names():
                style.theme_use("clam")
        except tk.TclError:
            pass
        self.configure(bg=BG)
        style.configure(".", background=BG, foreground=TEXT, font=FONT)
        style.configure("TFrame", background=BG)
        style.configure("Card.TFrame", background=CARD, relief="solid", borderwidth=1)
        style.configure("CardInner.TFrame", background=CARD)
        style.configure("Banner.TFrame", background=WARN_BG, relief="solid", borderwidth=1)
        style.configure("TLabel", background=BG, foreground=TEXT, font=FONT)
        style.configure("Muted.TLabel", background=BG, foreground=MUTED, font=FONT_SMALL)
        style.configure("Head.TLabel", background=BG, foreground=ACCENT_DARK, font=FONT_HEAD)
        style.configure("Card.TLabel", background=CARD, foreground=TEXT, font=FONT)
        style.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=FONT_SMALL)
        style.configure("CardTitle.TLabel", background=CARD, foreground=ACCENT_DARK, font=FONT_MED)
        style.configure("CardHint.TLabel", background=CARD, foreground=TEXT, font=FONT)
        style.configure("Banner.TLabel", background=WARN_BG, foreground=WARN, font=FONT_BOLD)
        style.configure("TLabelframe", background=BG, bordercolor=BORDER)
        style.configure("TLabelframe.Label", background=BG, foreground=ACCENT_DARK, font=FONT_BOLD)
        style.configure("TButton", font=FONT, padding=(10, 5))
        style.configure("Small.TButton", font=FONT_SMALL, padding=(8, 3))
        style.configure("Chip.TButton", font=FONT, padding=(10, 4),
                        background="#FFFFFF", foreground=TEXT, bordercolor=BORDER)
        style.map("Chip.TButton", background=[("active", ACCENT_SOFT)],
                  foreground=[("active", ACCENT_DARK)])
        style.configure("ChipOn.TButton", font=FONT_BOLD, padding=(10, 4),
                        background=ACCENT, foreground="#FFFFFF", bordercolor=ACCENT)
        style.map("ChipOn.TButton", background=[("active", ACCENT_DARK)],
                  foreground=[("active", "#FFFFFF")])
        style.configure("Accent.TButton", font=FONT_BTN, padding=(12, 6),
                        background=ACCENT, foreground="#FFFFFF", bordercolor=ACCENT)
        style.map("Accent.TButton",
                  background=[("active", ACCENT_DARK), ("pressed", ACCENT_DARK),
                              ("disabled", "#9BB0C4")],
                  foreground=[("disabled", "#EFF4F9")])
        style.configure("Main.TButton", font=FONT_MAIN_BTN, padding=(20, 12),
                        background=ACCENT, foreground="#FFFFFF", bordercolor=ACCENT)
        style.map("Main.TButton", background=[("active", ACCENT_DARK),
                                              ("pressed", ACCENT_DARK)])
        style.configure("TCombobox", padding=4, fieldbackground="#FFFFFF")
        style.configure("TEntry", padding=4, fieldbackground="#FFFFFF")
        style.configure("TCheckbutton", background=BG, foreground=TEXT, font=FONT)
        style.map("TCheckbutton", background=[("active", BG)])
        style.configure("Card.TCheckbutton", background=CARD, foreground=TEXT, font=FONT)
        style.map("Card.TCheckbutton", background=[("active", CARD)])
        style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(2, 4, 2, 0))
        style.configure("TNotebook.Tab", font=FONT_BOLD, padding=(14, 7),
                        background="#DCE5EE", foreground=MUTED)
        style.map("TNotebook.Tab", background=[("selected", CARD)],
                  foreground=[("selected", ACCENT_DARK)])
        style.configure("Treeview", font=FONT, rowheight=28, background=CARD,
                        fieldbackground=CARD, foreground=TEXT, borderwidth=0)
        style.configure("Treeview.Heading", font=FONT_BOLD, background="#DCE7F3",
                        foreground=ACCENT_DARK, padding=(6, 7), relief="flat")
        style.map("Treeview.Heading", background=[("active", "#C9DBEC")])
        style.map("Treeview", background=[("selected", "#C8DDF0")],
                  foreground=[("selected", TEXT)])
        style.configure("Vertical.TScrollbar", background="#C6D2DE", troughcolor=BG,
                        bordercolor=BG, arrowcolor=MUTED)
        style.configure("Horizontal.TScrollbar", background="#C6D2DE", troughcolor=BG,
                        bordercolor=BG, arrowcolor=MUTED)
        self.option_add("*TCombobox*Listbox.font", FONT)
        self.option_add("*Menu.font", FONT)

    def _make_tree(self, parent, columns, height=8, hscroll=False):
        holder = ttk.Frame(parent, style="Card.TFrame")
        keys = [c[0] for c in columns]
        tree = ttk.Treeview(holder, columns=keys, show="headings", height=height,
                            selectmode="browse")
        for key, title, width, anchor, stretch in columns:
            tree.heading(key, text=title)
            tree.column(key, width=width, minwidth=40, anchor=anchor,
                        stretch=bool(stretch))
        vsb = ttk.Scrollbar(holder, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        if hscroll:
            hsb = ttk.Scrollbar(holder, orient="horizontal", command=tree.xview)
            tree.configure(xscrollcommand=hsb.set)
            hsb.grid(row=1, column=0, sticky="ew")
        holder.rowconfigure(0, weight=1)
        holder.columnconfigure(0, weight=1)
        self._configure_tree_tags(tree)
        return holder, tree

    def _configure_tree_tags(self, tree):
        tree.tag_configure("even", background=CARD, foreground=TEXT)
        tree.tag_configure("odd", background=STRIPE, foreground=TEXT)
        tree.tag_configure("top_even", background=TOP_EVEN, foreground=TOP_FG, font=FONT_BOLD)
        tree.tag_configure("top_odd", background=TOP_ODD, foreground=TOP_FG, font=FONT_BOLD)
        tree.tag_configure("base_even", background=BASE_EVEN, foreground=BASE_FG)
        tree.tag_configure("base_odd", background=BASE_ODD, foreground=BASE_FG)
        tree.tag_configure("group", background=ACCENT_SOFT, foreground=ACCENT_DARK,
                           font=FONT_BOLD)

    @staticmethod
    def _row_tag(index, kind=""):
        even = index % 2 == 0
        if kind == "top":
            return "top_even" if even else "top_odd"
        if kind == "base":
            return "base_even" if even else "base_odd"
        if kind == "group":
            return "group"
        return "even" if even else "odd"

    def _config_text_tags(self, widget):
        widget.tag_configure("h2", font=FONT_HEAD, foreground=ACCENT_DARK,
                             spacing1=8, spacing3=2)
        widget.tag_configure("body", font=FONT, foreground=TEXT, spacing1=1, spacing3=1)
        widget.tag_configure("key", font=FONT_BOLD, foreground=ACCENT)
        widget.tag_configure("bullet", font=FONT, foreground=TEXT,
                             lmargin1=12, lmargin2=24, spacing1=1, spacing3=1)
        widget.tag_configure("dim", font=FONT_SMALL, foreground=MUTED)
        widget.tag_configure("warn", font=FONT_BOLD, foreground=WARN, spacing1=2)
        widget.tag_configure("sep", font=FONT_SMALL, foreground="#B8C4D0",
                             spacing1=4, spacing3=4)

    def _make_text(self, parent, height=8):
        widget = tk.Text(parent, font=FONT, wrap="word", height=height, relief="flat",
                         bg=CARD, fg=TEXT, padx=8, pady=6, highlightthickness=0,
                         insertbackground=TEXT)
        self._config_text_tags(widget)
        widget.configure(state="disabled")
        return widget

    def _fill_styled(self, widget, paragraphs):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        for para in paragraphs or []:
            if not para or (len(para) == 1 and not para[0][0]):
                widget.insert("end", "\n", ("body",))
                continue
            for text, tag in para:
                widget.insert("end", text, (tag,))
            widget.insert("end", "\n", ("body",))
        widget.configure(state="disabled")

    def _wrap_label(self, label, pad=14):
        def on_configure(event):
            width = max(120, event.width - pad)
            current = label.cget("wraplength")
            try:
                current = int(current)
            except (TypeError, ValueError, tk.TclError):
                current = 0
            if abs(current - width) > 4:
                label.configure(wraplength=width)

        label.bind("<Configure>", on_configure)

    def _install_placeholder(self, entry, var, text, normal_color=TEXT, placeholder_color=MUTED):
        var.set(text)
        try:
            entry.configure(foreground=placeholder_color)
        except tk.TclError:
            pass

        def on_focus_in(_event):
            if var.get() == text:
                var.set("")
                entry.configure(foreground=normal_color)

        def on_focus_out(_event):
            if not var.get().strip():
                var.set(text)
                entry.configure(foreground=placeholder_color)

        entry.bind("<FocusIn>", on_focus_in, add="+")
        entry.bind("<FocusOut>", on_focus_out, add="+")

    def _set_chip_state(self, buttons, active):
        for key, btn in buttons.items():
            btn.configure(style="ChipOn.TButton" if key == active else "Chip.TButton")

    # ---------- 상단 바 ----------
    def _build_top_bar(self):
        bar = ttk.Frame(self.main_frame)
        bar.pack(fill="x", padx=10, pady=(8, 0))
        ttk.Label(bar, text=f"라스트 오리진 PC 헬퍼 v{__version__}",
                  style="Head.TLabel").pack(side="left")
        ttk.Label(
            bar,
            text=f"{data.DATA_DATE_LABEL} · 읽기 전용(조작 없음)",
            style="Muted.TLabel",
        ).pack(side="left", padx=10)
        ttk.Checkbutton(
            bar, text="항상 위", variable=self.topmost_var,
            command=self._apply_topmost,
        ).pack(side="right")
        self.update_button = ttk.Button(
            bar, text="업데이트 확인", style="Small.TButton",
            command=self._manual_check_update)
        self.update_button.pack(side="right", padx=6)
        self.usage_button = ttk.Button(
            bar, text="? 사용법", style="Small.TButton",
            command=self.show_usage)
        self.usage_button.pack(side="right")

    def _build_update_banner(self):
        self.update_banner = ttk.Frame(self.main_frame, style="Banner.TFrame",
                                       padding=(12, 7))
        self.update_banner_label = ttk.Label(
            self.update_banner, text="", style="Banner.TLabel")
        self.update_banner_label.pack(side="left")
        ttk.Button(self.update_banner, text="나중에", style="Small.TButton",
                   command=self._hide_update_banner).pack(side="right")
        self.update_banner_button = ttk.Button(
            self.update_banner, text="지금 업데이트", style="Accent.TButton",
            command=self._update_from_banner)
        self.update_banner_button.pack(side="right", padx=6)

    def _show_update_banner(self, check):
        self.update_banner_label.configure(
            text=f"🎉 {check.message}  —  지금 받아서 바꿀 수 있어.")
        self.update_banner.pack(fill="x", padx=8, pady=(6, 0), before=self.notebook)

    def _hide_update_banner(self):
        self.update_banner.pack_forget()

    def _apply_topmost(self):
        if not self.mini_mode:
            self.attributes("-topmost", self.topmost_var.get())
        self.save_settings()

    def save_settings(self):
        try:
            tab_index = (int(self.notebook.index(self.notebook.select()))
                         if hasattr(self, "notebook") and self.notebook.select() else 0)
        except (tk.TclError, ValueError):
            tab_index = 0
        geometry = storage.geometry_for_save(
            self.geometry(), mini_mode=self.mini_mode,
            normal_geometry=self._normal_geometry,
            previous=self.settings.get("geometry"))
        self.settings = {
            "target": self._current_target(),
            "adb_capture": bool(self.adb_capture_var.get()),
            "topmost": bool(self.topmost_var.get()),
            "scrcpy_path": self.scrcpy_var.get().strip(),
            "geometry": geometry,
            "tab": tab_index,
            "auto_speed": self.auto_speed_var.get() if self.auto_speed_var.get() in ("x3", "x5") else "x3",
            "auto_material": AUTO_MATERIAL_LABEL_TO_KEY.get(self.auto_material_var.get(), ""),
            "window_hwnd": self._current_window_hwnd(),
            "window_title": (self._selected_window_title
                             if isinstance(self._selected_window_title, str) else ""),
            "settings_version": storage.SETTINGS_VERSION,
        }
        try:
            storage.save_json(self.settings_file, self.settings)
        except OSError:
            pass

    def _on_tab_changed(self, _event=None):
        self.save_settings()

    def _on_close(self):
        self.save_settings()
        self.destroy()

    def _current_target(self):
        return TARGET_LABEL_TO_CODE.get(self.target_var.get(), capture.TARGET_AUTO)

    def _current_window_hwnd(self):
        try:
            return max(0, int(self._selected_window_hwnd or 0))
        except (TypeError, ValueError):
            return 0

    # ---------- 캡처 대상 / 창 직접 고르기 ----------
    def _on_target_changed(self, _event=None):
        self.save_settings()
        self._update_window_picker_visibility()

    def _update_window_picker_visibility(self, refresh=True):
        if self._current_target() == capture.TARGET_WINDOW:
            if not self.window_pick_row.winfo_manager():
                self.window_pick_row.pack(fill="x", pady=(2, 0),
                                          after=self.capture_action_row)
            if refresh:
                self.refresh_window_choices()
        elif self.window_pick_row.winfo_manager():
            self.window_pick_row.pack_forget()

    def refresh_window_choices(self):
        try:
            windows = capture.list_windows()
        except (capture.CaptureError, OSError, ValueError) as exc:
            self.window_choices = {}
            self.window_pick_box.configure(values=[])
            self.window_choice_var.set("")
            self.capture_status.configure(text=f"창 목록을 읽지 못했어: {exc}")
            return
        entries = capture.window_picker_entries(windows)
        self.window_choices = {entry["label"]: entry for entry in entries}
        labels = list(self.window_choices)
        self.window_pick_box.configure(values=labels)
        for label, entry in self.window_choices.items():
            if entry["hwnd"] == self._current_window_hwnd():
                self.window_choice_var.set(label)
                return
        self.window_choice_var.set("")
        if labels:
            self.capture_status.configure(
                text="열린 창 목록에서 캡처할 창을 골라줘. 고른 뒤 [📷 인식하기]를 누르면 돼.")
        else:
            self.capture_status.configure(text="지금은 고를 수 있는 열린 창이 없어.")

    def _on_window_chosen(self, _event=None):
        entry = self.window_choices.get(self.window_choice_var.get())
        if not entry:
            return
        self._selected_window_hwnd = int(entry["hwnd"])
        self._selected_window_title = entry["title"]
        self.save_settings()
        self.capture_status.configure(
            text=f"캡처할 창으로 '{entry['title']}'을(를) 골랐어. "
                 f"[📷 인식하기]를 누르면 그 창을 캡처해.")

    # ---------- 탭 1: 인식 ----------
    def _build_capture_tab(self, notebook):
        frame = ttk.Frame(notebook, padding=(12, 10))
        notebook.add(frame, text="📷 인식")
        self.capture_tab = frame
        self.capture_image = None
        self.capture_scale = 1.0
        self.capture_region = None
        self._drag_start = None
        self._preview_photo = None

        ttk.Label(
            frame,
            text="화면을 읽어서 전투원·장비·제조 시간을 찾아줘. 조작 없이 읽기만 해 (읽기 전용).",
            style="Muted.TLabel",
        ).pack(anchor="w")

        action = ttk.Frame(frame)
        action.pack(fill="x", pady=(6, 2))
        self.capture_action_row = action
        self.capture_button = ttk.Button(action, text="📷 인식하기",
                                         style="Main.TButton",
                                         command=self._capture_and_ocr)
        self.capture_button.pack(side="left")
        ttk.Label(action, text="캡처 대상", style="Muted.TLabel").pack(side="left", padx=(16, 4))
        self.target_box = ttk.Combobox(
            action, textvariable=self.target_var, values=TARGET_LABEL_LIST,
            state="readonly", width=40)
        self.target_box.pack(side="left")
        self.target_box.bind("<<ComboboxSelected>>", self._on_target_changed)
        ttk.Button(action, text="미니 모드", style="Accent.TButton",
                   command=self._enter_mini).pack(side="right")
        ttk.Button(action, text="⚙ 고급", style="Small.TButton",
                   command=self._toggle_advanced).pack(side="right", padx=6)

        # 고급 옵션 (기본 숨김)
        adv = ttk.Frame(frame)
        self.advanced_frame = adv
        row_a = ttk.Frame(adv)
        row_a.pack(fill="x", pady=(2, 2))
        ttk.Label(row_a, text="scrcpy 경로", style="Muted.TLabel").pack(side="left", padx=(0, 4))
        self.scrcpy_entry = ttk.Entry(row_a, textvariable=self.scrcpy_var, width=24)
        self.scrcpy_entry.pack(side="left")
        ttk.Button(row_a, text="scrcpy 찾기", style="Small.TButton",
                   command=self._browse_scrcpy).pack(side="left", padx=(4, 2))
        ttk.Button(row_a, text="미러링 실행", style="Small.TButton",
                   command=self._run_scrcpy).pack(side="left", padx=2)
        ttk.Checkbutton(row_a, text="최소화 시 ADB 직접 캡처",
                        variable=self.adb_capture_var,
                        command=self.save_settings).pack(side="left", padx=(10, 0))
        row_b = ttk.Frame(adv)
        row_b.pack(fill="x", pady=(0, 2))
        ttk.Button(row_b, text="이미지 열기", style="Small.TButton",
                   command=self._open_image).pack(side="left", padx=(0, 4))
        ttk.Button(row_b, text="캡처 저장", style="Small.TButton",
                   command=self._save_capture).pack(side="left", padx=4)
        ttk.Button(row_b, text="영역 초기화", style="Small.TButton",
                   command=self._clear_region).pack(side="left", padx=4)
        ttk.Label(row_b, text="미리보기를 드래그하면 인식 영역을 좁힐 수 있어. "
                              "작은 창은 OCR 전에 자동 확대해.",
                  style="Muted.TLabel").pack(side="left", padx=8)

        # 창 직접 고르기 (캡처 대상이 '현재 열린 창 직접 고르기'일 때만 보인다)
        pick_row = ttk.Frame(frame)
        self.window_pick_row = pick_row
        ttk.Label(pick_row, text="창 선택", style="Muted.TLabel").pack(side="left", padx=(0, 4))
        self.window_pick_box = ttk.Combobox(
            pick_row, textvariable=self.window_choice_var, values=[], state="readonly",
            width=52)
        self.window_pick_box.pack(side="left", fill="x", expand=True)
        self.window_pick_box.bind("<<ComboboxSelected>>", self._on_window_chosen)
        ttk.Button(pick_row, text="목록 새로고침", style="Small.TButton",
                   command=self.refresh_window_choices).pack(side="left", padx=(6, 0))

        self.capture_status = ttk.Label(frame, text="아직 캡처한 화면이 없어.",
                                        style="Muted.TLabel", justify="left")
        self.capture_status.pack(fill="x", pady=(4, 2))
        self._wrap_label(self.capture_status)

        preview_holder = ttk.Frame(frame, style="Card.TFrame")
        preview_holder.pack(fill="x", pady=(0, 4))
        self.preview_canvas = tk.Canvas(preview_holder, height=150, bg="#222B35",
                                        highlightthickness=0)
        self.preview_canvas.pack(fill="x")
        self.preview_canvas.bind("<ButtonPress-1>", self._drag_begin)
        self.preview_canvas.bind("<B1-Motion>", self._drag_move)
        self.preview_canvas.bind("<ButtonRelease-1>", self._drag_end)

        manual = ttk.Frame(frame)
        manual.pack(fill="x", pady=(0, 6))
        ttk.Label(manual, text="직접 입력", style="Muted.TLabel").pack(side="left", padx=(0, 6))
        self.manual_var = tk.StringVar()
        self.manual_entry = ttk.Entry(manual, textvariable=self.manual_var, font=FONT_ENTRY)
        self.manual_entry.pack(side="left", fill="x", expand=True)
        self.manual_entry.bind("<Return>", lambda _e: self._manual_rank())
        self._install_placeholder(self.manual_entry, self.manual_var, MANUAL_PLACEHOLDER)
        ttk.Button(manual, text="찾기", style="Small.TButton",
                   command=self._manual_rank).pack(side="left", padx=(6, 0))

        card = ttk.Frame(frame, style="Card.TFrame", padding=(14, 10))
        card.pack(fill="both", expand=True)
        self.pick_label = ttk.Label(card, text="아직 인식한 결과가 없어 — 위의 [📷 인식하기]를 눌러줘.",
                                    style="CardTitle.TLabel", font=FONT_BIG)
        self.pick_label.pack(anchor="w", fill="x")
        self._wrap_label(self.pick_label)
        self.result_summary_label = ttk.Label(
            card, text="캡처한 화면에서 전투원·장비 이름이나 제조 시간(HH:MM)을 찾아 여기에 보여줘.",
            style="CardHint.TLabel", justify="left")
        self.result_summary_label.pack(anchor="w", fill="x", pady=(2, 4))
        self._wrap_label(self.result_summary_label)
        self.capture_result = self._make_text(card, height=8)
        self.capture_result.pack(fill="both", expand=True)
        self._fill_styled(self.capture_result, viewmodel.styled_lines([
            "사용법:",
            "1. 휴대폰과 연결(Phone Link) 창 또는 PC 게임 창을 띄워.",
            "2. [📷 인식하기] 한 번 — 캡처하고 바로 찾아줘. (게임 조작 없음 · 읽기 전용)",
            "3. 제조 시간(예: 04:30)이 읽히면 그 시간에 나오는 전투원·장비 후보를 전부 보여줘.",
        ]))

    def _toggle_advanced(self):
        if self._advanced_visible:
            self.advanced_frame.pack_forget()
            self._advanced_visible = False
        else:
            self.advanced_frame.pack(fill="x", pady=(2, 0), after=self.capture_action_row)
            self._advanced_visible = True

    def _set_capture_image(self, image, source_label):
        self.capture_image = image
        self.capture_region = None
        preview, scale = image.scaled_to_fit(760, 150)
        self.capture_scale = scale
        self._preview_photo = tk.PhotoImage(data=preview.to_ppm())
        canvas = self.preview_canvas
        canvas.delete("all")
        canvas.configure(height=max(40, preview.height))
        canvas.create_image(0, 0, anchor="nw", image=self._preview_photo, tags="preview")
        note = ""
        if not any(image.rgb[::997]):
            note = " 화면이 검게 캡처됐어. 창이 최소화됐으면 펼치거나 전체 화면 캡처를 써줘."
        if "ADB" in source_label:
            status = f"{source_label} 캡처 완료. 이제 인식 버튼을 눌러줘.{note}"
        else:
            status = (f"{source_label} 캡처 완료 ({image.width}×{image.height}). "
                      f"이제 인식 버튼을 눌러줘.{note}")
        self.capture_status.configure(text=status)

    def _capture(self):
        try:
            image, source_label = capture.capture_target(
                self._current_target(), self.scrcpy_var.get().strip(),
                allow_adb=bool(self.adb_capture_var.get()),
                window_hwnd=self._current_window_hwnd())
        except (capture.CaptureError, imaging.ImageError, OSError, ValueError) as exc:
            self.capture_status.configure(text=str(exc))
            return None
        self._set_capture_image(image, source_label)
        return source_label

    def _capture_and_ocr(self):
        source = self._capture()
        if source is not None and self.capture_image is not None:
            self._run_ocr()

    def _open_image(self):
        path = filedialog.askopenfilename(
            title="캡처 이미지 열기",
            filetypes=[("이미지", "*.png *.bmp *.ppm"), ("모든 파일", "*.*")],
        )
        if not path:
            return
        try:
            image = imaging.load_image_file(path)
        except (imaging.ImageError, OSError) as exc:
            self.capture_status.configure(text=f"이미지를 못 열었어: {exc}")
            return
        self._set_capture_image(image, os.path.basename(path))

    def _save_capture(self):
        if self.capture_image is None:
            self.capture_status.configure(text="저장할 캡처가 없어. 먼저 캡처해줘.")
            return
        folder = capture.default_capture_dir()
        try:
            os.makedirs(folder, exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            path = os.path.join(folder, f"lastorigin-capture-{stamp}.png")
            self.capture_image.save_png(path)
        except OSError as exc:
            self.capture_status.configure(text=f"캡처 저장 실패: {exc}")
            return
        self.capture_status.configure(text=f"캡처 저장했어: {path}")

    def _drag_begin(self, event):
        self._drag_start = (event.x, event.y)

    def _drag_move(self, event):
        if not self._drag_start or self.capture_image is None:
            return
        canvas = self.preview_canvas
        canvas.delete("region")
        canvas.create_rectangle(
            self._drag_start[0], self._drag_start[1], event.x, event.y,
            outline="#ffd60a", width=2, tags="region")

    def _drag_end(self, event):
        if not self._drag_start or self.capture_image is None:
            self._drag_start = None
            return
        x0, y0 = self._drag_start
        x1, y1 = event.x, event.y
        self._drag_start = None
        if abs(x1 - x0) < 8 or abs(y1 - y0) < 8:
            return
        scale = self.capture_scale or 1.0
        region = (int(min(x0, x1) / scale), int(min(y0, y1) / scale),
                  int(max(x0, x1) / scale), int(max(y0, y1) / scale))
        self.capture_region = region
        self.capture_status.configure(
            text=f"인식 영역 지정했어 ({region[2] - region[0]}×{region[3] - region[1]}). "
                 f"인식 버튼을 눌러줘.")

    def _clear_region(self):
        self.capture_region = None
        self.preview_canvas.delete("region")
        self.capture_status.configure(text="영역을 초기화했어. 전체 화면을 읽을게.")

    def _run_ocr(self, mini=False):
        status_label = self.mini_status if mini else self.capture_status
        if self.capture_image is None:
            status_label.configure(text="먼저 캡처하거나 이미지를 열어줘.")
            return
        image = self.capture_image
        if self.capture_region:
            image = image.crop(*self.capture_region)
        self.capture_button.configure(state="disabled")
        status_label.configure(text="인식 중…")
        result_queue = queue.Queue()

        def work():
            try:
                ocr_input = imaging.prepare_for_ocr(image)
                extra_note = ""
                if ocr_input is not image and image.width > 0:
                    factor = ocr_input.width / float(image.width)
                    extra_note = (f" · 작은 화면 자동 확대 {factor:.1f}배"
                                  f"({ocr_input.width}×{ocr_input.height})")
                text, engine = ocr.ocr_image(ocr_input)
                result_queue.put((True, text, engine, extra_note))
            except (ocr.OcrUnavailable, ocr.OcrFailed) as exc:
                result_queue.put((False, str(exc), "", ""))
            except Exception as exc:  # 예상 못 한 오류도 화면에 알린다
                result_queue.put((False, f"인식 중 오류: {exc}", "", ""))

        def poll():
            try:
                ok, payload, engine, extra_note = result_queue.get_nowait()
            except queue.Empty:
                self.after(100, poll)
                return
            self.capture_button.configure(state="normal")
            if not ok:
                self.capture_status.configure(text=payload)
                self.mini_status.configure(text=payload)
                self._show_unknown(payload, payload)
                return
            note = f" ({engine}{extra_note})"
            self.capture_status.configure(text=f"인식 완료{note}.")
            self.mini_status.configure(text=f"인식 완료{note}.")
            self._show_result(payload, ocr_text=payload)

        threading.Thread(target=work, daemon=True).start()
        self.after(100, poll)

    def _show_unknown(self, headline, detail):
        self.pick_label.configure(text="인식 불가 (미확인)", foreground=DANGER)
        self.result_summary_label.configure(text=detail or "")
        self._fill_styled(self.capture_result, viewmodel.styled_lines([
            detail or "아무 글자도 못 읽었어.",
            "",
            "수동 입력 칸에 화면의 전투원·장비 이름이나 제조 시간(HH:MM)을 그대로 적으면 바로 찾아줄게.",
        ]))

    def _manual_text(self):
        text = self.manual_var.get().strip()
        return "" if text == MANUAL_PLACEHOLDER else text

    def _manual_rank(self):
        text = self._manual_text()
        if not text:
            self.capture_status.configure(text="화면 문구를 먼저 적어줘.")
            try:
                self.manual_entry.focus_set()
            except tk.TclError:
                pass
            return
        self._show_result(text, ocr_text=None)

    def _show_result(self, text, ocr_text):
        result = advisor.advise(text)
        self._last_result = result
        ok = bool(result.get("pick"))
        self.pick_label.configure(
            text=result.get("headline") or ("아는 내용을 못 찾았어 (미확인)"),
            foreground=OK if ok else DANGER)
        self.result_summary_label.configure(text=result.get("summary") or "")
        self._update_mini_labels(result)
        self._fill_styled(self.capture_result, viewmodel.advisor_display(result, ocr_text))

    # ---------- 탭 2: 도감 ----------
    def _build_search_tab(self, notebook):
        frame = ttk.Frame(notebook, padding=(12, 10))
        notebook.add(frame, text="🔎 도감")
        self.search_tab = frame

        top = ttk.Frame(frame)
        top.pack(fill="x")
        ttk.Label(top, text="검색", style="Muted.TLabel").pack(side="left", padx=(0, 6))
        self.query_var = tk.StringVar()
        self.search_entry = ttk.Entry(top, textvariable=self.query_var, font=FONT_ENTRY)
        self.search_entry.pack(side="left", fill="x", expand=True)
        self.search_entry.bind("<KeyRelease>", lambda _e: self.run_search())
        self._install_placeholder(self.search_entry, self.query_var, SEARCH_PLACEHOLDER)

        filter_row = ttk.Frame(frame)
        filter_row.pack(fill="x", pady=(6, 2))
        self.kind_var = tk.StringVar(value=search.KIND_ALL)
        self.kind_chip_buttons = {}
        for kind in viewmodel.SEARCH_KIND_CHIPS:
            btn = ttk.Button(filter_row, text=kind, style="Chip.TButton",
                             command=lambda k=kind: self._set_kind(k))
            btn.pack(side="left", padx=(0, 4))
            self.kind_chip_buttons[kind] = btn
        ttk.Label(filter_row, text="등급", style="Muted.TLabel").pack(side="left", padx=(10, 2))
        self.rarity_filter_var = tk.StringVar(value="전체")
        rarity_box = ttk.Combobox(filter_row, textvariable=self.rarity_filter_var,
                                  values=RARITY_FILTERS, state="readonly", width=4)
        rarity_box.pack(side="left", padx=(0, 6))
        rarity_box.bind("<<ComboboxSelected>>", lambda _e: self.run_search())
        ttk.Label(filter_row, text="유형", style="Muted.TLabel").pack(side="left", padx=(0, 2))
        self.type_filter_var = tk.StringVar(value="전체")
        type_box = ttk.Combobox(filter_row, textvariable=self.type_filter_var,
                                values=UNIT_TYPE_FILTERS, state="readonly", width=5)
        type_box.pack(side="left", padx=(0, 6))
        type_box.bind("<<ComboboxSelected>>", lambda _e: self.run_search())
        ttk.Label(filter_row, text="역할", style="Muted.TLabel").pack(side="left", padx=(0, 2))
        self.role_filter_var = tk.StringVar(value="전체")
        role_box = ttk.Combobox(filter_row, textvariable=self.role_filter_var,
                                values=ROLE_FILTERS, state="readonly", width=5)
        role_box.pack(side="left", padx=(0, 6))
        role_box.bind("<<ComboboxSelected>>", lambda _e: self.run_search())
        ttk.Label(filter_row, text="제조시간", style="Muted.TLabel").pack(side="left", padx=(0, 2))
        self.time_filter_var = tk.StringVar()
        time_entry = ttk.Entry(filter_row, textvariable=self.time_filter_var, width=6)
        time_entry.pack(side="left", padx=(0, 6))
        time_entry.bind("<KeyRelease>", lambda _e: self.run_search())
        ttk.Label(filter_row, text="획득처", style="Muted.TLabel").pack(side="left", padx=(0, 2))
        self.drop_filter_var = tk.StringVar()
        drop_entry = ttk.Entry(filter_row, textvariable=self.drop_filter_var)
        drop_entry.pack(side="left", fill="x", expand=True, padx=(0, 2))
        drop_entry.bind("<KeyRelease>", lambda _e: self.run_search())

        self.search_count_label = ttk.Label(frame, text="", style="Muted.TLabel")
        self.search_count_label.pack(anchor="w", pady=(2, 4))

        holder, self.search_tree = self._make_tree(
            frame, viewmodel.SEARCH_COLUMNS_UI, height=9)
        holder.pack(fill="both", expand=True)
        self.search_tree.bind("<<TreeviewSelect>>", self._show_search_detail)
        self.search_results = []

        detail_card = ttk.Frame(frame, style="Card.TFrame", padding=(14, 8))
        detail_card.pack(fill="both", expand=True, pady=(6, 0))
        self.search_detail = self._make_text(detail_card, height=9)
        self.search_detail.pack(fill="both", expand=True)
        self._fill_styled(self.search_detail, viewmodel.styled_lines([
            "검색어를 입력하면 전투원·장비를 바로 찾아줘. 글자를 치면 즉시 걸러져.",
            "예: '라비아타', '02:00', '출력 강화', '빨칩', '중장형', '지고의 저녁 식사'",
        ]))
        self._set_chip_state(self.kind_chip_buttons, search.KIND_ALL)

    def _set_kind(self, kind):
        self.kind_var.set(kind)
        self._set_chip_state(self.kind_chip_buttons, kind)
        self.run_search()

    def _search_query(self):
        text = self.query_var.get().strip()
        return "" if text == SEARCH_PLACEHOLDER else text

    def run_search(self):
        def val(var):
            v = var.get()
            return "" if v == "전체" else v
        results = search.search_all(
            self._search_query(),
            kind=self.kind_var.get(),
            rarity=val(self.rarity_filter_var),
            unit_type=val(self.type_filter_var),
            role=val(self.role_filter_var),
            craft_time=self.time_filter_var.get().strip(),
            drop=self.drop_filter_var.get().strip(),
            limit=1000,
        )
        self.search_results = results
        self.search_tree.delete(*self.search_tree.get_children())
        for i, r in enumerate(results):
            values = viewmodel.search_row(r)
            self.search_tree.insert("", "end", iid=f"s{i}", values=values,
                                    tags=(self._row_tag(i),))
        self.search_count_label.configure(
            text=f"결과 {len(results)}개 — 목록에서 고르면 아래에 상세가 보여")
        children = self.search_tree.get_children()
        if children:
            self.search_tree.selection_set(children[0])
            self.search_tree.focus(children[0])
            self._show_search_detail()
        else:
            self._fill_styled(self.search_detail, viewmodel.styled_lines([
                "검색 결과가 없어. 다른 이름·제조 시간(01:50)·획득처로 찾아봐.",
            ]))

    def _show_search_detail(self, _event=None):
        sel = self.search_tree.selection()
        if not sel:
            return
        try:
            index = int(str(sel[0]).lstrip("s"))
        except ValueError:
            return
        if index < 0 or index >= len(self.search_results):
            return
        result = self.search_results[index]
        self._fill_styled(self.search_detail,
                          viewmodel.styled_lines(search.detail_text(result)))

    # ---------- 탭 3: 제조식 ----------
    def _build_manufacturing_tab(self, notebook):
        frame = ttk.Frame(notebook, padding=(12, 10))
        notebook.add(frame, text="🏭 제조식")
        self.mfg_tab = frame

        self.mfg_banner = ttk.Label(frame, text=viewmodel.MFG_BANNER,
                                    style="Banner.TLabel", padding=(10, 6),
                                    background=WARN_BG, foreground=WARN,
                                    font=FONT_BOLD, anchor="w")
        self.mfg_banner.pack(fill="x", pady=(0, 6))

        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(0, 4))
        self.mfg_section_var = tk.StringVar(value="all")
        self.mfg_chip_buttons = {}
        for key, label in viewmodel.MFG_SECTION_FILTERS:
            btn = ttk.Button(row, text=label, style="Chip.TButton",
                             command=lambda k=key: self._set_mfg_section(k))
            btn.pack(side="left", padx=(0, 4))
            self.mfg_chip_buttons[key] = btn
        self.mfg_heading_label = ttk.Label(row, text="", style="Muted.TLabel")
        self.mfg_heading_label.pack(side="left", padx=10)
        self._set_chip_state(self.mfg_chip_buttons, "all")

        holder, self.mfg_tree = self._make_tree(
            frame, viewmodel.MFG_COLUMNS_UI, height=14)
        holder.pack(fill="both", expand=True)
        for key in viewmodel.MFG_COLUMN_KEYS:
            self.mfg_tree.heading(key, command=lambda c=key: self._sort_mfg(c))
        self.mfg_tree.bind("<<TreeviewSelect>>", self._on_mfg_select)

        detail = ttk.Frame(frame, style="Card.TFrame", padding=(12, 8))
        detail.pack(fill="x", pady=(6, 0))
        self.mfg_copy_button = ttk.Button(detail, text="📋 자원 비율 복사",
                                          style="Accent.TButton",
                                          command=self._copy_mfg_ratio, state="disabled")
        self.mfg_copy_button.pack(side="right", padx=(8, 0))
        self.mfg_detail_label = ttk.Label(detail, text=viewmodel.MFG_DETAIL_HINT,
                                          style="CardHint.TLabel", justify="left")
        self.mfg_detail_label.pack(side="left", fill="x", expand=True)
        self._wrap_label(self.mfg_detail_label)
        self.mfg_copy_status = ttk.Label(detail, text="", style="CardMuted.TLabel",
                                          foreground=TEAL)
        self.mfg_copy_status.pack(side="right", padx=(8, 0))

    def _set_mfg_section(self, section):
        self.mfg_section_var.set(section)
        self._set_chip_state(self.mfg_chip_buttons, section)
        self._mfg_sort_col = None
        self._mfg_sort_desc = False
        self.show_manufacturing()

    def show_manufacturing(self):
        section = self.mfg_section_var.get()
        if section not in ("all", "normal", "special", "equipment"):
            section = "all"
        mfg = data.MANUFACTURING
        rows = viewmodel.mfg_rows(mfg, section)
        if self._mfg_sort_col:
            rows = viewmodel.sort_mfg_rows(rows, self._mfg_sort_col, self._mfg_sort_desc)
        self._mfg_rows_data = rows
        self._mfg_selected = None
        self.mfg_tree.delete(*self.mfg_tree.get_children())
        for i, row in enumerate(rows):
            kind = "group" if row.get("group") else ""
            self.mfg_tree.insert("", "end", iid=f"m{i}",
                                 values=viewmodel.mfg_row_values(row),
                                 tags=(self._row_tag(i, kind),))
        self.mfg_heading_label.configure(text=viewmodel.mfg_heading(mfg, section))
        for key, title, *_rest in viewmodel.MFG_COLUMNS_UI:
            mark = ""
            if self._mfg_sort_col == key:
                mark = "  ▼" if self._mfg_sort_desc else "  ▲"
            self.mfg_tree.heading(key, text=title + mark)
        self.mfg_detail_label.configure(text=viewmodel.MFG_DETAIL_HINT)
        self.mfg_copy_button.configure(state="disabled")
        self.mfg_copy_status.configure(text="")
        if rows:
            self.mfg_tree.selection_set("m0")
            self.mfg_tree.focus("m0")
            self._on_mfg_select()

    def _on_mfg_select(self, _event=None):
        sel = self.mfg_tree.selection()
        if not sel:
            return
        try:
            index = int(str(sel[0]).lstrip("m"))
        except ValueError:
            return
        if index < 0 or index >= len(self._mfg_rows_data):
            return
        row = self._mfg_rows_data[index]
        self._mfg_selected = row
        self.mfg_detail_label.configure(text=row.get("detail") or row.get("name") or "")
        self.mfg_copy_button.configure(state="normal" if row.get("copy") else "disabled")

    def _sort_mfg(self, col):
        if self._mfg_sort_col == col:
            self._mfg_sort_desc = not self._mfg_sort_desc
        else:
            self._mfg_sort_col = col
            self._mfg_sort_desc = False
        self.show_manufacturing()

    def _copy_mfg_ratio(self):
        row = self._mfg_selected
        text = (row or {}).get("copy") or ""
        if not text:
            self.mfg_copy_status.configure(text="복사할 자원 비율이 없어")
            return
        copied = False
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update_idletasks()
            copied = True
        except tk.TclError:
            copied = False
        if copied:
            self.mfg_copy_status.configure(text=f"복사됨: {text}", foreground=TEAL)
        else:
            self.mfg_copy_status.configure(text="클립보드 복사 실패", foreground=DANGER)

    # ---------- 탭 4: 자율전투 ----------
    def _build_auto_tab(self, notebook):
        frame = ttk.Frame(notebook, padding=(12, 10))
        notebook.add(frame, text="⚡ 자율전투")
        self.auto_tab = frame

        row1 = ttk.Frame(frame)
        row1.pack(fill="x")
        ttk.Label(row1, text="배속 추천", style="Muted.TLabel").pack(side="left", padx=(0, 6))
        self.auto_speed_buttons = {}
        for sp in viewmodel.AUTO_SPEEDS:
            btn = ttk.Button(row1, text=f"{sp} 추천", style="Chip.TButton",
                             command=lambda s=sp: self._set_auto_speed(s))
            btn.pack(side="left", padx=(0, 4))
            self.auto_speed_buttons[sp] = btn
        ttk.Button(row1, text="🔄 새로고침", style="Small.TButton",
                   command=self.refresh_auto).pack(side="right")

        row2 = ttk.Frame(frame)
        row2.pack(fill="x", pady=(5, 4))
        ttk.Label(row2, text="재료", style="Muted.TLabel").pack(side="left", padx=(0, 6))
        self.auto_mat_buttons = {}
        for key, label in viewmodel.AUTO_QUICK_MATERIALS:
            btn = ttk.Button(row2, text=label, style="Chip.TButton",
                             command=lambda k=key: self._set_auto_material(k))
            btn.pack(side="left", padx=(0, 4))
            self.auto_mat_buttons[key] = btn
        self.auto_mat_box = ttk.Combobox(
            row2, textvariable=self.auto_material_var,
            values=AUTO_MATERIAL_CHOICES, state="readonly", width=14)
        self.auto_mat_box.pack(side="right")
        self.auto_mat_box.bind("<<ComboboxSelected>>", lambda _e: self._on_auto_change())
        ttk.Label(row2, text="다른 재료", style="Muted.TLabel").pack(side="right", padx=(8, 4))

        card = ttk.Frame(frame, style="Card.TFrame", padding=(14, 8))
        card.pack(fill="x", pady=(0, 6))
        self.auto_summary_label = ttk.Label(card, text="", style="CardTitle.TLabel")
        self.auto_summary_label.pack(anchor="w", fill="x")
        self._wrap_label(self.auto_summary_label)
        self.auto_summary_sub = ttk.Label(card, text="", style="CardHint.TLabel",
                                          justify="left")
        self.auto_summary_sub.pack(anchor="w", fill="x", pady=(2, 0))
        self._wrap_label(self.auto_summary_sub)

        paned = ttk.Panedwindow(frame, orient="vertical")
        paned.pack(fill="both", expand=True)
        self.auto_paned = paned
        top_pane = ttk.Frame(paned)
        bottom_pane = ttk.Frame(paned)
        paned.add(top_pane, weight=3)
        paned.add(bottom_pane, weight=1)
        paned.bind("<Configure>", self._maybe_init_auto_sash)

        holder, self.auto_tree = self._make_tree(
            top_pane, viewmodel.AUTO_COLUMNS_UI, height=9, hscroll=True)
        holder.pack(fill="both", expand=True)
        for col in viewmodel.AUTO_COLUMN_KEYS:
            self.auto_tree.heading(col, command=lambda c=col: self._sort_auto_by(c))
        self.auto_tree.bind("<<TreeviewSelect>>", self._on_auto_select)

        detail = ttk.Frame(top_pane, style="Card.TFrame", padding=(12, 7))
        detail.pack(fill="x", pady=(6, 0))
        self.auto_detail_label = ttk.Label(detail, text=viewmodel.AUTO_DETAIL_HINT,
                                           style="CardHint.TLabel", justify="left")
        self.auto_detail_label.pack(fill="x")
        self._wrap_label(self.auto_detail_label)

        sub = ttk.Notebook(bottom_pane)
        self.auto_sub_notebook = sub
        sub.pack(fill="both", expand=True, pady=(6, 0))

        combo_tab = ttk.Frame(sub, padding=(6, 6))
        sub.add(combo_tab, text="🧩 거지런 조합")
        combo_holder, self.auto_combo_tree = self._make_tree(
            combo_tab,
            [("combo", "조합", 180, "w", True),
             ("ratio", "비율", 60, "center", False),
             ("main", "주요 지수", 560, "w", True)],
            height=4, hscroll=True)
        combo_holder.pack(fill="both", expand=True)

        jeol_tab = ttk.Frame(sub, padding=(6, 6))
        sub.add(jeol_tab, text="📈 쫄작 경로")
        jeol_holder, self.auto_jeoljak_tree = self._make_tree(
            jeol_tab,
            [("combo", "조합", 120, "w", False),
             ("stage", "스테이지", 240, "w", True),
             ("note", "비고", 460, "w", True)],
            height=4, hscroll=True)
        jeol_holder.pack(fill="both", expand=True)

        notes_tab = ttk.Frame(sub, padding=(4, 4))
        sub.add(notes_tab, text="📌 가이드 메모")
        self.auto_notes_text = self._make_text(notes_tab, height=5)
        self.auto_notes_text.pack(fill="both", expand=True)

        self.auto_detail_label.configure(text=viewmodel.AUTO_DETAIL_HINT)

    def _maybe_init_auto_sash(self, event=None):
        if self._auto_sash_done:
            return
        try:
            height = self.auto_paned.winfo_height()
        except tk.TclError:
            return
        if height < 240:
            return
        self._auto_sash_done = True
        try:
            self.auto_paned.sashpos(0, max(220, int(height * 0.56)))
        except tk.TclError:
            self._auto_sash_done = False

    def _on_auto_change(self):
        mat_key = AUTO_MATERIAL_LABEL_TO_KEY.get(self.auto_material_var.get(), "")
        self._auto_sort_col = mat_key if mat_key in viewmodel.AUTO_METRIC_KEYS else None
        self._auto_sort_desc = True
        self.save_settings()
        self.refresh_auto()
        if mat_key == "jeoljak":
            self.auto_sub_notebook.select(1)

    def _set_auto_speed(self, speed):
        if speed not in viewmodel.AUTO_SPEEDS:
            return
        self.auto_speed_var.set(speed)
        self.save_settings()
        self.refresh_auto()

    def _set_auto_material(self, key):
        label = "전체" if not key else data.AUTO_MATERIAL_LABELS.get(key, "전체")
        self.auto_material_var.set(label)
        self._auto_sort_col = key if key in viewmodel.AUTO_METRIC_KEYS else None
        self._auto_sort_desc = True
        self.save_settings()
        self.refresh_auto()
        if key == "jeoljak":
            self.auto_sub_notebook.select(1)
        elif key:
            self.auto_sub_notebook.select(0)

    def _sort_auto_by(self, col):
        if self._auto_sort_col == col:
            self._auto_sort_desc = not self._auto_sort_desc
        else:
            self._auto_sort_col = col
            self._auto_sort_desc = col not in ("stage", "speed")
        self.refresh_auto()

    def refresh_auto(self):
        auto = data.AUTONOMOUS
        speed = self.auto_speed_var.get() if self.auto_speed_var.get() in viewmodel.AUTO_SPEEDS else "x3"
        mat_key = AUTO_MATERIAL_LABEL_TO_KEY.get(self.auto_material_var.get(), "")
        self._auto_rows = list(auto.get("stage_index_rows") or [])
        if self._auto_sort_col not in viewmodel.AUTO_COLUMN_KEYS:
            self._auto_sort_col = None
        rows = viewmodel.sort_auto_rows(self._auto_rows, self._auto_sort_col,
                                        self._auto_sort_desc)
        self._auto_display_rows = rows

        self.auto_tree.delete(*self.auto_tree.get_children())
        top_pos = (viewmodel.top_positions(rows, self._auto_sort_col)
                   if self._auto_sort_col in viewmodel.AUTO_METRIC_KEYS else set())
        base_names = viewmodel.base_stage_names(auto, speed)
        for i, row in enumerate(rows):
            if i in top_pos:
                kind = "top"
            elif viewmodel.stage_in_base(row.get("stage", ""), base_names):
                kind = "base"
            else:
                kind = ""
            self.auto_tree.insert("", "end", iid=f"a{i}",
                                  values=viewmodel.auto_row_values(row),
                                  tags=(self._row_tag(i, kind),))
        for key, title, *_rest in viewmodel.AUTO_COLUMNS_UI:
            mark = ""
            if self._auto_sort_col == key:
                mark = "  ▼" if self._auto_sort_desc else "  ▲"
            self.auto_tree.heading(key, text=title + mark)

        summary = viewmodel.auto_summary(auto, speed, mat_key)
        self.auto_summary_label.configure(text=summary["line1"])
        self.auto_summary_sub.configure(text=summary["line2"])
        self.auto_detail_label.configure(text=viewmodel.AUTO_DETAIL_HINT)

        combos = viewmodel.beggar_combo_rows(auto, mat_key)
        self.auto_combo_tree.delete(*self.auto_combo_tree.get_children())
        combo_top = (viewmodel.combo_top_positions(combos)
                     if mat_key in viewmodel.AUTO_METRIC_KEYS else set())
        for i, combo in enumerate(combos):
            kind = "top" if i in combo_top else ""
            self.auto_combo_tree.insert(
                "", "end", iid=f"c{i}",
                values=(combo["combo"], combo["ratio"], combo["main"]),
                tags=(self._row_tag(i, kind),))

        jeol = viewmodel.jeoljak_rows(auto)
        self.auto_jeoljak_tree.delete(*self.auto_jeoljak_tree.get_children())
        for i, row in enumerate(jeol):
            self.auto_jeoljak_tree.insert(
                "", "end", iid=f"j{i}",
                values=(row["combo"], row["stage"], row["note"]),
                tags=(self._row_tag(i),))

        self._fill_styled(self.auto_notes_text, viewmodel.auto_notes_display(auto))
        self._set_chip_state(self.auto_speed_buttons, speed)
        self._set_chip_state(self.auto_mat_buttons, mat_key)

    def _on_auto_select(self, _event=None):
        sel = self.auto_tree.selection()
        if not sel:
            return
        try:
            index = int(str(sel[0]).lstrip("a"))
        except ValueError:
            return
        if index < 0 or index >= len(self._auto_display_rows):
            return
        speed = self.auto_speed_var.get() if self.auto_speed_var.get() in viewmodel.AUTO_SPEEDS else "x3"
        self.auto_detail_label.configure(
            text=viewmodel.stage_detail(self._auto_display_rows[index],
                                        data.AUTONOMOUS, speed))

    # ---------- 탭 5: 가이드 ----------
    def _build_guide_tab(self, notebook):
        frame = ttk.Frame(notebook, padding=(12, 10))
        notebook.add(frame, text="📘 가이드")
        self.guide_tab = frame
        guide = data.BEGINNER_GUIDE

        top = ttk.Frame(frame)
        top.pack(fill="x")
        ttk.Label(top, text="섹션", style="Muted.TLabel").pack(side="left", padx=(0, 6))
        self.guide_section_var = tk.StringVar(value="all")
        self.guide_chip_buttons = {}
        for key, label in viewmodel.guide_filters(guide):
            btn = ttk.Button(top, text=label, style="Chip.TButton",
                             command=lambda k=key: self._set_guide_section(k))
            btn.pack(side="left", padx=(0, 4))
            self.guide_chip_buttons[key] = btn
        self.guide_heading_label = ttk.Label(top, text="", style="Muted.TLabel")
        self.guide_heading_label.pack(side="left", padx=10)

        # 오른쪽: 오늘의 일일 숙제 카드 (고정 폭)
        right = ttk.Frame(frame, style="Card.TFrame", padding=(14, 10), width=330)
        right.pack(side="right", fill="y", padx=(8, 0), pady=(6, 0))
        right.pack_propagate(False)
        self.guide_checklist_card = right

        ttk.Label(right, text="오늘의 일일 숙제", style="CardTitle.TLabel").pack(anchor="w")
        self.guide_date_label = ttk.Label(right, text="", style="CardHint.TLabel", justify="left")
        self.guide_date_label.pack(fill="x", pady=(2, 0))
        self._wrap_label(self.guide_date_label, pad=6)
        self.guide_progress_label = ttk.Label(right, text="0 / 9 완료", style="CardMuted.TLabel")
        self.guide_progress_label.pack(anchor="w", pady=(2, 6))

        note = ttk.Label(
            right,
            text="매일 오전 9시(한국 시각)에 자동 초기화돼. 체크 내용은 이 PC에만 저장돼.",
            style="CardMuted.TLabel", justify="left")
        note.pack(side="bottom", fill="x", pady=(8, 0))
        self._wrap_label(note, pad=6)
        self.guide_clear_button = ttk.Button(
            right, text="전체 체크 해제", style="Small.TButton",
            command=self.clear_guide_checks)
        self.guide_clear_button.pack(side="bottom", anchor="w", pady=(6, 0))

        self.guide_vars = {}
        self.guide_checkbuttons = {}
        for item in viewmodel.guide_checklist(guide):
            cid = str(item.get("id", ""))
            if not cid:
                continue
            var = tk.BooleanVar(value=False)
            # ttk.Checkbutton에는 wraplength가 없어서 줄바꿈되는 tk.Checkbutton을 카드 색에 맞춰 쓴다.
            cb = tk.Checkbutton(
                right, text=viewmodel.guide_checklist_label(item), variable=var,
                command=self._on_guide_check, wraplength=288, justify="left",
                anchor="w", bg=CARD, activebackground=CARD, fg=TEXT,
                activeforeground=TEXT, selectcolor=CARD, highlightthickness=0,
                bd=0, font=FONT)
            cb.pack(anchor="w", fill="x", pady=1)
            self.guide_vars[cid] = var
            self.guide_checkbuttons[cid] = cb

        # 왼쪽: 섹션 카드 스크롤 영역
        left = ttk.Frame(frame)
        left.pack(side="left", fill="both", expand=True, pady=(6, 0))
        self.guide_canvas = tk.Canvas(left, bg=BG, highlightthickness=0, bd=0)
        vsb = ttk.Scrollbar(left, orient="vertical", command=self.guide_canvas.yview)
        self.guide_canvas.configure(yscrollcommand=vsb.set)
        self.guide_canvas.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")
        self.guide_cards_frame = ttk.Frame(self.guide_canvas)
        self._guide_window = self.guide_canvas.create_window(
            (0, 0), window=self.guide_cards_frame, anchor="nw")
        self.guide_cards_frame.bind("<Configure>", self._on_guide_cards_configure)
        self.guide_canvas.bind("<Configure>", self._on_guide_canvas_configure)
        self.guide_canvas.bind("<Enter>", self._bind_guide_wheel)
        self.guide_canvas.bind("<Leave>", self._unbind_guide_wheel)

    def _on_guide_cards_configure(self, _event=None):
        try:
            box = self.guide_canvas.bbox("all")
            if box:
                self.guide_canvas.configure(scrollregion=box)
        except tk.TclError:
            pass

    def _on_guide_canvas_configure(self, event):
        try:
            self.guide_canvas.itemconfigure(self._guide_window, width=event.width)
        except tk.TclError:
            pass

    def _bind_guide_wheel(self, _event=None):
        self.bind_all("<MouseWheel>", self._on_guide_wheel)

    def _unbind_guide_wheel(self, _event=None):
        self.unbind_all("<MouseWheel>")

    def _on_guide_wheel(self, event):
        delta = getattr(event, "delta", 0) or 0
        if delta:
            self.guide_canvas.yview_scroll(-1 if delta > 0 else 1, "units")

    def _set_guide_section(self, key):
        self.guide_section_var.set(key)
        self.refresh_guide()

    def refresh_guide(self):
        guide = data.BEGINNER_GUIDE
        filters = dict(viewmodel.guide_filters(guide))
        key = self.guide_section_var.get()
        if key not in filters:
            key = "all"
            self.guide_section_var.set(key)
        self._set_chip_state(self.guide_chip_buttons, key)
        sections = viewmodel.guide_sections(guide, key)
        for child in self.guide_cards_frame.winfo_children():
            child.destroy()
        for section in sections:
            self._build_guide_card(self.guide_cards_frame, section, guide)
        self.guide_heading_label.configure(
            text=viewmodel.guide_heading_text(guide, key, len(sections)))
        try:
            self.guide_canvas.yview_moveto(0)
        except tk.TclError:
            pass
        self._on_guide_cards_configure()

    def _build_guide_card(self, parent, section, guide):
        card = ttk.Frame(parent, style="Card.TFrame", padding=(16, 12))
        card.pack(fill="x", expand=True, pady=(0, 8), padx=(0, 6))
        head_row = ttk.Frame(card, style="CardInner.TFrame")
        head_row.pack(fill="x")
        ttk.Label(head_row, text=section.get("title", ""),
                  style="CardTitle.TLabel").pack(side="left")
        if section.get("summary"):
            summary = ttk.Label(card, text=section["summary"], style="CardMuted.TLabel",
                                justify="left")
            summary.pack(fill="x", pady=(2, 4))
            self._wrap_label(summary, pad=10)
        for item in viewmodel.guide_items(section):
            row = ttk.Frame(card, style="CardInner.TFrame")
            row.pack(fill="x", pady=1)
            head = item.get("head") or ""
            text = item.get("text") or ""
            if head:
                ttk.Label(row, text="• " + head, font=FONT_BOLD, foreground=ACCENT_DARK,
                          background=CARD).pack(side="left", anchor="n")
                if text:
                    body = ttk.Label(row, text=text, style="CardHint.TLabel", justify="left")
                    body.pack(side="left", fill="x", expand=True, padx=(8, 0))
                    self._wrap_label(body, pad=8)
            elif text:
                body = ttk.Label(row, text="• " + text, style="CardHint.TLabel", justify="left")
                body.pack(side="left", fill="x", expand=True)
                self._wrap_label(body, pad=8)
        sources = viewmodel.guide_section_sources(section, guide)
        if sources:
            src_row = ttk.Frame(card, style="CardInner.TFrame")
            src_row.pack(fill="x", pady=(8, 0))
            # 출처 버튼이 여러 개(6개)여도 카드 밖으로 넘치지 않게 두 열로 줄바꿈한다.
            src_row.columnconfigure(0, weight=1)
            src_row.columnconfigure(1, weight=1)
            for idx, src in enumerate(sources):
                btn = ttk.Button(
                    src_row,
                    text=f"출처 열기 — {src.get('short') or src.get('name', '')}",
                    style="Small.TButton",
                    command=lambda u=src.get("url", ""): self._open_guide_source(u))
                btn.grid(row=idx // 2, column=idx % 2, sticky="w", padx=(0, 6), pady=1)
        return card

    def _open_guide_source(self, url):
        if not isinstance(url, str) or not url.startswith(("https://", "http://")):
            return False
        try:
            return bool(webbrowser.open(url))
        except Exception:
            return False

    # 일일 숙제 체크리스트
    def _guide_ids(self):
        return list(self.guide_vars.keys())

    def _update_guide_status(self, now=None):
        total = len(self.guide_vars)
        done = len(self.guide_checked)
        text = f"{done} / {total} 완료"
        if total and done == total:
            text += " · 오늘 숙제 끝!"
        self.guide_progress_label.configure(text=text)
        self.guide_date_label.configure(text=viewmodel.guide_status_text(now))

    def _save_guide_state(self):
        try:
            storage.save_guide_state(self.guide_file, self._guide_date,
                                     sorted(self.guide_checked), self._guide_ids())
        except OSError:
            pass

    def load_guide_state(self, now=None):
        """저장된 숙제 체크 상태를 읽는다. 오전 9시 KST가 지나 날짜 키가 바뀌면 자동 초기화."""
        previous = getattr(self, "_guide_date", None)
        self._guide_date = viewmodel.guide_reset_date(now)
        try:
            state = storage.load_guide_state(self.guide_file, self._guide_date,
                                             self._guide_ids())
        except OSError:
            state = {"date": self._guide_date, "checked": []}
        self.guide_checked = set(state.get("checked") or [])
        for cid, var in self.guide_vars.items():
            var.set(cid in self.guide_checked)
        if previous is not None and previous != self._guide_date:
            self._save_guide_state()
        self._update_guide_status(now)

    def _on_guide_check(self):
        self.guide_checked = {cid for cid, var in self.guide_vars.items() if var.get()}
        self._save_guide_state()
        self._update_guide_status()

    def clear_guide_checks(self):
        self.guide_checked = set()
        for var in self.guide_vars.values():
            var.set(False)
        self._save_guide_state()
        self._update_guide_status()

    def _guide_tick(self):
        now = viewmodel.kst_now()
        if viewmodel.guide_reset_date(now) != self._guide_date:
            self.load_guide_state(now)
        else:
            self._update_guide_status(now)
        self._guide_after = self.after(30000, self._guide_tick)

    # ---------- 사용법 팝업 ----------
    def show_usage(self):
        if self._usage_win is not None:
            try:
                if self._usage_win.winfo_exists():
                    self._usage_win.deiconify()
                    self._usage_win.lift()
                    self._usage_win.focus_set()
                    return self._usage_win
            except tk.TclError:
                pass
        win = tk.Toplevel(self)
        win.title(viewmodel.USAGE_TITLE)
        win.configure(bg=BG)
        win.transient(self)
        win.geometry("660x700")
        win.minsize(520, 480)
        self._usage_win = win

        outer = ttk.Frame(win, padding=(18, 14))
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="라스트 오리진 PC 헬퍼 사용법", font=FONT_BIG,
                  foreground=ACCENT_DARK, background=BG).pack(anchor="w")
        ttk.Label(outer, text="화면을 읽기만 하는 도우미야. 30초면 익혀.",
                  style="Muted.TLabel").pack(anchor="w", pady=(2, 10))

        body = ttk.Frame(outer, style="Card.TFrame", padding=(16, 10))
        body.pack(fill="both", expand=True)
        labels = []
        for heading, lines in viewmodel.USAGE_SECTIONS:
            head = ttk.Label(body, text=heading, font=FONT_HEAD,
                             foreground=ACCENT_DARK, background=CARD)
            head.pack(anchor="w", pady=(10, 2))
            labels.append(head)
            for line in lines:
                label = ttk.Label(body, text=line, font=FONT, foreground=TEXT,
                                  background=CARD, justify="left", wraplength=560)
                label.pack(anchor="w", padx=(8, 0), pady=1)
                labels.append(label)
        win._usage_labels = labels

        ttk.Button(outer, text="닫기", style="Accent.TButton",
                   command=win.destroy).pack(anchor="e", pady=(12, 0))
        win.bind("<Escape>", lambda _e: win.destroy())
        return win

    # ---------- 자동 업데이트 ----------
    def _auto_check_update(self):
        if self._update_checking:
            return
        self._start_update_check(manual=False)

    def _manual_check_update(self):
        if self._update_checking:
            return
        self._start_update_check(manual=True)

    def _start_update_check(self, manual=False):
        self._update_checking = True
        if manual:
            self.update_button.configure(state="disabled")
        result_queue = queue.Queue()

        def work():
            try:
                result_queue.put(updater.check_for_update())
            except Exception as exc:  # updater 는 예외를 삼키지만 한 번 더 막는다
                result_queue.put(updater.UpdateCheck("error", message=f"업데이트 확인 실패: {exc}"))

        def poll():
            try:
                check = result_queue.get_nowait()
            except queue.Empty:
                self.after(120, poll)
                return
            self._update_checking = False
            if manual:
                self.update_button.configure(state="normal")
            self._handle_update_check(check, manual=manual)

        threading.Thread(target=work, daemon=True).start()
        self.after(120, poll)

    def _handle_update_check(self, check, manual=False):
        if check is None:
            return
        if check.status == "update" and check.release is not None:
            self._pending_release = check.release
            self._show_update_banner(check)
            if manual:
                if messagebox.askyesno(
                        "업데이트", f"{check.message}\n\n지금 업데이트할까?", parent=self):
                    self._start_update(check.release)
            return
        if not manual:
            return  # 자동 확인은 새 버전이 있을 때만 조용히 알린다
        if check.status == "latest":
            messagebox.showinfo("업데이트 확인", check.message, parent=self)
        else:
            messagebox.showinfo("업데이트 확인",
                                check.message or "업데이트를 확인하지 못했어.", parent=self)

    def _update_from_banner(self):
        if self._pending_release is not None:
            self._start_update(self._pending_release)

    def _start_update(self, release):
        if release is None:
            return
        if not updater.is_frozen():
            messagebox.showinfo(
                "업데이트",
                "자동 업데이트는 EXE로 실행할 때만 돼.\n브라우저로 릴리스 페이지를 열게.",
                parent=self)
            updater.open_release_page(release.html_url)
            return
        try:
            updater.apply_update(release)
        except updater.UpdateError as exc:
            messagebox.showwarning("업데이트 실패", f"{exc}\n\n릴리스 페이지를 열게.",
                                   parent=self)
            updater.open_release_page(release.html_url)
            return
        except Exception as exc:
            messagebox.showwarning(
                "업데이트 실패",
                f"업데이트 중 문제가 생겼어: {exc}\n\n릴리스 페이지를 열게.", parent=self)
            updater.open_release_page(release.html_url)
            return
        messagebox.showinfo("업데이트", "새 버전을 받았어. 앱을 닫고 새 버전으로 바꿀게.",
                            parent=self)
        self._on_close()

    # ---------- 미니 모드 ----------
    def _build_mini_bar(self):
        self.mini_frame = ttk.Frame(self)
        top = ttk.Frame(self.mini_frame)
        top.pack(fill="x", padx=8, pady=(8, 2))
        ttk.Label(top, text=f"라스트 오리진 헬퍼 v{__version__} 미니",
                  style="Head.TLabel").pack(side="left")
        ttk.Button(top, text="펼치기", style="Small.TButton",
                   command=self._exit_mini).pack(side="right")
        ttk.Button(top, text="인식", style="Accent.TButton",
                   command=self._mini_recognize).pack(side="right", padx=4)
        self.mini_pick = ttk.Label(
            self.mini_frame, text="핵심 결과: 아직 없음",
            font=("맑은 고딕", 12, "bold"), wraplength=420)
        self.mini_pick.pack(anchor="w", padx=8)
        self.mini_reason = ttk.Label(
            self.mini_frame, text="인식 버튼을 누르면 화면을 읽어줘.",
            font=("맑은 고딕", 9), foreground=MUTED, wraplength=420)
        self.mini_reason.pack(anchor="w", padx=8, pady=(0, 2))
        self.mini_status = ttk.Label(
            self.mini_frame, text="", font=FONT_SMALL,
            foreground=OK, wraplength=420)
        self.mini_status.pack(anchor="w", padx=8, pady=(0, 8))

    def _update_mini_labels(self, result):
        if not hasattr(self, "mini_pick"):
            return
        pick = result.get("pick") if isinstance(result, dict) else None
        if pick:
            self.mini_pick.configure(text=result.get("headline") or f"{pick.get('name', '')}",
                                     foreground=OK)
            self.mini_reason.configure(text=result.get("summary") or "")
        else:
            self.mini_pick.configure(
                text=(result.get("headline") if isinstance(result, dict) else None)
                or "아는 내용을 못 찾았어 (미확인)", foreground=DANGER)
            self.mini_reason.configure(
                text=(result.get("summary") or result.get("note") or "") if isinstance(result, dict) else "")

    def _enter_mini(self):
        if self.mini_mode:
            return
        self._normal_geometry = self.geometry()
        self.main_frame.pack_forget()
        self.mini_frame.pack(fill="both", expand=True)
        self.mini_mode = True
        self.attributes("-topmost", True)
        self.minsize(360, 120)
        try:
            self.geometry("460x170")
        except tk.TclError:
            pass
        if self._last_result:
            self._update_mini_labels(self._last_result)

    def _exit_mini(self):
        if not self.mini_mode:
            return
        self.mini_frame.pack_forget()
        self.main_frame.pack(fill="both", expand=True)
        self.mini_mode = False
        self.attributes("-topmost", self.topmost_var.get())
        self.minsize(storage.MIN_WINDOW_WIDTH, storage.MIN_WINDOW_HEIGHT)
        if self._normal_geometry:
            try:
                self.geometry(self._normal_geometry)
            except tk.TclError:
                pass

    def _mini_recognize(self):
        try:
            image, source_label = capture.capture_target(
                self._current_target(), self.scrcpy_var.get().strip(),
                allow_adb=bool(self.adb_capture_var.get()),
                window_hwnd=self._current_window_hwnd())
        except (capture.CaptureError, imaging.ImageError, OSError, ValueError) as exc:
            self.mini_status.configure(text=str(exc))
            return
        self._set_capture_image(image, source_label)
        self._run_ocr(mini=True)

    # ---------- scrcpy ----------
    def _browse_scrcpy(self):
        path = filedialog.askopenfilename(
            title="scrcpy.exe 선택",
            filetypes=[("실행 파일", "*.exe"), ("모든 파일", "*.*")],
        )
        if path:
            if not capture.is_scrcpy_path(path):
                messagebox.showwarning(
                    "라스트 오리진 PC 헬퍼",
                    "파일명이 scrcpy.exe인 파일만 지정할 수 있어.\n"
                    "공식 깃허브 Genymobile/scrcpy 에서 받은 scrcpy.exe를 골라줘.")
                return
            self.scrcpy_var.set(path)
            self.save_settings()

    def _run_scrcpy(self):
        path = self.scrcpy_var.get().strip()
        if not capture.is_scrcpy_path(path):
            messagebox.showwarning(
                "라스트 오리진 PC 헬퍼",
                "파일명이 scrcpy.exe인 경로를 먼저 지정해줘.\n"
                "공식 깃허브 Genymobile/scrcpy 에서 받을 수 있어.")
            return
        self.save_settings()
        try:
            popen_kwargs = {"cwd": os.path.dirname(path)}
            if os.name == "nt":
                popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            # 미러링만 한다(--no-control). 창 제목을 고정해야 캡처가 미러링 창을 찾는다.
            subprocess.Popen([path] + capture.scrcpy_args(), **popen_kwargs)
        except OSError as exc:
            messagebox.showerror("라스트 오리진 PC 헬퍼", f"scrcpy 실행 실패: {exc}")


def main():
    capture.set_dpi_awareness()
    try:
        updater.cleanup_stale_update_dirs()
    except Exception:
        pass
    app = LastOriginHelper()
    app.mainloop()


if __name__ == "__main__":
    main()
