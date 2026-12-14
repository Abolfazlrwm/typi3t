"""Settings window: edit ``client.json`` without touching JSON by hand.

Run it with ``python -m typi3t_client settings`` (or ``typi3t.exe settings``).
The form only writes known fields; everything else in the file (token, port,
timings) is kept as-is. ``config_from_form`` is pure so the conversion can be
tested without a display.
"""

from __future__ import annotations

import os
import sys
import threading
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .capture import CaptureError, default_input_device, list_input_devices, probe_device
from .config import ClientConfig, ConfigError, config_dir, config_path, load_config, save_config
from .replacements import clean_replacements
from .systemaudio import probe_loopback
from . import launcher

BACKENDS = ("shenava", "tinyasr", "fake")
MODES = ("push-to-talk", "toggle")
INJECT_METHODS = ("sendinput", "clipboard")
OVERLAY_STYLES = ("pill", "tk")
SOURCES = ("microphone", "system")
SOURCE_LABELS = {"microphone": "میکروفن", "system": "صدای سیستم (کلاس/جلسهٔ آنلاین)"}
PROFILES = ("normal", "classroom")
PROFILE_LABELS = {"normal": "عادی", "classroom": "کلاس درس / میکروفن دور"}


def _text(value) -> str:
    return "" if value is None else str(value).strip()


def _optional_path(value) -> str | None:
    text = _text(value)
    return text or None


def config_from_form(base: ClientConfig, form: dict) -> ClientConfig:
    """Build a validated config from raw form values (strings and booleans)."""
    try:
        beam = int(_text(form.get("tinyasr_beam")) or "4")
    except ValueError as exc:
        raise ConfigError("tinyasr_beam must be an integer") from exc
    if beam < 0:
        raise ConfigError("tinyasr_beam must be a non-negative integer")

    raw_device = _text(form.get("device"))
    device = None
    if raw_device:
        try:
            device = int(raw_device)
        except ValueError as exc:
            raise ConfigError("device must be an integer index") from exc

    backend = _text(form.get("backend")) or "shenava"
    if backend not in BACKENDS:
        raise ConfigError("unknown backend: %s" % backend)
    mode = _text(form.get("hotkey_mode")) or "push-to-talk"
    if mode not in MODES:
        raise ConfigError("unknown hotkey_mode: %s" % mode)
    inject = _text(form.get("inject_method")) or "sendinput"
    if inject not in INJECT_METHODS:
        raise ConfigError("unknown inject_method: %s" % inject)
    style = _text(form.get("overlay_style")) or "pill"
    if style not in OVERLAY_STYLES:
        raise ConfigError("unknown overlay_style: %s" % style)

    try:
        replacements = clean_replacements(form.get("replacements") or {})
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc

    source = _text(form.get("capture_source")) or "microphone"
    if source not in SOURCES:
        raise ConfigError("unknown capture_source: %s" % source)
    profile = _text(form.get("profile")) or "normal"
    if profile not in PROFILES:
        raise ConfigError("unknown profile: %s" % profile)

    updated = replace(
        base,
        backend=backend,
        model_dir=_optional_path(form.get("model_dir")),
        tinyasr_dir=_optional_path(form.get("tinyasr_dir")),
        tinyasr_beam=beam,
        tinyasr_langs=_text(form.get("tinyasr_langs")) or "fa",
        hotkey=_text(form.get("hotkey")),
        hotkey_mode=mode,
        cancel_on_escape=bool(
            form.get("cancel_on_escape", base.cancel_on_escape)
        ),
        save_history=bool(form.get("save_history", base.save_history)),
        polish=bool(form.get("polish", base.polish)),
        polish_prompt=_text(form.get("polish_prompt", base.polish_prompt)),
        language=_text(form.get("language")) or "fa",
        device=device,
        device_key=_optional_path(form.get("device_key")),
        prefer_wasapi=bool(form.get("prefer_wasapi")),
        capture_source=source,
        profile=profile,
        streaming=bool(form.get("streaming")),
        preview=bool(form.get("preview")),
        inject_method=inject,
        overlay_style=style,
        replacements=replacements,
    )
    try:
        from .hotkey import HotkeyError, parse_hotkey

        parse_hotkey(updated.hotkey)
    except HotkeyError as exc:
        raise ConfigError(str(exc)) from exc
    updated.validate()
    return updated


