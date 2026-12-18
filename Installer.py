import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import webbrowser
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from tkinter import font as tkfont

from i18n import LANGS, Translator, enable_dpi_awareness, ui_scale
from utils.appinfo import APP_NAME, APP_VERSION

## 1.0.0
EXE_NAME = "MP3toMIDI"
UNINSTALLER_NAME = EXE_NAME + "-uninstaller"
TOTAL_STEPS = 6
NO_WINDOW = 0x08000000
DETACHED = 0x00000008 | 0x00000200
REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\MP3-TO-MIDI"
BASIC_PITCH = "basic-pitch==0.4.0"
MODEL_REL = os.path.join("saved_models", "icassp_2022", "nmp.onnx")

# セットアップ exe に同梱し、インストール時にビルド用の作業フォルダへ展開するもの（make-setup.bat と対応）
SOURCE_FILES = ("main.py", "Uninstall.py", "i18n.py", "strings.py", "icon.ico", "requirements.txt")
SOURCE_DIRS = ("core", "gui", "utils")

STRIP_ENV = ("_MEIPASS2", "PYTHONHOME", "PYTHONPATH",
             "TCL_LIBRARY", "TK_LIBRARY", "TCLLIBPATH", "TIX_LIBRARY")

RUNTIME_HOOK = '''import os, sys
_base = getattr(sys, "_MEIPASS", None)
if _base:
    _tcl = os.path.join(_base, "_tcl_data")
    _tk = os.path.join(_base, "_tk_data")
    if os.path.isfile(os.path.join(_tcl, "init.tcl")):
        os.environ["TCL_LIBRARY"] = _tcl
    if os.path.isdir(_tk):
        os.environ["TK_LIBRARY"] = _tk
'''

TCL_PROBE = (
    "import os, tkinter\n"
    "t = tkinter.Tcl()\n"
    "tcl = os.path.normpath(t.eval('info library'))\n"
    "tk = os.path.normpath(os.path.join(os.path.dirname(tcl), 'tk%s' % tkinter.TkVersion))\n"
    "print(tcl)\n"
    "print(tk)\n"
)

PY_PROBE = "import sys, tkinter; print(sys.version_info[0], sys.version_info[1])"
MODEL_PROBE = "import os, basic_pitch; print(os.path.dirname(basic_pitch.__file__))"

PAGE_KEYS = ["p_agree", "p_options", "p_location", "p_install"]

SIDE_BG = "#1f3a5f"
SIDE_FG = "#ffffff"
SIDE_DIM = "#9fb0c8"
PAGE_BG = "#ffffff"
ERROR_COLOR = "#c00000"

TERMS = {
    "ja": [
        ("■ 1. 個人制作ソフトウェアについて", [
            "MP3-TO-MIDI（MP3 → MIDI 変換ツール）は、個人が制作したソフトウェアです。",
            "本ソフトウェアの使用は、利用者自身の責任で行ってください。",
        ]),
        ("■ 2. 変換に関する注意", [
            "本ソフトウェアは、MP3などの音声ファイルから音符データ（MIDI）を自動で起こすためのツールです。変換はすべてお使いのパソコン上で行われ、音声は外部へ送信されません。",
            "個人利用が前提です。著作権法を守って利用してください。",
            "自分で作った音源や、利用する権利があるコンテンツを対象としています。",
            "第三者が権利を持つ楽曲や、それを変換して得たMIDIを、許可なく複製・配布・公開することは避けてください。",
        ]),
        ("■ 3. 免責事項", [
            "変換結果は耳コピの「下書き」です。正確さを保証するものではなく、手直しを前提としています。",
            "本ソフトウェアの使用によって発生した損害、トラブル、データの損失などについて、制作者は責任を負いません。",
            "本ソフトウェアの正常な動作、継続的な提供を保証するものではありません。",
        ]),
        ("■ 4. 再配布・改変について", [
            "本ソフトウェアの再配布、改変、商用利用については、制作者が別途定める条件に従ってください。",
            "明示的な許可がない場合、制作者の配布物を自分の作品として公開しないでください。",
        ]),
        ("■ 5. 利用について", [
            "本ソフトウェアを使用した時点で、利用者は本注意事項を確認したものとします。",
        ]),
    ],
    "en": [
        ("■ 1. About this personal software", [
            "MP3-TO-MIDI (MP3 to MIDI Converter) is software created by an individual.",
            "Please use this software at your own responsibility.",
        ]),
        ("■ 2. Notes on conversion", [
            "This software is a tool for automatically transcribing audio files such as MP3 into note data (MIDI). All processing is done on your own computer; your audio is not sent anywhere.",
            "It is intended for personal use. Please comply with copyright law.",
            "It is intended for audio you created yourself or content you have the right to use.",
            "Please do not copy, distribute, or publish songs owned by third parties, or MIDI converted from them, without permission.",
        ]),
        ("■ 3. Disclaimer", [
            "The output is a rough draft for transcription. Accuracy is not guaranteed, and manual editing is expected.",
            "The author is not responsible for any damage, trouble, or data loss arising from the use of this software.",
            "There is no guarantee that this software will work correctly or remain available.",
        ]),
        ("■ 4. Redistribution and modification", [
            "Redistribution, modification, and commercial use of this software are subject to the conditions separately set by the author.",
            "Without explicit permission, do not publish the author's distributed files as your own work.",
        ]),
        ("■ 5. Use of this software", [
            "By using this software, you are deemed to have read and accepted these notices.",
        ]),
    ],
}

