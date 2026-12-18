"""パラメータ入力欄（設計書 6・7 章）。ConvertConfig と相互に値をやり取りする。"""
import tkinter as tk
from tkinter import ttk
from typing import List, Tuple

from core.config import (FRAME_RANGE, MIN_LENGTH_RANGE, ONSET_RANGE, PRESETS, TEMPO_RANGE,
                         ConvertConfig, apply_preset, note_choices)
from strings import tr

SCALE_STEP = 0.05


class SettingsPanel(ttk.LabelFrame):
    def __init__(self, master, px, cfg: ConvertConfig, separation_available: bool):
        super().__init__(master, text=tr("settings"), padding=(px(10), px(6), px(10), px(8)))
        self.px = px
        self.sep_available = separation_available
        self._inputs = []      # (widget, 実行中でないときの state)

        self.var_preset = tk.StringVar()
        self.var_onset = tk.DoubleVar()
        self.var_frame = tk.DoubleVar()
        self.var_len = tk.StringVar()
        self.var_tempo = tk.StringVar()
        self.var_min = tk.StringVar()
        self.var_max = tk.StringVar()
        self.var_bends = tk.BooleanVar()
        self.var_sep = tk.BooleanVar()
        self.var_drums = tk.BooleanVar()
        self.var_debug = cfg.log_level == "DEBUG"   # ログレベルはメニュー側で切り替えるため値だけ保持する
        self._build()
        self.set_config(cfg)

    # ------------------------------------------------------------------ 構築
    def _add(self, widget, idle_state="normal"):
        self._inputs.append((widget, idle_state))
        return widget

    def _build(self):
        px = self.px
        self.columnconfigure(1, weight=1)
        pad = dict(pady=(px(3), 0))

        ttk.Label(self, text=tr("preset")).grid(row=0, column=0, sticky="w", **pad)
        self.preset_names = list(PRESETS)
        preset = self._add(ttk.Combobox(self, state="readonly", textvariable=self.var_preset, width=28,
                                        values=[tr("preset_" + k) for k in self.preset_names]), "readonly")
        preset.grid(row=0, column=1, columnspan=2, sticky="w", padx=(px(8), 0), **pad)
        preset.bind("<<ComboboxSelected>>", self._on_preset)

        self.lbl_onset = self._scale_row(1, tr("onset"), self.var_onset, ONSET_RANGE)
        self.lbl_frame = self._scale_row(2, tr("frame"), self.var_frame, FRAME_RANGE)

        row = ttk.Frame(self)
        row.grid(row=3, column=0, columnspan=3, sticky="w", **pad)
        ttk.Label(row, text=tr("min_len")).pack(side="left")
        self._add(ttk.Spinbox(row, width=6, textvariable=self.var_len, increment=10,
                              from_=MIN_LENGTH_RANGE[0], to=MIN_LENGTH_RANGE[1])).pack(side="left", padx=(px(6), px(18)))
        ttk.Label(row, text=tr("tempo")).pack(side="left")
        self._add(ttk.Spinbox(row, width=6, textvariable=self.var_tempo, increment=1,
                              from_=TEMPO_RANGE[0], to=TEMPO_RANGE[1])).pack(side="left", padx=(px(6), 0))

        row = ttk.Frame(self)
        row.grid(row=4, column=0, columnspan=3, sticky="w", **pad)
        self.none_label = tr("note_none")
        values = [self.none_label] + note_choices()
        ttk.Label(row, text=tr("range")).pack(side="left")
        self._add(ttk.Combobox(row, state="readonly", width=8, values=values, textvariable=self.var_min),
                  "readonly").pack(side="left", padx=(px(6), 0))
        ttk.Label(row, text=tr("range_to")).pack(side="left", padx=px(6))
        self._add(ttk.Combobox(row, state="readonly", width=8, values=values, textvariable=self.var_max),
                  "readonly").pack(side="left")

        self._add(ttk.Checkbutton(self, text=tr("multi_bends"), variable=self.var_bends)).grid(
            row=5, column=0, columnspan=3, sticky="w", **pad)

        row = ttk.Frame(self)
        row.grid(row=6, column=0, columnspan=3, sticky="w", **pad)
        self.chk_sep = self._add(ttk.Checkbutton(row, text=tr("use_sep"), variable=self.var_sep,
                                                 command=self._refresh_drums))
        self.chk_sep.pack(side="left")
        self.chk_drums = self._add(ttk.Checkbutton(row, text=tr("exclude_drums"), variable=self.var_drums))
        self.chk_drums.pack(side="left", padx=(px(14), 0))
        if not self.sep_available:
            ttk.Label(self, text=tr("sep_unavailable"), foreground="#808080").grid(
                row=7, column=0, columnspan=3, sticky="w")

    def _scale_row(self, row, text, var, rng):
        px = self.px
        ttk.Label(self, text=text).grid(row=row, column=0, sticky="w", pady=(px(3), 0))
        value_label = ttk.Label(self, width=5)
        scale = self._add(ttk.Scale(self, from_=rng[0], to=rng[1], variable=var, orient="horizontal",
                                    command=lambda v, var=var, lbl=value_label: self._on_scale(var, lbl, v)))
        scale.grid(row=row, column=1, sticky="ew", padx=(px(8), px(8)), pady=(px(3), 0))
        value_label.grid(row=row, column=2, sticky="e", pady=(px(3), 0))
        return value_label

    def _on_scale(self, var, label, raw):
        snapped = round(round(float(raw) / SCALE_STEP) * SCALE_STEP, 2)
        var.set(snapped)
        label.config(text=f"{snapped:.2f}")

    # ------------------------------------------------------------------ 状態
    def _refresh_drums(self):
        usable = self.sep_available and self.var_sep.get()
        self.chk_drums.config(state="normal" if usable else "disabled")

    def lock(self, locked: bool):
        """変換中は設定を変えられないようにする。"""
        for widget, idle_state in self._inputs:
            widget.config(state="disabled" if locked else idle_state)
        if not self.sep_available:
            self.chk_sep.config(state="disabled")
        if not locked:
            self._refresh_drums()
        else:
            self.chk_drums.config(state="disabled")

    def _on_preset(self, event=None):
        labels = [tr("preset_" + k) for k in self.preset_names]
        name = self.preset_names[labels.index(self.var_preset.get())]
        cfg, _ = self.get_config()
        self.set_config(apply_preset(cfg, name), keep_preset_label=True)

    # ------------------------------------------------------------------ ConvertConfig との変換
    def set_config(self, cfg: ConvertConfig, keep_preset_label: bool = False):
        self.var_onset.set(cfg.onset_threshold)
        self.var_frame.set(cfg.frame_threshold)
        self.lbl_onset.config(text=f"{cfg.onset_threshold:.2f}")
        self.lbl_frame.config(text=f"{cfg.frame_threshold:.2f}")
        self.var_len.set(f"{cfg.minimum_note_length:g}")
        self.var_tempo.set(f"{cfg.midi_tempo:g}")
        self.var_min.set(cfg.min_note or self.none_label)
        self.var_max.set(cfg.max_note or self.none_label)
        self.var_bends.set(cfg.multiple_pitch_bends)
        self.var_sep.set(cfg.use_separation and self.sep_available)
        self.var_drums.set(cfg.exclude_drums)
        self.var_debug = cfg.log_level == "DEBUG"
        if not keep_preset_label:
            self.var_preset.set("")
        self._refresh_drums()

    def get_config(self) -> Tuple[ConvertConfig, List[str]]:
        """入力欄から設定を作る。(設定, 不正な項目名のリスト)。不正な項目は初期値で埋める。"""
        cfg = ConvertConfig(log_level="DEBUG" if self.var_debug else "INFO")
        bad = []

        def number(var, name):
            try:
                return float(var.get())
            except ValueError:
                bad.append(name)
                return getattr(cfg, name)

        cfg.onset_threshold = float(self.var_onset.get())
        cfg.frame_threshold = float(self.var_frame.get())
        cfg.minimum_note_length = number(self.var_len, "minimum_note_length")
        cfg.midi_tempo = number(self.var_tempo, "midi_tempo")
        cfg.min_note = None if self.var_min.get() in ("", self.none_label) else self.var_min.get()
        cfg.max_note = None if self.var_max.get() in ("", self.none_label) else self.var_max.get()
        cfg.multiple_pitch_bends = self.var_bends.get()
        cfg.use_separation = self.var_sep.get()
        cfg.exclude_drums = self.var_drums.get()
        for name in cfg.validate():
            if name not in bad:
                bad.append(name)
        return cfg, bad