def guessed_model_dir(base: ClientConfig) -> str:
    if base.model_dir:
        return base.model_dir
    local = os.environ.get("LOCALAPPDATA")
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "models" / "shenava")
    if local:
        candidates.append(
            Path(local) / "Programs" / "typi3t" / "models" / "shenava"
        )
        candidates.append(Path(local) / "typi3t" / "models" / "shenava")
    candidates.append(Path.cwd() / "models" / "shenava")
    for candidate in candidates:
        if launcher.valid_model_dir(candidate):
            return str(candidate)
    return str(candidates[0]) if candidates else ""


def guessed_tinyasr_dir(base: ClientConfig) -> str:
    if base.tinyasr_dir:
        return base.tinyasr_dir
    local = os.environ.get("LOCALAPPDATA")
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "models" / "tinyasr")
    if local:
        candidates.append(
            Path(local) / "Programs" / "typi3t" / "models" / "tinyasr"
        )
        candidates.append(Path(local) / "typi3t" / "models" / "tinyasr")
    candidates.append(Path.cwd() / "models" / "tinyasr")
    for candidate in candidates:
        if launcher.valid_tinyasr_dir(candidate):
            return str(candidate)
    return str(candidates[0]) if candidates else ""


class SettingsWindow:
    def __init__(self, root: tk.Tk, path: Path) -> None:
        self.root = root
        self.path = path
        self.config = load_config(path)
        self._devices = []
        self._device_labels: list[str] = []

        root.title("تنظیمات typi3t")
        root.geometry("700x600")
        root.minsize(620, 520)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        notebook = ttk.Notebook(root)
        notebook.grid(row=0, column=0, sticky="nsew", padx=12, pady=(12, 6))

        self.vars: dict[str, tk.Variable] = {}
        self._build_engine_tab(notebook)
        self._build_dictation_tab(notebook)
        self._build_system_tab(notebook)

        buttons = ttk.Frame(root)
        buttons.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 6))
        buttons.columnconfigure(0, weight=1)

        self.status = tk.StringVar(value="config: %s" % self.path)
        ttk.Label(buttons, textvariable=self.status, foreground="#666").grid(
            row=0, column=0, columnspan=4, sticky="w"
        )
        ttk.Button(buttons, text="ذخیره", command=self.save).grid(row=1, column=1, padx=4, pady=(6, 0))
        ttk.Button(buttons, text="بستن", command=self.root.destroy).grid(
            row=1, column=2, padx=4, pady=(6, 0)
        )

        self.root.bind("<Escape>", lambda _event: self.root.destroy())
        self.root.bind("<Control-s>", lambda _event: self.save())

    # -- widgets ---------------------------------------------------------

    def _var(self, key: str, value) -> tk.Variable:
        var = tk.StringVar(value="" if value is None else str(value))
        self.vars[key] = var
        return var

    def _bool(self, key: str, value: bool) -> tk.BooleanVar:
        var = tk.BooleanVar(value=bool(value))
        self.vars[key] = var
        return var

    def _row(self, frame, row: int, label: str, widget) -> None:
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=4)
        widget.grid(row=row, column=1, columnspan=2, sticky="ew", pady=4)
        frame.columnconfigure(1, weight=1)

    def _build_engine_tab(self, notebook: ttk.Notebook) -> None:
        tab = ttk.Frame(notebook, padding=14)
        notebook.add(tab, text="موتور و مدل")
        config = self.config

        backend = ttk.Combobox(
            tab, values=list(BACKENDS), state="readonly", textvariable=self._var("backend", config.backend)
        )
        self._row(tab, 0, "موتور تشخیص", backend)

        model_row = ttk.Frame(tab)
        model_row.columnconfigure(0, weight=1)
        ttk.Entry(model_row, textvariable=self._var("model_dir", guessed_model_dir(config))).grid(
            row=0, column=0, sticky="ew"
        )
        ttk.Button(model_row, text="انتخاب…", command=lambda: self._browse("model_dir")).grid(
            row=0, column=1, padx=(6, 0)
        )
        self._row(tab, 1, "پوشهٔ مدل Shenava", model_row)

        tinyasr_row = ttk.Frame(tab)
        tinyasr_row.columnconfigure(0, weight=1)
        ttk.Entry(
            tinyasr_row, textvariable=self._var("tinyasr_dir", guessed_tinyasr_dir(config))
        ).grid(row=0, column=0, sticky="ew")
        ttk.Button(tinyasr_row, text="انتخاب…", command=lambda: self._browse("tinyasr_dir")).grid(
            row=0, column=1, padx=(6, 0)
        )
        self._row(tab, 2, "پوشهٔ tinyasr", tinyasr_row)

        beam_row = ttk.Frame(tab)
        ttk.Spinbox(
            beam_row, from_=0, to=16, width=6, textvariable=self._var("tinyasr_beam", config.tinyasr_beam)
        ).pack(side="left")
        ttk.Label(beam_row, text="زبان‌ها:").pack(side="left", padx=(16, 4))
        ttk.Entry(beam_row, width=12, textvariable=self._var("tinyasr_langs", config.tinyasr_langs)).pack(
            side="left"
        )
        self._row(tab, 3, "beam / langs (tinyasr)", beam_row)

        self.engine_hint = tk.StringVar(value="")
        ttk.Label(tab, textvariable=self.engine_hint, foreground="#666", wraplength=560).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(10, 0)
        )
        self._refresh_engine_hint()
        for var in ("backend", "model_dir", "tinyasr_dir"):
            self.vars[var].trace_add("write", lambda *_args: self._refresh_engine_hint())

    def _build_dictation_tab(self, notebook: ttk.Notebook) -> None:
        tab = ttk.Frame(notebook, padding=14)
        notebook.add(tab, text="دیکته و نمایش")
        config = self.config

        self._row(
            tab,
            0,
            "هات‌کی",
            ttk.Entry(tab, textvariable=self._var("hotkey", config.hotkey)),
        )
        self._row(
            tab,
            1,
            "حالت هات‌کی",
            ttk.Combobox(
                tab, values=list(MODES), state="readonly", textvariable=self._var("hotkey_mode", config.hotkey_mode)
            ),
        )
        self._row(
            tab,
            2,
            "زبان",
            ttk.Entry(tab, textvariable=self._var("language", config.language)),
        )
        self._row(
            tab,
            3,
            "تزریق متن",
            ttk.Combobox(
                tab,
                values=list(INJECT_METHODS),
                state="readonly",
                textvariable=self._var("inject_method", config.inject_method),
            ),
        )
        self._row(
            tab,
            4,
            "نمای روی صفحه",
            ttk.Combobox(
                tab,
                values=list(OVERLAY_STYLES),
                state="readonly",
                textvariable=self._var("overlay_style", config.overlay_style),
            ),
        )

        checks = ttk.Frame(tab)
        ttk.Checkbutton(
            checks, text="تایپ حین حرف‌زدن (streaming)", variable=self._bool("streaming", config.streaming)
        ).pack(anchor="w")
        ttk.Checkbutton(
            checks, text="پیش‌نمایش متن زنده", variable=self._bool("preview", config.preview)
        ).pack(anchor="w")
        checks.grid(row=5, column=0, columnspan=3, sticky="w", pady=(10, 0))
        ttk.Label(
            tab,
            text="pill = قرص شیشه‌ای؛ tk = نوار سادهٔ قبلی. اگر pill در دسترس نباشد، خودکار به tk برمی‌گردد.",
            foreground="#666",
            wraplength=560,
        ).grid(row=6, column=0, columnspan=3, sticky="w", pady=(8, 0))

        self._build_rules(tab, 7)

    def _build_rules(self, tab, row: int) -> None:
        """The replacement dictionary: "heard phrase" -> "text to type"."""
        box = ttk.LabelFrame(tab, text="دیکشنری جایگزینی (اختیاری)", padding=10)
        box.grid(row=row, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        box.columnconfigure(2, weight=1)
        box.columnconfigure(4, weight=1)

        self._rules = dict(self.config.replacements)
        self.rules_tree = ttk.Treeview(
            box, columns=("fixed", "heard"), show="headings", height=4
        )
        self.rules_tree.heading("heard", text="عبارت شنیده‌شده", anchor="e")
        self.rules_tree.heading("fixed", text="متن درست", anchor="e")
        self.rules_tree.column("heard", width=260, anchor="e")
        self.rules_tree.column("fixed", width=200, anchor="e")
        self.rules_tree.grid(row=0, column=0, columnspan=5, sticky="ew")
        self.rules_tree.bind("<Double-1>", self._edit_rule)
        self.rules_tree.bind("<Delete>", lambda _event: self._remove_rule())

        self.rule_heard = tk.StringVar()
        self.rule_fixed = tk.StringVar()
        # Grid columns run left to right; place the widgets in reverse so the
        # row reads right to left like the rest of the form.
        ttk.Button(box, text="افزودن", command=self._add_rule).grid(
            row=1, column=0, padx=(0, 8), pady=(8, 0)
        )
        ttk.Label(box, text="متن درست:").grid(row=1, column=1, sticky="w", pady=(8, 0))
        ttk.Entry(box, textvariable=self.rule_fixed).grid(
            row=1, column=2, sticky="ew", padx=(4, 12), pady=(8, 0)
        )
        ttk.Label(box, text="شنیده‌شده:").grid(row=1, column=3, sticky="w", pady=(8, 0))
        ttk.Entry(box, textvariable=self.rule_heard).grid(
            row=1, column=4, sticky="ew", padx=(4, 0), pady=(8, 0)
        )
        ttk.Button(box, text="حذف انتخاب", command=self._remove_rule).grid(
            row=2, column=0, columnspan=2, sticky="w", pady=(6, 0)
        )
        ttk.Label(
            box,
            text="فقط کل عبارت جایگزین می‌شود؛ فاصله و نیم‌فاصله یکی گرفته می‌شوند.",
            foreground="#666",
            wraplength=380,
        ).grid(row=2, column=2, columnspan=3, sticky="e", pady=(6, 0))
        self._refresh_rules()

    def _refresh_rules(self) -> None:
        for item in self.rules_tree.get_children():
            self.rules_tree.delete(item)
        for heard, fixed in self._rules.items():
            self.rules_tree.insert("", "end", iid=heard, values=(fixed, heard))

    def _add_rule(self) -> None:
        heard = self.rule_heard.get().strip()
        fixed = self.rule_fixed.get().strip()
        if not heard:
            messagebox.showwarning("دیکشنری", "عبارت شنیده‌شده خالی است.", parent=self.root)
            return
        try:
            clean_replacements({heard: fixed})
        except ValueError as exc:
            messagebox.showerror("قاعدهٔ نامعتبر", str(exc), parent=self.root)
            return
        self._rules[heard] = fixed
        self._refresh_rules()
        self.rule_heard.set("")
        self.rule_fixed.set("")

    def _remove_rule(self) -> None:
        for item in self.rules_tree.selection():
            self._rules.pop(item, None)
        self._refresh_rules()

    def _edit_rule(self, event) -> None:
        row = self.rules_tree.identify_row(event.y)
        if not row:
            return
        self.rules_tree.selection_set(row)
        fixed = self._rules.pop(row, "")
        self.rule_heard.set(row)
        self.rule_fixed.set(fixed)
        self._refresh_rules()

    def _build_system_tab(self, notebook: ttk.Notebook) -> None:
        tab = ttk.Frame(notebook, padding=14)
        notebook.add(tab, text="میکروفن و سیستم")
        config = self.config

        self.source_combo = ttk.Combobox(
            tab,
            values=[SOURCE_LABELS[value] for value in SOURCES],
            state="readonly",
        )
        self.source_combo.current(SOURCES.index(config.capture_source))
        self.source_combo.bind("<<ComboboxSelected>>", lambda _event: self._sync_source())
        self._row(tab, 0, "منبع صدا", self.source_combo)

        device_row = ttk.Frame(tab)
        device_row.columnconfigure(0, weight=1)
        self.device_combo = ttk.Combobox(device_row, state="readonly")
        self.device_combo.grid(row=0, column=0, sticky="ew")
        self.refresh_button = ttk.Button(
            device_row, text="تازه‌سازی", command=self.refresh_devices
        )
        self.refresh_button.grid(row=0, column=1, padx=(6, 0))
        self.test_button = ttk.Button(
            device_row, text="تست ۱ ثانیه", command=self.test_microphone
        )
        self.test_button.grid(row=0, column=2, padx=(6, 0))
        self._row(tab, 1, "میکروفن", device_row)

        self.mic_status = tk.StringVar(value="")
        ttk.Label(tab, textvariable=self.mic_status, foreground="#666").grid(
            row=2, column=0, columnspan=3, sticky="w"
        )

        ttk.Checkbutton(
            tab,
            text="ترجیح WASAPI برای ورودی صدا",
            variable=self._bool("prefer_wasapi", config.prefer_wasapi),
        ).grid(row=3, column=0, columnspan=3, sticky="w", pady=(10, 0))

        self.profile_combo = ttk.Combobox(
            tab,
            values=[PROFILE_LABELS[value] for value in PROFILES],
            state="readonly",
        )
        self.profile_combo.current(PROFILES.index(config.profile))
        self._row(tab, 4, "پروفایل محیط", self.profile_combo)

        self.autostart = tk.BooleanVar(value=launcher.autostart_path().is_file())
        ttk.Checkbutton(
            tab, text="اجرای خودکار در شروع ویندوز", variable=self.autostart
        ).grid(row=5, column=0, columnspan=3, sticky="w", pady=(10, 0))

        info = ttk.Frame(tab)
        info.grid(row=6, column=0, columnspan=3, sticky="w", pady=(16, 0))
        ttk.Label(info, text="فایل تنظیمات:").pack(side="left")
        ttk.Label(info, text=str(self.path), foreground="#666").pack(side="left", padx=(6, 0))
        ttk.Button(info, text="بازکردن پوشه", command=self.open_folder).pack(side="left", padx=(12, 0))

        ttk.Label(
            tab,
            text=(
                "منبع «صدای سیستم» صدای بلندگوها را ضبط می‌کند (برای کلاس/جلسهٔ آنلاین). "
                "پروفایل «کلاس درس» حسگر گفتار را حساس‌تر و مکث را بلندتر می‌کند."
            ),
            foreground="#666",
            wraplength=560,
        ).grid(row=7, column=0, columnspan=3, sticky="w", pady=(10, 0))

        ttk.Label(
            tab,
            text="تغییرات پس از ذخیره، در اجرای بعدی typi3t اعمال می‌شوند.",
            foreground="#666",
        ).grid(row=8, column=0, columnspan=3, sticky="w", pady=(10, 0))

        self.refresh_devices()
        self._sync_source()

    def selected_source(self) -> str:
        position = self.source_combo.current()
        if 0 <= position < len(SOURCES):
            return SOURCES[position]
        return "microphone"

    def selected_profile(self) -> str:
        position = self.profile_combo.current()
        if 0 <= position < len(PROFILES):
            return PROFILES[position]
        return "normal"

    def _sync_source(self) -> None:
        system = self.selected_source() == "system"
        state = "disabled" if system else "readonly"
        self.device_combo.configure(state=state)
        self.refresh_button.configure(state="disabled" if system else "normal")
        if system:
            self.mic_status.set("صدای بلندگوها ضبط می‌شود؛ برای تست یک صدا پخش کن.")
        elif self.mic_status.get().startswith("صدای بلندگوها"):
            self.mic_status.set("")

    # -- actions ---------------------------------------------------------

    def _browse(self, key: str) -> None:
        current = _text(self.vars[key].get())
        chosen = filedialog.askdirectory(
            initialdir=current if current and Path(current).is_dir() else str(Path.home())
        )
        if chosen:
            self.vars[key].set(chosen)
            self._refresh_engine_hint()

    def _refresh_engine_hint(self) -> None:
        backend = _text(self.vars.get("backend").get()) if "backend" in self.vars else "shenava"
        messages = []
        if backend == "shenava":
            model = _text(self.vars["model_dir"].get())
            ok = launcher.valid_model_dir(Path(model)) if model else False
            messages.append(
                "مدل Shenava %s" % ("سالم است." if ok else "پیدا نشد (model.onnx و tokens.txt لازم است).")
            )
        elif backend == "tinyasr":
            tiny = _text(self.vars["tinyasr_dir"].get())
            ok = launcher.valid_tinyasr_dir(Path(tiny)) if tiny else False
            messages.append(
                "فایل‌های tinyasr %s"
                % ("سالم هستند." if ok else "پیدا نشدند (tinyasr.dll، en-fa.tzf، silero_vad.onnx).")
            )
            messages.append("tinyasr با مجوز GPL-3.0 است؛ فقط برای ارزیابی محلی.")
        else:
            messages.append("backend آزمایشی: بدون مدل و بدون تشخیص واقعی.")
        self.engine_hint.set(" ".join(messages))

    def refresh_devices(self) -> None:
        try:
            devices = list_input_devices()
        except CaptureError as exc:
            self._devices = []
            self._device_labels = ["(میکروفن‌ها در دسترس نیستند)"]
            self.device_combo.configure(values=self._device_labels)
            self.device_combo.set(self._device_labels[0])
            self.mic_status.set(str(exc))
            return

        try:
            default = default_input_device()
            default_index = default.index if default is not None else None
        except CaptureError:
            default_index = None

        labels = ["خودکار (پیش‌فرض ویندوز)"]
        for device in devices:
            marker = " — پیش‌فرض" if device.index == default_index else ""
            labels.append(
                "[%d] %s%s (%s)" % (device.index, device.name, marker, device.host_api or "?")
            )
        self._devices = devices
        self._device_labels = labels
        self.device_combo.configure(values=labels)

        selected = 0
        if self.config.device_key:
            for position, device in enumerate(devices, start=1):
                if device.key == self.config.device_key:
                    selected = position
                    break
        elif self.config.device is not None:
            for position, device in enumerate(devices, start=1):
                if device.index == self.config.device:
                    selected = position
                    break
        self.device_combo.current(selected)

    def test_microphone(self) -> None:
        if self.selected_source() == "system":
            self.mic_status.set("در حال تست صدای سیستم… (۱ ثانیه صدا پخش کن)")

            def system_worker() -> None:
                try:
                    level = probe_loopback(seconds=1.0)
                    text = "اوج صدای سیستم: %.3f — %s" % (
                        level,
                        "خوب" if level >= 0.05 else "ساکت بود (چیزی پخش نشده یا خروجی قطع است)",
                    )
                except CaptureError as exc:
                    text = "خطا: %s" % exc
                self.root.after(0, lambda: self.mic_status.set(text))

            threading.Thread(target=system_worker, daemon=True).start()
            return

        index = self.selected_device_index()
        if index is None:
            device = default_input_device() if self._devices else None
            index = device.index if device is not None else None
        if index is None:
            self.mic_status.set("میکروفنی برای تست پیدا نشد.")
            return

        self.mic_status.set("در حال تست میکروفن… (۱ ثانیه صحبت کن)")

        def worker() -> None:
            try:
                level = probe_device(index, seconds=1.0)
                text = "اوج صدا: %.3f — %s" % (
                    level,
                    "خوب" if level >= 0.05 else "کم (دستگاه/ویندوز را بررسی کن)",
                )
            except CaptureError as exc:
                text = "خطا: %s" % exc
            self.root.after(0, lambda: self.mic_status.set(text))

        threading.Thread(target=worker, daemon=True).start()

    def selected_device_index(self) -> int | None:
        position = self.device_combo.current()
        if position <= 0 or position - 1 >= len(self._devices):
            return None
        return self._devices[position - 1].index

    def selected_device_key(self) -> str | None:
        position = self.device_combo.current()
        if position <= 0 or position - 1 >= len(self._devices):
            return None
        return self._devices[position - 1].key

    def form_values(self) -> dict:
        values = {key: var.get() for key, var in self.vars.items()}
        index = self.selected_device_index()
        values["device"] = "" if index is None else str(index)
        values["device_key"] = self.selected_device_key() or ""
        values["replacements"] = dict(self._rules)
        values["capture_source"] = self.selected_source()
        values["profile"] = self.selected_profile()
        return values

    def save(self) -> None:
        try:
            config = config_from_form(self.config, self.form_values())
        except ConfigError as exc:
            messagebox.showerror("تنظیمات نامعتبر", str(exc), parent=self.root)
            return

        try:
            save_config(config, self.path)
        except (ConfigError, OSError) as exc:
            messagebox.showerror("ذخیره نشد", str(exc), parent=self.root)
            return
        self.config = config

        try:
            if self.autostart.get():
                launcher.enable_autostart()
            else:
                launcher.disable_autostart()
        except OSError as exc:
            messagebox.showwarning("اجرای خودکار", str(exc), parent=self.root)

        self.status.set("ذخیره شد: %s — برای اعمال، typi3t را دوباره اجرا کن." % self.path)

    def open_folder(self) -> None:
        try:
            os.startfile(str(config_dir()))  # noqa: S606 - Windows shell open
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("پوشه باز نشد", str(exc), parent=self.root)


def run_settings(path: str | Path | None = None) -> int:
    """Open the settings window. Returns a process exit code."""
    if os.name != "nt":
        print("error: the settings window is only implemented on Windows")
        return 2
    target = Path(path) if path is not None else config_path()
    try:
        load_config(target)
    except ConfigError as exc:
        print("error: %s" % exc)
        return 2

    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except tk.TclError:
        pass
    SettingsWindow(root, target)
    root.mainloop()
    return 0