STRINGS = {
    "ja": {
        "setup_title": "MP3-TO-MIDI セットアップ",
        "p_agree": "同意", "p_options": "オプション",
        "p_location": "インストール先", "p_install": "インストール",
        "terms_title": "利用規約・注意事項",
        "terms_sub": "内容をお読みのうえ、同意する場合は「同意する」を選んで「次へ」を押してください。",
        "opt_title": "オプションの選択",
        "opt_sub": "インストール時の追加設定を選んでください。",
        "opt_shortcut": "デスクトップにショートカットを作成する",
        "opt_launch": "完了したら MP3-TO-MIDI を起動する",
        "loc_title": "インストール先の選択",
        "loc_sub": "MP3-TO-MIDI をインストールするフォルダを選んでください。",
        "loc_note": "インストールではライブラリの取得とビルドを行うため、時間がかかります（インターネット接続が必要です）。",
        "change": "参照...",
        "install_title": "インストール",
        "preparing": "準備しています…",
        "agree": "同意する", "disagree": "同意しない",
        "btn_back": "< 戻る", "btn_next": "次へ >", "btn_cancel": "キャンセル",
        "btn_install": "インストール", "btn_installing": "インストール中…",
        "btn_done": "完了", "btn_retry": "もう一度",
        "quit_title": "セットアップを終了",
        "quit_msg": "MP3-TO-MIDI はまだインストールされていません。\nセットアップを終了しますか？",
        "launch_fail_title": "起動に失敗",
        "launch_fail_msg": "MP3-TO-MIDI を起動できませんでした:\n{err}",
        "closing_title": "インストール中です",
        "closing_msg": "インストールを中止して閉じますか？",
        "choose_dir_title": "インストール先のフォルダを選択",
        "step_fmt": "ステップ {n} / {total}  {text}",
        "s_python": "Python を確認しています",
        "s_pip": "必要なライブラリをインストールしています",
        "s_bp": "採譜モデル（basic-pitch）をインストールしています",
        "s_app": "MP3toMIDI.exe をビルドしています（時間がかかります）",
        "s_unins": "MP3toMIDI-uninstaller.exe をビルドしています",
        "s_copy": "インストールしています",
        "python_not_found": "tkinter 付きの Python 3.10 以上が見つかりません。",
        "tcl_unknown": "（Tcl/Tk の場所を特定できませんでした。PyInstaller の自動検出に任せます）",
        "model_missing": "採譜モデル（nmp.onnx）が見つかりません。basic-pitch のインストールを確認してください。",
        "err_cancelled": "中止しました",
        "err_cmd": "コマンドが失敗しました（終了コード {code}）。ログを確認してください。",
        "err_mkdir": "インストール先を作成できません: {err}\n「戻る」で別の場所（書き込めるフォルダ）を選んでください。",
        "err_noexe": "{name} が作成されませんでした。ログを確認してください。",
        "err_perm": "MP3-TO-MIDI が起動している可能性があります。終了してから、もう一度実行してください。",
        "copied": "コピーしました: {name}",
        "reg_ok": "「設定 > アプリ」に登録しました",
        "reg_fail": "（アプリ一覧への登録に失敗しました: {err}）",
        "sc_ok": "デスクトップにショートカットを作成しました",
        "sc_fail": "（ショートカットの作成に失敗しました: {err}）",
        "done_launch": "インストールが完了しました。「完了」を押すと MP3-TO-MIDI が起動します。",
        "done_close": "インストールが完了しました。「完了」を押して閉じてください。",
        "done_log": "完了: {exe}",
        "fail_status": "失敗しました: {message}",
        "fail_log": "失敗: {message}",
        "py_title": "Python が必要です",
        "py_msg": ("ビルドには Python 3.10 以上が必要です。\n\n"
                   "Python のダウンロードページを開きますか？\n\n"
                   "インストールのときは、次の2点に注意してください。\n"
                   "・「Add python.exe to PATH」にチェックを入れる\n"
                   "・「tcl/tk and IDLE」を外さない"),
    },
    "en": {
        "setup_title": "MP3-TO-MIDI Setup",
        "p_agree": "Agree", "p_options": "Options",
        "p_location": "Location", "p_install": "Install",
        "terms_title": "Terms of Use & Notices",
        "terms_sub": "Please read the following. If you accept, select \"I agree\" and click Next.",
        "opt_title": "Select Options",
        "opt_sub": "Choose additional settings for the installation.",
        "opt_shortcut": "Create a desktop shortcut",
        "opt_launch": "Launch MP3-TO-MIDI when finished",
        "loc_title": "Select Install Location",
        "loc_sub": "Choose the folder where MP3-TO-MIDI will be installed.",
        "loc_note": "Installation downloads libraries and builds the app, so it takes a while (an internet connection is required).",
        "change": "Browse...",
        "install_title": "Install",
        "preparing": "Preparing…",
        "agree": "I agree", "disagree": "I do not agree",
        "btn_back": "< Back", "btn_next": "Next >", "btn_cancel": "Cancel",
        "btn_install": "Install", "btn_installing": "Installing…",
        "btn_done": "Finish", "btn_retry": "Retry",
        "quit_title": "Exit Setup",
        "quit_msg": "MP3-TO-MIDI has not been installed yet.\nExit Setup?",
        "launch_fail_title": "Launch failed",
        "launch_fail_msg": "Could not launch MP3-TO-MIDI:\n{err}",
        "closing_title": "Installation in progress",
        "closing_msg": "Cancel the installation and close?",
        "choose_dir_title": "Select install folder",
        "step_fmt": "Step {n} / {total}  {text}",
        "s_python": "Checking Python",
        "s_pip": "Installing required libraries",
        "s_bp": "Installing the transcription model (basic-pitch)",
        "s_app": "Building MP3toMIDI.exe (this takes a while)",
        "s_unins": "Building MP3toMIDI-uninstaller.exe",
        "s_copy": "Installing",
        "python_not_found": "Python 3.10 or later with tkinter was not found.",
        "tcl_unknown": "(Could not locate Tcl/Tk. Leaving it to PyInstaller's auto-detection.)",
        "model_missing": "The transcription model (nmp.onnx) was not found. Please check the basic-pitch installation.",
        "err_cancelled": "Cancelled",
        "err_cmd": "Command failed (exit code {code}). Please check the log.",
        "err_mkdir": "Cannot create the install folder: {err}\nPress \"Back\" and choose another (writable) location.",
        "err_noexe": "{name} was not created. Please check the log.",
        "err_perm": "MP3-TO-MIDI may be running. Please close it and try again.",
        "copied": "Copied: {name}",
        "reg_ok": "Registered in Settings > Apps",
        "reg_fail": "(Failed to register in the apps list: {err})",
        "sc_ok": "Created a desktop shortcut",
        "sc_fail": "(Failed to create the shortcut: {err})",
        "done_launch": "Installation complete. Click \"Finish\" to launch MP3-TO-MIDI.",
        "done_close": "Installation complete. Click \"Finish\" to close.",
        "done_log": "Done: {exe}",
        "fail_status": "Failed: {message}",
        "fail_log": "Failed: {message}",
        "py_title": "Python is required",
        "py_msg": ("Python 3.10 or later is required to build MP3-TO-MIDI.\n\n"
                   "Open the Python download page?\n\n"
                   "When installing, please note the following:\n"
                   "- Check \"Add python.exe to PATH\"\n"
                   "- Do not uncheck \"tcl/tk and IDLE\""),
    },
}

