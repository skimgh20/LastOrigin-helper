"""라스트 오리진 PC 헬퍼 화면 (tkinter).

정보 조회만 돕는다. 게임 조작·자동 입력 기능은 없다.
캡처는 PC 게임 창(Last Origin) / scrcpy 미러링 창(읽기 전용 --no-control) / 전체 화면 /
ADB 화면 읽기(exec-out screencap -p)만 쓴다.
"""

import datetime
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import (__version__, advisor, capture, data, imaging, matching, ocr,
               search, storage)

FONT = ("맑은 고딕", 10)
FONT_BOLD = ("맑은 고딕", 10, "bold")
FONT_BIG = ("맑은 고딕", 15, "bold")
FONT_SMALL = ("맑은 고딕", 8)

TARGET_ORDER = [capture.TARGET_GAME, capture.TARGET_SCRCPY, capture.TARGET_FULL]
TARGET_LABEL_TO_CODE = {capture.TARGET_LABELS[t]: t for t in TARGET_ORDER}
TARGET_LABEL_LIST = [capture.TARGET_LABELS[t] for t in TARGET_ORDER]

RARITY_FILTERS = list(data.RARITY_FILTERS)
UNIT_TYPE_FILTERS = ["전체"] + data.UNIT_TYPES
ROLE_FILTERS = ["전체"] + data.UNIT_ROLES
KIND_FILTERS = list(search.KINDS)

MFG_SECTIONS = ["일반 제조", "특수 제조", "장비 제조"]
MFG_SECTION_KEYS = {"일반 제조": "normal", "특수 제조": "special", "장비 제조": "equipment"}

