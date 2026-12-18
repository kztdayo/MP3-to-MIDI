"""メインウィンドウ（設計書 6 章）。

変換は threading.Thread で実行し、結果は queue 経由でメインスレッドに戻す。
tkinter の更新はメインスレッド（_poll）だけで行い、ワーカーからウィジェットに直接触らない。
"""
import gc
import logging
import os
import queue
import subprocess
import sys
import threading
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from core.config import ConvertConfig, load_config, save_config
from core.pipeline import BatchResult, ConvertPipeline, ConvertResult
from core.separator import Separator
from gui.player import MidiPlayer
from gui.preview import PianoRoll
from gui.settings_panel import SettingsPanel
from i18n import LANGS, ui_scale
from strings import error_text, tr
from utils.appinfo import (AUDIO_EXTENSIONS, AUTHOR, AUTHOR_URL, config_path, default_output_dir, log_dir, resource_path)
from utils.errors import ConvertError
from utils.jsonstore import read_json, update_json
from utils.logger import drain_gui_messages, set_level

log = logging.getLogger("mp3midi.gui")

ERROR_COLOR = "#c00000"
POLL_MS = 80
PLAY_TICK_MS = 50


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(tr("window_title"))
        try:
            self.iconbitmap(resource_path("icon.ico"))
        except tk.TclError:
            pass
        self.scale = ui_scale(self)

        self.cfg: ConvertConfig = load_config()
        self.files = []
        self.out_dir = read_json(config_path()).get("output_dir") or default_output_dir()
        self.results = []                      # 変換済みの ConvertResult（プレビュー用）
        self.busy = False
        self.cancel_event = threading.Event()
        self.run_files = []
        self.msgs: "queue.Queue[tuple]" = queue.Queue()
        self.pipeline = ConvertPipeline()
        self.player = MidiPlayer()
        self.separation_available = Separator.available()

        self.var_lang = tk.StringVar(value=tr.lang)
        self.var_debug = tk.BooleanVar(value=self.cfg.log_level == "DEBUG")
        self.var_out = tk.StringVar(value=self.out_dir)
        self.var_result = tk.StringVar()

        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")

        self.dnd = self._init_dnd()
        self._build()
        self.minsize(self.px(640), self.winfo_reqheight())
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(POLL_MS, self._poll)

    def px(self, value):
        return round(value * self.scale)

    # ------------------------------------------------------------------ ドラッグ&ドロップ
    def _init_dnd(self) -> bool:
        """tkinterdnd2 が使えるときだけ有効にする（任意依存。無くても本体は動く）。"""
        try:
            from tkinterdnd2 import DND_FILES, TkinterDnD
            TkinterDnD.require(self)
            self._dnd_files = DND_FILES   # 実際の登録は _build 内（plain な tk.Tk には register メソッドが無い）
            return True
        except Exception as e:
            log.warning("ドラッグ&ドロップを無効にしました: %s", e)
            return False

    def _on_drop(self, event):
        if self.busy:
            return
        self.add_files(self.tk.splitlist(event.data))
        return event.action

    # ------------------------------------------------------------------ 画面構築
    def _build_menu(self):
        menu = tk.Menu(self)
        lang = tk.Menu(menu, tearoff=False)
        for code, name in LANGS.items():
            lang.add_radiobutton(label=name, value=code, variable=self.var_lang,
                                 command=lambda c=code: self.change_lang(c))
        menu.add_cascade(label=tr("menu_lang"), menu=lang)
        helpm = tk.Menu(menu, tearoff=False)
        helpm.add_command(label=tr("menu_author", name=AUTHOR),
                          command=lambda: webbrowser.open(AUTHOR_URL))
        helpm.add_separator()
        helpm.add_command(label=tr("menu_open_log"), command=lambda: self._open_path(log_dir()))
        helpm.add_checkbutton(label=tr("menu_debug"), variable=self.var_debug, command=self._toggle_debug)
        menu.add_cascade(label=tr("menu_help"), menu=helpm)
        self.config(menu=menu)

    def _build(self):
        px = self.px
        self._build_menu()
        root = ttk.Frame(self, padding=px(12))
        root.pack(fill="both", expand=True)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(9, weight=1)    # ログ欄が余白を吸収する
        if self.dnd:  # ウィンドウ全体を覆うフレームをドロップ先にする（子ウィジェット上でも受け取れる）
            root.drop_target_register(self._dnd_files)
            root.dnd_bind("<<Drop>>", self._on_drop)

        # --- 入力 ---
        ttk.Label(root, text=tr("input_files")).grid(row=0, column=0, sticky="w")
        box = ttk.Frame(root)
        box.grid(row=1, column=0, sticky="ew", pady=(px(3), 0))
        box.columnconfigure(0, weight=1)
        self.listbox = tk.Listbox(box, height=3, selectmode="extended", activestyle="none")
        self.listbox.grid(row=0, column=0, sticky="ew")
        sb = ttk.Scrollbar(box, command=self.listbox.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.listbox.config(yscrollcommand=sb.set)
        self.listbox.bind("<Delete>", lambda e: self.remove_selected())
        if self.dnd:  # 一覧の上へ直接ドロップしても受け取る（ウィンドウ全体は __init__ で登録済み）
            self.listbox.drop_target_register(self._dnd_files)
            self.listbox.dnd_bind("<<Drop>>", self._on_drop)
        btns = ttk.Frame(box)
        btns.grid(row=0, column=2, sticky="n", padx=(px(6), 0))
        self.btn_add = ttk.Button(btns, text=tr("add"), command=self.choose_files)
        self.btn_add.pack(fill="x")
        self.btn_clear = ttk.Button(btns, text=tr("clear"), command=self.clear_files)
        self.btn_clear.pack(fill="x", pady=(px(4), 0))
        if self.dnd:
            ttk.Label(root, text=tr("drop_hint"), foreground="#808080").grid(row=2, column=0, sticky="w")

        # --- 出力 ---
        row = ttk.Frame(root)
        row.grid(row=3, column=0, sticky="ew", pady=(px(8), 0))
        ttk.Label(row, text=tr("output_dir")).pack(side="left")
        ttk.Entry(row, textvariable=self.var_out, state="readonly").pack(
            side="left", fill="x", expand=True, padx=(px(6), 0))
        self.btn_out = ttk.Button(row, text=tr("browse"), command=self.choose_out_dir)
        self.btn_out.pack(side="left", padx=(px(6), 0))

        # --- 設定 ---
        self.settings = SettingsPanel(root, px, self.cfg, self.separation_available)
        self.settings.grid(row=4, column=0, sticky="ew", pady=(px(10), 0))

        # --- 実行 ---
        row = ttk.Frame(root)
        row.grid(row=5, column=0, sticky="ew", pady=(px(10), 0))
        self.go_btn = ttk.Button(row, text=tr("start"), default="active", command=self.start)
        self.go_btn.pack(side="left", ipadx=px(12))
        self.cancel_btn = ttk.Button(row, text=tr("cancel"), command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=(px(8), 0))
        self.bar = ttk.Progressbar(root, maximum=100, mode="determinate")
        self.bar.grid(row=6, column=0, sticky="ew", pady=(px(8), 0))
        self.status = ttk.Label(root, text=tr("status_idle"), justify="left")
        self.status.grid(row=7, column=0, sticky="w", pady=(px(3), 0))

        # --- プレビュー ---
        prev = ttk.LabelFrame(root, text=tr("preview"), padding=px(6))
        prev.grid(row=8, column=0, sticky="ew", pady=(px(8), 0))
        self._build_preview(prev)

        # --- ログ ---
        logbox = ttk.LabelFrame(root, text=tr("log"), padding=px(4))
        logbox.grid(row=9, column=0, sticky="nsew", pady=(px(8), 0))
        logbox.columnconfigure(0, weight=1)
        logbox.rowconfigure(0, weight=1)
        self.logtext = tk.Text(logbox, height=5, wrap="word", state="disabled", font=("Consolas", 9))
        self.logtext.grid(row=0, column=0, sticky="nsew")
        lsb = ttk.Scrollbar(logbox, command=self.logtext.yview)
        lsb.grid(row=0, column=1, sticky="ns")
        self.logtext.config(yscrollcommand=lsb.set)
        self.logtext.tag_config("error", foreground=ERROR_COLOR)

        self._refresh_listbox()
        self._refresh_results_box()
        self._set_busy(self.busy)

    def _build_preview(self, parent):
        px = self.px
        parent.columnconfigure(0, weight=1)
        top = ttk.Frame(parent)
        top.grid(row=0, column=0, sticky="ew")
        self.result_box = ttk.Combobox(top, state="readonly", textvariable=self.var_result, width=40)
        self.result_box.pack(side="left", fill="x", expand=True)
        self.result_box.bind("<<ComboboxSelected>>", self._on_pick_result)
        self.open_btn = ttk.Button(top, text=tr("open_folder"), command=lambda: self._open_path(self.out_dir_used()))
        self.open_btn.pack(side="right")
        self.stop_btn = ttk.Button(top, text=tr("stop"), command=self.stop_play)
        self.stop_btn.pack(side="right", padx=(0, px(6)))
        self.play_btn = ttk.Button(top, text=tr("play"), command=self.play)
        self.play_btn.pack(side="right", padx=(0, px(6)))
        self.roll = PianoRoll(parent, tr("preview_empty"), height=px(110))
        self.roll.grid(row=1, column=0, sticky="ew", pady=(px(6), 0))

    # ------------------------------------------------------------------ 言語・メニュー
    def change_lang(self, code):
        if self.busy or code == tr.lang:
            self.var_lang.set(tr.lang)
            return
        self.stop_play()
        self.cfg, _ = self.settings.get_config()   # 入力途中の設定を保って作り直す
        tr.set(code)
        for w in self.winfo_children():
            w.destroy()
        self.settings = None
        # 古い tk 変数が循環参照のまま残ると、のちに変換スレッドの GC が回収して別スレッドから Tk を呼んでしまう。
        # メインスレッドのいま回収しておく。
        gc.collect()
        self.title(tr("window_title"))
        self._build()

    def _toggle_debug(self):
        self.cfg.log_level = "DEBUG" if self.var_debug.get() else "INFO"
        self.settings.var_debug = self.var_debug.get()
        set_level(self.cfg.log_level)
        log.info("ログレベル: %s", self.cfg.log_level)

    def _open_path(self, path):
        if not path:
            return
        try:
            os.makedirs(path, exist_ok=True)
            if sys.platform.startswith("win"):
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.run(["open", path])
            else:
                subprocess.run(["xdg-open", path])
        except OSError as e:
            log.warning("フォルダを開けませんでした: %s (%s)", path, e)

    # ------------------------------------------------------------------ 入力ファイル
    def add_files(self, paths):
        added, skipped = 0, []
        for p in paths:
            p = os.path.normpath(p)
            if os.path.splitext(p)[1].lower() not in AUDIO_EXTENSIONS:
                skipped.append(os.path.basename(p))
            elif p not in self.files:
                self.files.append(p)
                added += 1
        if skipped:
            log.warning(tr("skipped_unsupported", names=", ".join(skipped)))
        if added:
            self._refresh_listbox()

    def choose_files(self):
        exts = " ".join("*" + e for e in AUDIO_EXTENSIONS)
        start = os.path.dirname(self.files[-1]) if self.files else os.path.expanduser("~")
        paths = filedialog.askopenfilenames(
            title=tr("choose_files_title"), initialdir=start,
            filetypes=[(tr("filetype_audio"), exts), (tr("filetype_all"), "*.*")])
        if paths:
            self.add_files(paths)

    def clear_files(self):
        self.files.clear()
        self._refresh_listbox()

    def remove_selected(self):
        if self.busy:
            return
        for index in reversed(self.listbox.curselection()):
            del self.files[index]
        self._refresh_listbox()

    def _refresh_listbox(self):
        self.listbox.delete(0, tk.END)
        for p in self.files:
            self.listbox.insert(tk.END, p)
        self._refresh_start_state()

    def choose_out_dir(self):
        start = self.out_dir if os.path.isdir(self.out_dir) else os.path.expanduser("~")
        path = filedialog.askdirectory(title=tr("choose_dir_title"), initialdir=start)
        if path:
            self.out_dir = os.path.normpath(path)
            self.var_out.set(self.out_dir)

    def out_dir_used(self):
        """直近の変換で使った出力フォルダ（なければ現在の指定）。"""
        if self.results:
            return os.path.dirname(self.results[-1].output_path)
        return self.out_dir

    # ------------------------------------------------------------------ 状態
    def _refresh_start_state(self):
        """待機: ファイル未選択だと「変換開始」を無効化する（設計書 6 章）。"""
        if self.busy:
            return
        self.go_btn.config(state="normal" if self.files else "disabled")

    def _set_busy(self, busy: bool):
        self.busy = busy
        state = "disabled" if busy else "normal"
        self.settings.lock(busy)
        self.btn_add.config(state=state)
        self.btn_clear.config(state=state)
        self.btn_out.config(state=state)
        self.listbox.config(state=state)
        self.go_btn.config(text=tr("running" if busy else "start"),
                           state="disabled" if busy or not self.files else "normal")
        self.cancel_btn.config(state="normal" if busy else "disabled")
        has_results = bool(self.results)
        self.result_box.config(state="readonly" if has_results else "disabled")
        self.open_btn.config(state="normal" if has_results else "disabled")
        can_play = has_results and self.player.available
        self.play_btn.config(state="normal" if can_play else "disabled")
        self.stop_btn.config(state="normal" if can_play else "disabled")

    def set_status(self, text, color=""):
        self.status.config(text=text, foreground=color)

    # ------------------------------------------------------------------ 変換の開始・中止
    def start(self):
        if self.busy or not self.files:
            if not self.files:
                messagebox.showerror(tr("input_error_title"), tr("no_file_msg"))
            return
        cfg, bad = self.settings.get_config()
        if bad:
            messagebox.showerror(tr("input_error_title"),
                                 tr("invalid_setting_msg", names=", ".join(tr("p_" + b) for b in bad)))
            return
        self.cfg = cfg
        save_config(cfg)
        update_json(config_path(), {"output_dir": self.out_dir})
        set_level(cfg.log_level)

        self.stop_play()
        self.cancel_event = threading.Event()
        self.run_files = list(self.files)
        self.bar["value"] = 0
        self.set_status(tr("stage_load"))
        self._set_busy(True)
        threading.Thread(target=self._worker, args=(self.run_files, cfg, self.out_dir, self.cancel_event),
                         daemon=True).start()

    def cancel(self):
        if self.busy and not self.cancel_event.is_set():
            self.cancel_event.set()
            self.cancel_btn.config(state="disabled")
            self.set_status(tr("cancelling"))
            log.info("キャンセルが要求されました")

    def _worker(self, files, cfg, out_dir, cancel):
        """別スレッド。UI には触れず、結果を self.msgs に積むだけ。"""
        try:
            batch = self.pipeline.run_batch(
                files, cfg, out_dir,
                on_progress=lambda i, n, f, stage: self.msgs.put(("progress", i, n, f, stage)),
                on_item=lambda i, n, item: self.msgs.put(("item", item)),
                cancel=cancel)
            self.msgs.put(("done", batch))
        except ConvertError as e:
            self.msgs.put(("fatal", e))
        except Exception as e:  # 想定外。握りつぶさず、ログに残して画面にも出す
            log.exception("予期しないエラー")
            self.msgs.put(("crash", e))

    # ------------------------------------------------------------------ ワーカーからの通知（メインスレッド）
    def _poll(self):
        for line in drain_gui_messages():
            self._append_log(line)
        try:
            while True:
                self._handle(self.msgs.get_nowait())
        except queue.Empty:
            pass
        self.after(POLL_MS, self._poll)

    def _append_log(self, line):
        tag = "error" if "[ERROR]" in line or "[WARNING]" in line else ()
        self.logtext.config(state="normal")
        self.logtext.insert(tk.END, line + "\n", tag)
        self.logtext.see(tk.END)
        self.logtext.config(state="disabled")

    def _handle(self, msg):
        kind = msg[0]
        if kind == "progress":
            _, index, total, fraction, stage = msg
            self.bar["value"] = (index + fraction) / total * 100
            name = os.path.basename(self.run_files[index]) if index < len(self.run_files) else ""
            self.set_status(f"{tr('status_file', index=index + 1, total=total, name=name)}  "
                            f"{tr(stage)} {fraction * 100:.0f}%")
        elif kind == "item":
            item = msg[1]
            if item.result:
                self.results.append(item.result)
                self._refresh_results_box(select_last=True)
        elif kind == "done":
            self._on_done(msg[1])
        elif kind == "fatal":
            self._on_failed(error_text(msg[1]))
        elif kind == "crash":
            self._on_failed(tr("err_unexpected", message=f"{type(msg[1]).__name__}: {msg[1]}"))

    def _on_done(self, batch: BatchResult):
        ok, ng = len(batch.succeeded), len(batch.failed)
        self._set_busy(False)
        if batch.cancelled:
            self.set_status(tr("status_cancelled"))
        else:
            self.bar["value"] = 100
            self.set_status(tr("status_done", ok=ok, ng=ng), ERROR_COLOR if ng else "")
        if ng:
            lines = [tr("err_line", name=os.path.basename(i.source), message=error_text(i.error))
                     for i in batch.failed]
            messagebox.showerror(tr("error_title"), "\n\n".join(lines))

    def _on_failed(self, message):
        self.bar["value"] = 0
        self._set_busy(False)
        self.set_status(tr("status_failed"), ERROR_COLOR)
        messagebox.showerror(tr("error_title"), message)

    # ------------------------------------------------------------------ プレビュー・再生
    def _refresh_results_box(self, select_last=False):
        names = [os.path.basename(r.output_path) for r in self.results]
        self.result_box.config(values=names)
        if not self.results:
            self.var_result.set("")
            self.roll.set_midi(None)
        elif select_last or self.var_result.get() not in names:
            self.var_result.set(names[-1])
            self.roll.set_midi(self.results[-1].midi)
        else:
            self.roll.set_midi(self._selected_result().midi)

    def _selected_result(self):
        index = self.result_box.current()
        return self.results[index] if 0 <= index < len(self.results) else (self.results[-1] if self.results else None)

    def _on_pick_result(self, event=None):
        self.stop_play()
        result = self._selected_result()
        if result:
            self.roll.set_midi(result.midi)

    def play(self):
        result = self._selected_result()
        if not result:
            return
        if self.player.play(result.output_path):
            self._tick_play()
        else:
            log.warning("再生を開始できませんでした（詳細はログを確認してください）")

    def stop_play(self):
        self.player.stop()
        if hasattr(self, "roll"):
            self.roll.set_cursor(None)

    def _tick_play(self):
        if self.player.is_playing():
            self.roll.set_cursor(self.player.position())
            self.after(PLAY_TICK_MS, self._tick_play)
        else:
            self.stop_play()

    # ------------------------------------------------------------------ 終了
    def _on_close(self):
        if self.busy:
            self.cancel_event.set()
        self.stop_play()
        try:
            cfg, bad = self.settings.get_config()
            if not bad:
                save_config(cfg)
            update_json(config_path(), {"output_dir": self.out_dir})
        except tk.TclError:
            pass
        self.destroy()