tr = Translator(STRINGS)


def resource_path(relative: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative)


def clean_env() -> dict:
    env = os.environ.copy()
    for key in list(env):
        if key.startswith("_PYI") or key in STRIP_ENV:
            env.pop(key, None)

    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        target = os.path.normcase(os.path.normpath(meipass))
        parts = [p for p in env.get("PATH", "").split(os.pathsep)
                 if p and os.path.normcase(os.path.normpath(p)) != target]
        env["PATH"] = os.pathsep.join(parts)

    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    return env


def launch_app(exe: str):
    subprocess.Popen([exe], cwd=os.path.dirname(exe), env=clean_env(),
                     creationflags=DETACHED, close_fds=True)

def find_python():
    for cmd in (["py", "-3"], ["python"], ["python3"]):
        try:
            r = subprocess.run(
                cmd + ["-c", PY_PROBE],
                capture_output=True, text=True, env=clean_env(),
                creationflags=NO_WINDOW, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            continue
        parts = r.stdout.split()
        if r.returncode == 0 and len(parts) == 2 and parts[0] == "3" and int(parts[1]) >= 10:
            return cmd
    return None

def find_tcl_dirs(py):
    try:
        r = subprocess.run(py + ["-c", TCL_PROBE], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=clean_env(),
                           creationflags=NO_WINDOW, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0:
        return None
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    if len(lines) < 2:
        return None
    tcl, tk_dir = lines[-2], lines[-1]
    if os.path.isfile(os.path.join(tcl, "init.tcl")) and \
            os.path.isfile(os.path.join(tk_dir, "tk.tcl")):
        return tcl, tk_dir
    return None

def find_model(py):
    """インストール済み basic-pitch の ONNX モデルのパス。無ければ None。"""
    try:
        r = subprocess.run(py + ["-c", MODEL_PROBE], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=clean_env(),
                           creationflags=NO_WINDOW, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
    if r.returncode != 0 or not lines:
        return None
    model = os.path.join(lines[-1], MODEL_REL)
    return model if os.path.isfile(model) else None

def register_uninstall(install_dir: str):
    import winreg
    exe = os.path.join(install_dir, EXE_NAME + ".exe")
    uninstaller = os.path.join(install_dir, UNINSTALLER_NAME + ".exe")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "MP3-TO-MIDI (MP3 → MIDI Converter)")
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, exe)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, install_dir)
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{uninstaller}"')
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)