AUTO_SPEED_FILTERS = ["전체", "x3", "x5"]
AUTO_MATERIAL_CHOICES = ["전체"] + [data.AUTO_MATERIAL_LABELS[k] for k in data.AUTO_MATERIAL_KEYS[1:]]
AUTO_MATERIAL_LABEL_TO_KEY = {data.AUTO_MATERIAL_LABELS[k]: k for k in data.AUTO_MATERIAL_KEYS[1:]}
AUTO_MATERIAL_LABEL_TO_KEY["전체"] = ""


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
        raw = storage.load_json(self.settings_file, {})
        self.settings = storage.normalize_settings(raw)
        self.mini_mode = False
        self._last_result = None
        self._normal_geometry = None

        self.target_var = tk.StringVar(
            value=capture.TARGET_LABELS[self.settings["target"]])
        self.adb_capture_var = tk.BooleanVar(value=self.settings["adb_capture"])
        self.topmost_var = tk.BooleanVar(value=self.settings["topmost"])
        self.scrcpy_var = tk.StringVar(value=self.settings.get("scrcpy_path", ""))
        self.auto_speed_var = tk.StringVar(value=self.settings.get("auto_speed", "x3"))
        self.auto_material_var = tk.StringVar(
            value="전체" if not self.settings.get("auto_material") else
            data.AUTO_MATERIAL_LABELS.get(self.settings["auto_material"], "전체"))

        try:
            self.geometry(self.settings.get("geometry") or storage.DEFAULT_GEOMETRY)
        except tk.TclError:
            self.geometry(storage.DEFAULT_GEOMETRY)
        self.minsize(storage.MIN_WINDOW_WIDTH, storage.MIN_WINDOW_HEIGHT)
        self.attributes("-topmost", self.topmost_var.get())

        self.main_frame = ttk.Frame(self)
        self.main_frame.pack(fill="both", expand=True)
        self._build_top_bar()
        notebook = ttk.Notebook(self.main_frame)
        notebook.pack(fill="both", expand=True, padx=6, pady=6)
        self.notebook = notebook
        self._build_capture_tab(notebook)
        self._build_search_tab(notebook)
        self._build_manufacturing_tab(notebook)
        self._build_auto_tab(notebook)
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

    # ---------- 공통 ----------
    def _build_top_bar(self):
        bar = ttk.Frame(self.main_frame)
        bar.pack(fill="x", padx=6, pady=(6, 0))
        ttk.Label(bar, text=f"라스트 오리진 PC 헬퍼 v{__version__}", font=FONT_BOLD).pack(side="left")
        ttk.Label(
            bar,
            text=f"{data.DATA_DATE_LABEL} · 읽기 전용(조작 없음)",
            font=FONT_SMALL, foreground="#666666",
        ).pack(side="left", padx=8)
        ttk.Checkbutton(
            bar, text="항상 위", variable=self.topmost_var,
            command=self._apply_topmost,
        ).pack(side="right")

    def _apply_topmost(self):
        if not self.mini_mode:
            self.attributes("-topmost", self.topmost_var.get())
        self.save_settings()

    def save_settings(self):
        try:
            tab_index = int(self.notebook.index("now")) if hasattr(self, "notebook") else 0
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
        return TARGET_LABEL_TO_CODE.get(self.target_var.get(), capture.TARGET_GAME)

    def _fill_text(self, widget, lines):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        for line in lines:
            widget.insert("end", str(line) + "\n")
        widget.configure(state="disabled")

    # ---------- 탭 1: 인식 ----------
    def _build_capture_tab(self, notebook):
        frame = ttk.Frame(notebook)
        notebook.add(frame, text="📷 인식")
        self.capture_tab = frame
        self.capture_image = None
        self.capture_scale = 1.0
        self.capture_region = None
        self._drag_start = None
        self._preview_photo = None

        ttk.Label(
            frame,
            text="PC 게임 창·scrcpy 미러링 창·전체 화면을 캡처해 전투원·장비 이름이나 제조 시간(HH:MM)을 찾아줘. "
                 "조작은 안 해, 읽기만 해.",
            font=FONT, wraplength=610,
        ).pack(anchor="w", padx=8, pady=(6, 2))
        engines = ocr.available_engines()
        engine_text = ("OCR: " + ", ".join(engines) if engines
                       else "OCR: 쓸 수 있는 엔진 없음 — 수동 입력으로 찾아줘")
        ttk.Label(
            frame,
            text=engine_text + " · 인식 정확도는 실제 게임 화면으로 맞춰야 해 (아직 미검수)",
            font=FONT_SMALL, foreground="#666666", wraplength=610,
        ).pack(anchor="w", padx=8)

        target_row = ttk.Frame(frame)
        target_row.pack(fill="x", padx=8, pady=(4, 0))
        ttk.Label(target_row, text="캡처 대상:", font=FONT).pack(side="left")
        self.target_box = ttk.Combobox(
            target_row, textvariable=self.target_var, values=TARGET_LABEL_LIST,
            state="readonly", width=28)
        self.target_box.pack(side="left", padx=4)
        self.target_box.bind("<<ComboboxSelected>>", lambda _e: self.save_settings())
        self.scrcpy_entry = ttk.Entry(target_row, textvariable=self.scrcpy_var, width=16)
        self.scrcpy_entry.pack(side="left", padx=(8, 2))
        ttk.Button(target_row, text="scrcpy 찾기", command=self._browse_scrcpy).pack(side="left")
        ttk.Button(target_row, text="미러링 실행", command=self._run_scrcpy).pack(side="left", padx=2)

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", padx=8, pady=6)
        ttk.Button(buttons, text="캡처", command=self._capture).pack(side="left", padx=2)
        ttk.Button(buttons, text="이미지 열기", command=self._open_image).pack(side="left", padx=2)
        ttk.Button(buttons, text="캡처 저장", command=self._save_capture).pack(side="left", padx=2)
        ttk.Button(buttons, text="영역 초기화", command=self._clear_region).pack(side="left", padx=2)
        ttk.Button(buttons, text="미니 모드", command=self._enter_mini).pack(side="right", padx=2)

        self.capture_status = ttk.Label(frame, text="아직 캡처한 화면이 없어.",
                                        font=FONT, wraplength=610)
        self.capture_status.pack(anchor="w", padx=8)

        self.preview_canvas = tk.Canvas(frame, height=200, bg="#222222", highlightthickness=1)
        self.preview_canvas.pack(fill="x", padx=8, pady=6)
        self.preview_canvas.bind("<ButtonPress-1>", self._drag_begin)
        self.preview_canvas.bind("<B1-Motion>", self._drag_move)
        self.preview_canvas.bind("<ButtonRelease-1>", self._drag_end)
        ttk.Label(
            frame, text="미리보기에서 드래그하면 인식 영역을 좁힐 수 있어. 그냥 두면 전체를 읽어. "
                        "작은 창은 OCR 전에 자동으로 2배 이상 부드럽게 확대해.",
            font=FONT_SMALL, foreground="#666666", wraplength=610,
        ).pack(anchor="w", padx=8)

        opts_row = ttk.Frame(frame)
        opts_row.pack(fill="x", padx=8, pady=(2, 2))
        ttk.Checkbutton(
            opts_row, text="최소화 시 ADB 직접 캡처", variable=self.adb_capture_var,
            command=self.save_settings,
        ).pack(side="left")
        ttk.Label(opts_row, text="(scrcpy 미러링 창 전용 · ADB는 화면 읽기만 해)",
                  font=FONT_SMALL, foreground="#666666").pack(side="left", padx=4)

        row = ttk.Frame(frame)
        row.pack(fill="x", padx=8, pady=4)
        self.ocr_button = ttk.Button(row, text="인식해서 정보 찾기", command=self._run_ocr)
        self.ocr_button.pack(side="left", padx=2)

        manual = ttk.LabelFrame(frame, text="수동 입력 (OCR이 안 될 때 · 화면 문구를 그대로)")
        manual.pack(fill="x", padx=8, pady=2)
        manual_row = ttk.Frame(manual)
        manual_row.pack(fill="x", padx=6, pady=4)
        self.manual_var = tk.StringVar()
        entry = ttk.Entry(manual_row, textvariable=self.manual_var)
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Return>", lambda _e: self._manual_rank())
        ttk.Button(manual_row, text="찾기", command=self._manual_rank).pack(side="left", padx=4)

        self.pick_label = ttk.Label(frame, text="", font=FONT_BIG, wraplength=610)
        self.pick_label.pack(anchor="w", padx=8, pady=(6, 2))
        self.capture_result = tk.Text(frame, font=FONT, wrap="word", height=10, padx=8, pady=6)
        self.capture_result.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._fill_text(self.capture_result, [
            "사용법:",
            "1. 캡처 대상 고르기 — 'PC 게임 창 (Last Origin)' 또는 'scrcpy 미러링 창 (폰)'",
            "2. 전투원/장비 목록·제조 화면에서 '캡처' → '인식해서 정보 찾기'",
            "   scrcpy 창을 최소화했으면 '최소화 시 ADB 직접 캡처'로 폰 원본을 읽어(읽기 전용)",
            "3. 제조 시간(예: 04:30)이 읽히면 그 시간에 나오는 전투원·장비 후보를 전부 보여줘",
            "4. '미니 모드'로 작은 막대만 띄워둘 수 있어 (항상 위)",
        ])

    def _set_capture_image(self, image, source_label):
        self.capture_image = image
        self.capture_region = None
        preview, scale = image.scaled_to_fit(590, 200)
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
                allow_adb=bool(self.adb_capture_var.get()))
        except (capture.CaptureError, imaging.ImageError, OSError, ValueError) as exc:
            self.capture_status.configure(text=str(exc))
            return
        self._set_capture_image(image, source_label)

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
        self.ocr_button.configure(state="disabled")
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
            self.ocr_button.configure(state="normal")
            if not ok:
                self.capture_status.configure(text=payload)
                self.mini_status.configure(text=payload)
                self.pick_label.configure(text="인식 불가 (미확인)", foreground="#cf222e")
                self._fill_text(self.capture_result, [
                    payload, "",
                    "수동 입력 칸에 화면의 전투원·장비 이름이나 제조 시간(HH:MM)을 그대로 적으면 바로 찾아줄게.",
                ])
                return
            note = f" ({engine}{extra_note})"
            self.capture_status.configure(text=f"인식 완료{note}.")
            self.mini_status.configure(text=f"인식 완료{note}.")
            self._show_result(payload, ocr_text=payload)

        threading.Thread(target=work, daemon=True).start()
        self.after(100, poll)

    def _manual_rank(self):
        text = self.manual_var.get().strip()
        if not text:
            self.capture_status.configure(text="화면 문구를 먼저 적어줘.")
            return
        self._show_result(text, ocr_text=None)

    def _show_result(self, text, ocr_text):
        result = advisor.advise(text)
        self._last_result = result
        ok = bool(result.get("pick"))
        if ok:
            self.pick_label.configure(text=result.get("headline", ""), foreground="#1a7f37")
        else:
            self.pick_label.configure(
                text=result.get("headline") or "아는 내용을 못 찾았어 (미확인)",
                foreground="#cf222e")
        self._update_mini_labels(result)
        lines = [result.get("summary", ""), ""]
        lines.extend(result.get("lines", []))
        if ocr_text is not None:
            lines.append("")
            lines.append("[인식 원문]")
            lines.append(ocr_text if ocr_text else "(아무 글자도 못 읽었어)")
            lines.append("")
            lines.append("원문이 실제 화면과 다르면 영역을 좁혀 다시 인식하거나, "
                         "캡처를 저장해서 보내줘.")
        self._fill_text(self.capture_result, lines)

    # ---------- 탭 2: 도감 ----------
    def _build_search_tab(self, notebook):
        frame = ttk.Frame(notebook)
        notebook.add(frame, text="🔎 도감")
        self.search_tab = frame

        query_row = ttk.Frame(frame)
        query_row.pack(fill="x", padx=8, pady=(8, 2))
        ttk.Label(query_row, text="검색:", font=FONT).pack(side="left")
        self.query_var = tk.StringVar()
        entry = ttk.Entry(query_row, textvariable=self.query_var)
        entry.pack(side="left", fill="x", expand=True, padx=4)
        entry.bind("<KeyRelease>", lambda _e: self.run_search())
        ttk.Button(query_row, text="검색", command=self.run_search).pack(side="left")

        filter_row = ttk.Frame(frame)
        filter_row.pack(fill="x", padx=8, pady=2)
        ttk.Label(filter_row, text="종류:", font=FONT).pack(side="left")
        self.kind_var = tk.StringVar(value=search.KIND_ALL)
        kind_box = ttk.Combobox(filter_row, textvariable=self.kind_var,
                                values=KIND_FILTERS, state="readonly", width=7)
        kind_box.pack(side="left", padx=(2, 6))
        kind_box.bind("<<ComboboxSelected>>", lambda _e: self.run_search())
        ttk.Label(filter_row, text="등급:", font=FONT).pack(side="left")
        self.rarity_filter_var = tk.StringVar(value="전체")
        rarity_box = ttk.Combobox(filter_row, textvariable=self.rarity_filter_var,
                                  values=RARITY_FILTERS, state="readonly", width=5)
        rarity_box.pack(side="left", padx=(2, 6))
        rarity_box.bind("<<ComboboxSelected>>", lambda _e: self.run_search())
        ttk.Label(filter_row, text="유형:", font=FONT).pack(side="left")
        self.type_filter_var = tk.StringVar(value="전체")
        type_box = ttk.Combobox(filter_row, textvariable=self.type_filter_var,
                                values=UNIT_TYPE_FILTERS, state="readonly", width=6)
        type_box.pack(side="left", padx=(2, 6))
        type_box.bind("<<ComboboxSelected>>", lambda _e: self.run_search())
        ttk.Label(filter_row, text="역할:", font=FONT).pack(side="left")
        self.role_filter_var = tk.StringVar(value="전체")
        role_box = ttk.Combobox(filter_row, textvariable=self.role_filter_var,
                                values=ROLE_FILTERS, state="readonly", width=6)
        role_box.pack(side="left", padx=(2, 6))
        role_box.bind("<<ComboboxSelected>>", lambda _e: self.run_search())

        filter_row2 = ttk.Frame(frame)
        filter_row2.pack(fill="x", padx=8, pady=(0, 2))
        ttk.Label(filter_row2, text="제조 시간:", font=FONT).pack(side="left")
        self.time_filter_var = tk.StringVar()
        time_entry = ttk.Entry(filter_row2, textvariable=self.time_filter_var, width=7)
        time_entry.pack(side="left", padx=(2, 8))
        time_entry.bind("<KeyRelease>", lambda _e: self.run_search())
        ttk.Label(filter_row2, text="(예: 01:50)", font=FONT_SMALL,
                  foreground="#666666").pack(side="left")
        ttk.Label(filter_row2, text="  획득처:", font=FONT).pack(side="left")
        self.drop_filter_var = tk.StringVar()
        drop_entry = ttk.Entry(filter_row2, textvariable=self.drop_filter_var)
        drop_entry.pack(side="left", fill="x", expand=True, padx=(2, 4))
        drop_entry.bind("<KeyRelease>", lambda _e: self.run_search())

        self.search_count_label = ttk.Label(frame, text="", font=FONT_SMALL,
                                            foreground="#666666")
        self.search_count_label.pack(anchor="w", padx=8)

        self.search_list = tk.Listbox(frame, height=7, font=FONT, exportselection=False)
        self.search_list.pack(fill="both", expand=True, padx=8, pady=2)
        self.search_list.bind("<<ListboxSelect>>", self._show_search_detail)
        self.search_results = []

        detail = ttk.LabelFrame(frame, text="상세")
        detail.pack(fill="both", expand=True, padx=8, pady=(2, 8))
        self.search_detail = tk.Text(detail, font=FONT, wrap="word", height=13,
                                     padx=8, pady=6)
        self.search_detail.pack(fill="both", expand=True, padx=4, pady=4)
        self._fill_text(self.search_detail, [
            "검색어를 입력하면 전투원·장비를 바로 찾아줘.",
            "예: '라비아타', '02:00', '출력 강화', '빨칩', '중장형', '지고의 저녁 식사'",
        ])

    def run_search(self):
        def val(var):
            v = var.get()
            return "" if v == "전체" else v
        results = search.search_all(
            self.query_var.get(),
            kind=self.kind_var.get(),
            rarity=val(self.rarity_filter_var),
            unit_type=val(self.type_filter_var),
            role=val(self.role_filter_var),
            craft_time=self.time_filter_var.get().strip(),
            drop=self.drop_filter_var.get().strip(),
        )
        self.search_results = results
        self.search_list.delete(0, "end")
        for r in results:
            self.search_list.insert("end", f"[{r['kind']}] {r['name']} — {r['sub']}")
        self.search_count_label.configure(text=f"결과 {len(results)}개")
        if results:
            self.search_list.selection_set(0)
            self._show_search_detail()

    def _show_search_detail(self, _event=None):
        sel = self.search_list.curselection()
        if not sel or sel[0] >= len(self.search_results):
            return
        result = self.search_results[sel[0]]
        lines = search.detail_text(result)
        self._fill_text(self.search_detail, lines)

    # ---------- 탭 3: 제조식 ----------
    def _build_manufacturing_tab(self, notebook):
        frame = ttk.Frame(notebook)
        notebook.add(frame, text="🏭 제조식")
        self.mfg_tab = frame

        top = ttk.Frame(frame)
        top.pack(fill="x", padx=8, pady=(8, 2))
        ttk.Label(top, text="섹션:", font=FONT).pack(side="left")
        self.mfg_section_var = tk.StringVar(value=MFG_SECTIONS[0])
        box = ttk.Combobox(top, textvariable=self.mfg_section_var, values=MFG_SECTIONS,
                           state="readonly", width=12)
        box.pack(side="left", padx=4)
        box.bind("<<ComboboxSelected>>", lambda _e: self.show_manufacturing())
        ttk.Label(top, text="자원 순서: 부품 / 영양 / 전력", font=FONT_BOLD).pack(side="left", padx=12)

        self.mfg_text = tk.Text(frame, font=FONT, wrap="word", height=20, padx=8, pady=6)
        self.mfg_text.pack(fill="both", expand=True, padx=8, pady=(2, 8))

    def show_manufacturing(self):
        section = MFG_SECTION_KEYS.get(self.mfg_section_var.get(), "normal")
        mfg = data.MANUFACTURING
        sec = mfg.get(section) or {}
        lines = ["⚠ " + (mfg.get("disclaimer") or ""), ""]
        lines.append(f"■ {sec.get('title', '')}")
        if sec.get("min_per_slot") is not None:
            lines.append(f"  자원 한 칸 범위: {sec['min_per_slot']} ~ {sec['max_per_slot']}")
        lines.append(f"  표기: 부품 / 영양 / 전력")
        lines.append("")
        lines.append("[제조식]")
        for r in sec.get("recipes") or []:
            nutrition = r.get("nutrition", 0)
            if r.get("nutrient_split"):
                nut_text = "/".join(str(x) for x in r["nutrient_split"]) + f" (합 {nutrition})"
            else:
                nut_text = str(nutrition)
            module = f" · 고급 모듈 {r['module']}개" if r.get("module") else ""
            target = f" · 목표: {r['target']}" if r.get("target") else ""
            lines.append(f"  · {r.get('name', '')}: {r.get('parts', 0)} / {nut_text} / {r.get('power', 0)}{module}{target}")
            if r.get("note"):
                lines.append(f"      {r['note']}")
        notes = sec.get("notes") or []
        if notes:
            lines.append("")
            lines.append("[확률·조건 메모]")
            for n in notes:
                lines.append(f"  · {n}")
        if sec.get("max_recipes"):
            mx = sec["max_recipes"]
            lines.append("")
            lines.append("[확률 최대식] " + (mx.get("note") or ""))
            lines.append("  " + mx.get("source_url", ""))
            lines.append("  유형     역할   부품 / 영양 / 전력")
            for row in mx.get("rows") or []:
                lines.append(f"  {row['type']} {row['role']}  {row['parts']} / {row['nutrition']} / {row['power']}")
        if section == "equipment":
            lines.append("")
            lines.append("[장비 제조 참고]")
            lines.append("  · 칩·OS·보조장비는 각 장비의 '제조 시간'이 따로 있고(00:05~), 제조식은 확률 저격식이다.")
            lines.append("  · 도감 탭에서 제조 시간이나 '획득처'로 찾아볼 수 있어.")
        lines.append("")
        lines.append("[출처]")
        for src in mfg.get("sources") or []:
            lines.append(f"  · {src.get('name', '')} — {src.get('url', '')}")
            if src.get("note"):
                lines.append(f"      {src['note']}")
        self._fill_text(self.mfg_text, lines)

    # ---------- 탭 4: 자율전투 ----------
    def _build_auto_tab(self, notebook):
        frame = ttk.Frame(notebook)
        notebook.add(frame, text="⚡ 자율전투")
        self.auto_tab = frame

        top = ttk.Frame(frame)
        top.pack(fill="x", padx=8, pady=(8, 2))
        ttk.Label(top, text="내 배속:", font=FONT).pack(side="left")
        speed_box = ttk.Combobox(top, textvariable=self.auto_speed_var, values=AUTO_SPEED_FILTERS,
                                 state="readonly", width=6)
        speed_box.pack(side="left", padx=(2, 10))
        speed_box.bind("<<ComboboxSelected>>", lambda _e: self._on_auto_change())
        ttk.Label(top, text="필요한 재료:", font=FONT).pack(side="left")
        mat_box = ttk.Combobox(top, textvariable=self.auto_material_var,
                               values=AUTO_MATERIAL_CHOICES, state="readonly", width=24)
        mat_box.pack(side="left", padx=4)
        mat_box.bind("<<ComboboxSelected>>", lambda _e: self._on_auto_change())
        ttk.Button(top, text="새로고침", command=self.refresh_auto).pack(side="left", padx=6)

        ttk.Label(
            frame,
            text="2025 자율 전투 가이드(아카라이브)와 2026-12 뉴비공략에서 확인된 스테이지·배속 메모야. "
                 "지수는 100이 시간당 기준 수급량인 상대 지표고, 패치로 달라졌을 수 있어.",
            font=FONT_SMALL, foreground="#666666", wraplength=610,
        ).pack(anchor="w", padx=8)

        self.auto_text = tk.Text(frame, font=FONT, wrap="word", height=22, padx=8, pady=6)
        self.auto_text.pack(fill="both", expand=True, padx=8, pady=(2, 8))

    def _on_auto_change(self):
        self.save_settings()
        self.refresh_auto()

    def refresh_auto(self):
        auto = data.AUTONOMOUS
        speed = self.auto_speed_var.get()
        mat_key = AUTO_MATERIAL_LABEL_TO_KEY.get(self.auto_material_var.get(), "")
        mat_label = data.AUTO_MATERIAL_LABELS.get(mat_key, "전체")
        lines = []
        lines.append(f"■ 내 설정: 배속 {speed} · 재료 {mat_label}")
        lines.append("")

        lines.append("[배속별 베이스]")
        for sp in ("x3", "x5"):
            mark = " ← 내 배속" if sp == speed else ""
            lines.append(f"  {sp}: {' + '.join(auto.get('base_by_speed', {}).get(sp, []))}{mark}")
        lines.append("  " + (auto.get("base_note") or ""))
        lines.append("  ※ " + (auto.get("veronica_note") or ""))
        lines.append("")

        rows = auto.get("stage_index_rows") or []
        if mat_key == "jeoljak":
            jj = auto.get("jeoljak") or {}
            lines.append("■ 쫄작 경험치 메모")
            for s in jj.get("summary") or []:
                lines.append("  · " + s)
            lines.append("  스테이지: " + ", ".join(jj.get("stages") or []))
            lines.append("  " + (jj.get("newbie_route") or ""))
            lines.append("  " + (jj.get("note") or ""))
        elif mat_key:
            # 선택한 재료의 지수가 높은 순
            ranked = []
            for row in rows:
                idx = row.get("index") or {}
                if mat_key in idx and idx[mat_key] is not None:
                    ranked.append((idx[mat_key], row))
            ranked.sort(key=lambda pair: (-pair[0], pair[1].get("stage", "")))
            lines.append(f"■ '{mat_label}' 효율 순 (지수 100 기준: {data.AUTO_IDX100.get(mat_key, '?')}/시간)")
            lines.append(f"  {'스테이지':<18}{'배속':<6}{'초':<5}{'지수':<6}다른 주요 지수")
            for idx_val, row in ranked:
                idx = row.get("index") or {}
                others = ", ".join(
                    f"{data.AUTO_MATERIAL_LABELS.get(k, k)} {v}"
                    for k, v in idx.items() if k != mat_key and v >= 120
                )
                sec = row.get("seconds")
                lines.append(f"  {row['stage']:<18}{row.get('speed', ''):<6}{str(sec) if sec else '-':<5}{idx_val:<6}{others}")
            if not ranked:
                lines.append("  이 재료 지수가 있는 스테이지가 데이터에 없어 (미확인).")
        else:
            lines.append("■ 전체 스테이지 지수 (부영전 평균 / 회로 / 빨칩 / 파칩 / 일반 부품·모듈 / 고급 부품·모듈 / 특수 모듈 / 합금 / 씨앗)")
            lines.append(f"  {'스테이지':<18}{'배속':<6}{'초':<5}지수")
            for row in rows:
                idx = row.get("index") or {}
                pieces = ", ".join(
                    f"{data.AUTO_MATERIAL_LABELS.get(k, k)} {v}" for k, v in idx.items()
                )
                sec = row.get("seconds")
                lines.append(f"  {row['stage']:<18}{row.get('speed', ''):<6}{str(sec) if sec else '-':<5}{pieces}")
        lines.append("")
        lines.append("■ 거지런 조합 예시 (비율은 가이드 원문 그대로)")
        for combo in auto.get("beggar_combos") or []:
            idx = combo.get("index") or {}
            if mat_key and mat_key != "jeoljak":
                if mat_key not in idx:
                    continue
                shown = f"{mat_label} {idx[mat_key]}"
            else:
                shown = ", ".join(f"{data.AUTO_MATERIAL_LABELS.get(k, k)} {v}" for k, v in idx.items())
            lines.append(f"  · {combo.get('combo', '')} ({combo.get('ratio', '')}) — {shown}")
        lines.append("")
        lines.append("※ " + (auto.get("craft_caveat") or ""))
        lines.append("출처: " + (auto.get("source_url") or "") + " · " + (auto.get("newbie_url") or ""))
        lines.append(auto.get("unverified") or "")
        self._fill_text(self.auto_text, lines)

    # ---------- 미니 모드 ----------
    def _build_mini_bar(self):
        self.mini_frame = ttk.Frame(self)
        top = ttk.Frame(self.mini_frame)
        top.pack(fill="x", padx=6, pady=(6, 2))
        ttk.Label(top, text="라스트오리진 헬퍼 미니", font=FONT_BOLD).pack(side="left")
        ttk.Button(top, text="펼치기", command=self._exit_mini).pack(side="right")
        ttk.Button(top, text="인식", command=self._mini_recognize).pack(side="right", padx=4)
        self.mini_pick = ttk.Label(
            self.mini_frame, text="핵심 결과: 아직 없음",
            font=("맑은 고딕", 12, "bold"), wraplength=420)
        self.mini_pick.pack(anchor="w", padx=6)
        self.mini_reason = ttk.Label(
            self.mini_frame, text="인식 버튼을 누르면 화면을 읽어줘.",
            font=("맑은 고딕", 9), foreground="#666666", wraplength=420)
        self.mini_reason.pack(anchor="w", padx=6, pady=(0, 2))
        self.mini_status = ttk.Label(
            self.mini_frame, text="", font=FONT_SMALL,
            foreground="#1a7f37", wraplength=420)
        self.mini_status.pack(anchor="w", padx=6, pady=(0, 6))

    def _update_mini_labels(self, result):
        if not hasattr(self, "mini_pick"):
            return
        pick = result.get("pick") if isinstance(result, dict) else None
        if pick:
            self.mini_pick.configure(text=result.get("headline") or f"{pick.get('name', '')}",
                                     foreground="#1a7f37")
            self.mini_reason.configure(text=result.get("summary") or "")
        else:
            self.mini_pick.configure(
                text=(result.get("headline") if isinstance(result, dict) else None)
                or "아는 내용을 못 찾았어 (미확인)", foreground="#cf222e")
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
        self.minsize(360, 110)
        try:
            self.geometry("460x160")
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
                allow_adb=bool(self.adb_capture_var.get()))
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
    app = LastOriginHelper()
    app.mainloop()


if __name__ == "__main__":
    main()
