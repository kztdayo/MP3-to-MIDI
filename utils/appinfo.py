"""アプリ名・バージョンと、実行場所（開発時 / PyInstaller exe）に依存するパス解決。"""
import os
import sys

APP_NAME = "MP3-TO-MIDI"
APP_VERSION = "1.0.0"
AUTHOR = "kzt"
AUTHOR_URL = "https://github.com/kztdayo/MP3-TO-MIDI"

# 変換元として受け付ける拡張子（設計書 F-01）
AUDIO_EXTENSIONS = (".mp3", ".wav", ".flac", ".ogg")


def resource_path(relative: str) -> str:
    """同梱リソース（icon.ico など）のパス。exe では PyInstaller の展開先を基準にする。"""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(base, relative)


def app_data_dir() -> str:
    """設定（config.json）とログの保存先。exe は一時展開先に書けないので APPDATA 側に置く。"""
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, APP_NAME)


def config_path() -> str:
    return os.path.join(app_data_dir(), "config.json")


def log_dir() -> str:
    return os.path.join(app_data_dir(), "logs")


def default_output_dir() -> str:
    """出力フォルダの既定値。Youtube-Downloader と同様にデスクトップ直下へ置く。"""
    return os.path.join(os.path.expanduser("~"), "Desktop", APP_NAME)