def create_desktop_shortcut(target: str):
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut("
          f"(Join-Path ([Environment]::GetFolderPath('Desktop')) '{EXE_NAME}.lnk')); "
          "$s.TargetPath=$env:MP3MIDI_TARGET; "
          "$s.WorkingDirectory=(Split-Path $env:MP3MIDI_TARGET); "
          "$s.IconLocation=$env:MP3MIDI_TARGET; $s.Save()")
    env = clean_env()
    env["MP3MIDI_TARGET"] = target
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=env,
                   creationflags=NO_WINDOW, check=True, capture_output=True)

class BuildError(Exception):
    pass

class PythonMissing(BuildError):
    pass

class Installer(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(tr("setup_title"))
        self.scale = ui_scale(self)
        self.geometry(f"{self.px(600)}x{self.px(440)}")
        self.resizable(False, False)
        try:
            self.iconbitmap(resource_path("icon.ico"))
        except tk.TclError:
            pass

        self.events = queue.Queue()
        self.proc = None
        self.work_dir = None
        self.running = False
        self.cancelled = False
        self.done = False
        self.launch_exe = None
        self.page = 0

        self.var_agree = tk.BooleanVar(value=False)
        self.var_shortcut = tk.BooleanVar(value=True)
        self.var_launch = tk.BooleanVar(value=True)
        self.install_dir = os.path.join(
            os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Programs", APP_NAME)

        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        for name in ("TFrame", "TLabel", "TCheckbutton", "TRadiobutton"):
            style.configure("Page." + name, background=PAGE_BG)

        self._build()
        self.show_page(0)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self.poll)

    def px(self, value):
        return round(value * self.scale)

    def _font(self, size_delta=0, weight="normal"):
        base = tkfont.nametofont("TkDefaultFont").actual()
        return (base["family"], abs(base["size"]) + size_delta, weight)

    def _heading(self, parent, title, sub=None):
        ttk.Label(parent, text=title, style="Page.TLabel",
                  font=self._font(3, "bold")).pack(anchor="w")
        if sub:
            ttk.Label(parent, text=sub, style="Page.TLabel", wraplength=self.px(420),
                      justify="left").pack(anchor="w", pady=(self.px(4), 0))

    def _check(self, parent, text, var):
        cb = ttk.Checkbutton(parent, text=text, variable=var, style="Page.TCheckbutton")
        cb.pack(anchor="w", pady=self.px(3))
        return cb

    def _build(self):
        px = self.px

        nav = ttk.Frame(self, padding=(px(12), px(10)))
        nav.pack(side="bottom", fill="x")
        self.cancel_btn = ttk.Button(nav, text=tr("btn_cancel"), command=self.on_cancel)
        self.cancel_btn.pack(side="right")
        self.next_btn = ttk.Button(nav, command=self.go_next)
        self.next_btn.pack(side="right", padx=(0, px(10)))
        self.back_btn = ttk.Button(nav, text=tr("btn_back"), command=self.go_back)
        self.back_btn.pack(side="right")
        self.lang_box = ttk.Combobox(nav, state="readonly", width=10, values=list(LANGS.values()))
        self.lang_box.current(list(LANGS).index(tr.lang))
        self.lang_box.bind("<<ComboboxSelected>>",
                           lambda e: self.change_lang(list(LANGS)[self.lang_box.current()]))

        ttk.Separator(self).pack(side="bottom", fill="x")

        side = tk.Frame(self, bg=SIDE_BG, width=px(140))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Label(side, text=APP_NAME, font=self._font(4, "bold"), bg=SIDE_BG,
                 fg=SIDE_FG).pack(anchor="w", padx=px(14), pady=(px(16), px(20)))
        self.step_labels = []
        for key in PAGE_KEYS:
            lbl = tk.Label(side, text=tr(key), bg=SIDE_BG, anchor="w")
            lbl.pack(fill="x", padx=px(14), pady=px(3))
            self.step_labels.append(lbl)

        self.body = ttk.Frame(self, style="Page.TFrame", padding=(px(18), px(16)))
        self.body.pack(side="left", fill="both", expand=True)

        self.pages = [
            self._page_terms(),
            self._page_options(),
            self._page_location(),
            self._page_install(),
        ]

    def change_lang(self, code):
        if self.running or self.page == 3 or code == tr.lang:
            return
        tr.set(code)
        page = self.page
        for w in self.winfo_children():
            w.destroy()
        self.title(tr("setup_title"))
        self._build()
        self.show_page(page)

    def _text_box(self, parent, **options):
        box = tk.Frame(parent, highlightthickness=1, highlightbackground="#a0a0a0",
                       highlightcolor="#a0a0a0", bg=PAGE_BG)
        sb = ttk.Scrollbar(box, orient="vertical")
        sb.pack(side="right", fill="y")
        txt = tk.Text(box, bg=PAGE_BG, relief="flat", bd=0, highlightthickness=0,
                      width=1, height=1, padx=self.px(8), pady=self.px(6),
                      yscrollcommand=sb.set, **options)
        txt.pack(side="left", fill="both", expand=True)
        sb.config(command=txt.yview)
        return box, txt

    def _page_terms(self):
        f = ttk.Frame(self.body, style="Page.TFrame")
        self._heading(f, tr("terms_title"), tr("terms_sub"))

        choice = ttk.Frame(f, style="Page.TFrame")
        choice.pack(side="bottom", fill="x", pady=(self.px(8), 0))
        for value, key in ((True, "agree"), (False, "disagree")):
            ttk.Radiobutton(choice, text=tr(key), value=value, variable=self.var_agree,
                            style="Page.TRadiobutton", command=self.update_nav).pack(anchor="w")

        box, txt = self._text_box(f, font=self._font(), wrap="word", spacing3=3, cursor="arrow")
        box.pack(fill="both", expand=True, pady=(self.px(10), 0))
        txt.tag_configure("h", font=self._font(0, "bold"), spacing1=8, spacing3=4)
        for heading, lines in TERMS[tr.lang]:
            txt.insert("end", heading + "\n", "h")
            for line in lines:
                txt.insert("end", line + "\n")
        txt.config(state="disabled")
        return f

    def _page_options(self):
        f = ttk.Frame(self.body, style="Page.TFrame")
        self._heading(f, tr("opt_title"), tr("opt_sub"))
        opts = ttk.Frame(f, style="Page.TFrame")
        opts.pack(fill="x", pady=(self.px(16), 0))
        self.chk_shortcut = self._check(opts, tr("opt_shortcut"), self.var_shortcut)
        self.chk_launch = self._check(opts, tr("opt_launch"), self.var_launch)
        return f

    def _page_location(self):
        f = ttk.Frame(self.body, style="Page.TFrame")
        self._heading(f, tr("loc_title"), tr("loc_sub"))
        row = ttk.Frame(f, style="Page.TFrame")
        row.pack(fill="x", pady=(self.px(16), 0))
        self.var_path = tk.StringVar(value=self.install_dir)
        ttk.Entry(row, textvariable=self.var_path, state="readonly").pack(
            side="left", fill="x", expand=True)
        self.change_btn = ttk.Button(row, text=tr("change"), command=self.choose_dir)
        self.change_btn.pack(side="left", padx=(self.px(6), 0))
        ttk.Label(f, text=tr("loc_note"), style="Page.TLabel", wraplength=self.px(420),
                  justify="left").pack(anchor="w", pady=(self.px(12), 0))
        return f

    def _page_install(self):
        f = ttk.Frame(self.body, style="Page.TFrame")
        self._heading(f, tr("install_title"))
        self.bar = ttk.Progressbar(f, maximum=100, mode="determinate")
        self.bar.pack(fill="x", pady=(self.px(14), self.px(6)))
        self.step_label = ttk.Label(f, text=tr("preparing"), style="Page.TLabel",
                                    wraplength=self.px(420), justify="left")
        self.step_label.pack(anchor="w")
        box, self.log_text = self._text_box(f, font=("Consolas", 9), wrap="char",
                                            state="disabled")
        box.pack(fill="both", expand=True, pady=(self.px(10), 0))
        return f

    def show_page(self, n):
        self.page = n
        for p in self.pages:
            p.pack_forget()
        self.pages[n].pack(fill="both", expand=True)
        for i, lbl in enumerate(self.step_labels):
            lbl.config(fg=SIDE_FG if i == n else SIDE_DIM,
                       font=self._font(0, "bold" if i == n else "normal"))
        if n == 3:
            self.lang_box.pack_forget()
        else:
            self.lang_box.pack(side="left")
        self.update_nav()

    def update_nav(self):
        p = self.page
        back, cancel = True, True
        text, forward = tr("btn_next"), True
        if p == 0:
            back, forward = False, self.var_agree.get()
        elif p == 2:
            text = tr("btn_install")
        elif p == 3:
            if self.running:
                back, text, forward = False, tr("btn_installing"), False
            elif self.done:
                back, cancel, text = False, False, tr("btn_done")
            else:
                text = tr("btn_retry")
        for btn, enabled in ((self.back_btn, back), (self.next_btn, forward),
                             (self.cancel_btn, cancel)):
            btn.config(state="normal" if enabled else "disabled")
        self.next_btn.config(text=text, default="active" if forward else "normal")

    def on_cancel(self):
        if self.running:
            self.on_close()
        elif messagebox.askyesno(tr("quit_title"), tr("quit_msg")):
            self.destroy()

    def go_next(self):
        p = self.page
        if p < 2:
            self.show_page(p + 1)
        elif p == 2:
            self.show_page(3)
            self.start()
        else:
            if self.done:
                self.finish()
            elif not self.running:
                self.start()

    def finish(self):
        if self.launch_exe:
            try:
                launch_app(self.launch_exe)
            except OSError as e:
                messagebox.showerror(tr("launch_fail_title"), tr("launch_fail_msg", err=e))
        self.destroy()

    def go_back(self):
        if self.running or self.page == 0:
            return
        self.show_page(self.page - 1)

    def append_log(self, line):
        self.log_text.config(state="normal")
        self.log_text.insert("end", line + "\n")
        if int(self.log_text.index("end-1c").split(".")[0]) > 400:
            self.log_text.delete("1.0", "2.0")
        self.log_text.see("end")
        self.log_text.config(state="disabled")

    def clear_log(self):
        self.log_text.config(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.config(state="disabled")

    def choose_dir(self):
        if self.running:
            return
        initial = os.path.dirname(self.install_dir)
        path = filedialog.askdirectory(
            title=tr("choose_dir_title"),
            initialdir=initial if os.path.isdir(initial) else os.path.expanduser("~"))
        if not path:
            return
        path = os.path.normpath(path)

        if os.path.basename(path).lower() != APP_NAME.lower():
            path = os.path.join(path, APP_NAME)
        self.install_dir = path
        self.var_path.set(path)

    def start(self):
        if self.running:
            return
        self.running = True
        self.cancelled = False
        self.done = False
        self.launch_exe = None
        self.clear_log()
        self.step_label.config(text=tr("preparing"), foreground="")
        self.bar.config(mode="indeterminate")
        self.bar.start(12)
        self.update_nav()

        options = dict(shortcut=self.var_shortcut.get(), launch=self.var_launch.get())
        threading.Thread(target=self.worker, args=(options,), daemon=True).start()

    def on_close(self):
        if self.running:
            if not messagebox.askyesno(tr("closing_title"), tr("closing_msg")):
                return
            self.cancelled = True
            if self.proc is not None:
                try:
                    self.proc.terminate()
                except OSError:
                    pass
            if self.work_dir:
                shutil.rmtree(self.work_dir, ignore_errors=True)
        self.destroy()

    def log(self, text):
        self.events.put(("log", text))

    def step(self, n, text):
        self.events.put(("step", n, text))

    def run(self, cmd, cwd):
        self.proc = subprocess.Popen(
            cmd, cwd=cwd, env=clean_env(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
        for line in self.proc.stdout:
            line = line.rstrip()
            if line:
                self.log(line)
        code = self.proc.wait()
        self.proc = None
        if self.cancelled:
            raise BuildError(tr("err_cancelled"))
        if code != 0:
            raise BuildError(tr("err_cmd", code=code))

    def worker(self, options):
        work = tempfile.mkdtemp(prefix="mp3midi_build_")
        self.work_dir = work
        try:

            self.step(1, tr("s_python"))
            py = find_python()
            if py is None:
                raise PythonMissing(tr("python_not_found"))
            self.log("Python: " + " ".join(py))

            # ビルド用の作業フォルダへソースを展開する（セットアップ exe に同梱されている）
            src = os.path.join(work, "src")
            os.makedirs(src, exist_ok=True)
            for name in SOURCE_FILES:
                shutil.copy2(resource_path(name), os.path.join(src, name))
            for name in SOURCE_DIRS:
                shutil.copytree(resource_path(name), os.path.join(src, name),
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            hook = os.path.join(src, "mp3midi_tcl_hook.py")
            with open(hook, "w", encoding="utf-8") as f:
                f.write(RUNTIME_HOOK)
            ico = os.path.join(src, "icon.ico")

            self.step(2, tr("s_pip"))
            self.run(py + ["-m", "pip", "install", "--disable-pip-version-check",
                           "--progress-bar", "off", "-r", os.path.join(src, "requirements.txt")],
                     work)

            # basic-pitch は TensorFlow を要求するため、依存関係を取らずに入れる（ONNX モデルで動かす）
            self.step(3, tr("s_bp"))
            self.run(py + ["-m", "pip", "install", "--disable-pip-version-check",
                           "--progress-bar", "off", "--no-deps", BASIC_PITCH], work)
            model = find_model(py)
            if model is None:
                raise BuildError(tr("model_missing"))
            self.log("Model: " + model)

            dist = os.path.join(work, "dist")
            common = ["-m", "PyInstaller", "--onefile", "--noconsole", "--clean", "--noconfirm",
                      "--log-level", "WARN", "--distpath", dist,
                      "--workpath", os.path.join(work, "build"), "--specpath", work,
                      "--icon", ico]

            tcl_extra = []
            tcl = find_tcl_dirs(py)
            if tcl:
                self.log(f"Tcl: {tcl[0]}")
                self.log(f"Tk : {tcl[1]}")
                tcl_extra = ["--add-data", f"{tcl[0]};_tcl_data",
                             "--add-data", f"{tcl[1]};_tk_data",
                             "--runtime-hook", hook]
            else:
                self.log(tr("tcl_unknown"))

            self.step(4, tr("s_app"))
            self.run(py + common + ["--name", EXE_NAME, "--add-data", f"{ico};.",
                                    "--add-data", f"{model};basic_pitch\\saved_models\\icassp_2022",
                                    "--collect-all", "imageio_ffmpeg", "--collect-all", "librosa",
                                    "--collect-all", "resampy", "--collect-all", "pretty_midi",
                                    "--hidden-import=onnxruntime"]
                     + tcl_extra + [os.path.join(src, "main.py")], work)

            self.step(5, tr("s_unins"))
            self.run(py + common + ["--name", UNINSTALLER_NAME,
                                    os.path.join(src, "Uninstall.py")], work)

            self.step(6, tr("s_copy"))
            try:
                os.makedirs(self.install_dir, exist_ok=True)
            except OSError as e:
                raise BuildError(tr("err_mkdir", err=e))
            for name in (EXE_NAME + ".exe", UNINSTALLER_NAME + ".exe"):
                exe_src = os.path.join(dist, name)
                if not os.path.exists(exe_src):
                    raise BuildError(tr("err_noexe", name=name))
                try:
                    shutil.copy2(exe_src, os.path.join(self.install_dir, name))
                except PermissionError:
                    raise BuildError(tr("err_perm"))
                self.log(tr("copied", name=name))

            try:
                register_uninstall(self.install_dir)
                self.log(tr("reg_ok"))
            except Exception as e:
                self.log(tr("reg_fail", err=e))

            exe = os.path.join(self.install_dir, EXE_NAME + ".exe")
            if options["shortcut"]:
                try:
                    create_desktop_shortcut(exe)
                    self.log(tr("sc_ok"))
                except Exception as e:
                    self.log(tr("sc_fail", err=e))

            self.events.put(("done", exe, options["launch"]))
        except PythonMissing as e:
            self.events.put(("error", str(e), True))
        except Exception as e:
            self.events.put(("error", str(e), False))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def poll(self):
        try:
            while True:
                ev = self.events.get_nowait()
                kind = ev[0]
                if kind == "log":
                    self.append_log(ev[1])
                elif kind == "step":
                    self.step_label.config(
                        text=tr("step_fmt", n=ev[1], total=TOTAL_STEPS, text=ev[2]),
                        foreground="")
                    self.append_log(f"=== {ev[1]}/{TOTAL_STEPS}  {ev[2]} ===")
                elif kind == "done":
                    self.on_done(ev[1], ev[2])
                elif kind == "error":
                    self.on_error(ev[1], ev[2])
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def finish_progress(self):
        self.running = False
        self.bar.stop()
        self.bar.config(mode="determinate")

    def on_done(self, exe, launch):
        self.finish_progress()
        self.done = True
        self.launch_exe = exe if launch else None
        self.bar["value"] = 100
        msg = tr("done_launch") if launch else tr("done_close")
        self.step_label.config(text=msg, foreground="")
        self.append_log(tr("done_log", exe=exe))
        self.update_nav()

    def on_error(self, message, python_missing):
        self.finish_progress()
        self.bar["value"] = 0
        self.step_label.config(text=tr("fail_status", message=message), foreground=ERROR_COLOR)
        self.append_log(tr("fail_log", message=message))
        self.update_nav()

        if python_missing:
            if messagebox.askyesno(tr("py_title"), tr("py_msg")):
                webbrowser.open("https://www.python.org/downloads/")

if __name__ == "__main__":
    enable_dpi_awareness()
    Installer().mainloop()
