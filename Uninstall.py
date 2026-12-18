import os
import shutil
import subprocess
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox

from i18n import Translator, enable_dpi_awareness
from utils.appinfo import APP_NAME, app_data_dir

EXE_NAME = "MP3toMIDI"
UNINSTALLER_NAME = EXE_NAME + "-uninstaller"
REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\MP3-TO-MIDI"
NO_WINDOW = 0x08000000
NEW_GROUP = 0x00000200
BREAKAWAY = 0x01000000

STRINGS = {
    "ja": {
        "title": "MP3-TO-MIDI アンインストール",
        "ask": ("MP3-TO-MIDI をこのパソコンから削除しますか？\n\n"
                "削除する場所:\n{install_dir}\n\n"
                "MP3-TO-MIDI フォルダごと削除されます（MP3toMIDI.exe と MP3toMIDI-uninstaller.exe）。\n"
                "設定とログ（%APPDATA%\\MP3-TO-MIDI）も削除されます。\n"
                "変換した MIDI ファイル（デスクトップの MP3-TO-MIDI フォルダなど）は削除されません。"),
        "done": "アンインストールが完了しました。",
    },
    "en": {
        "title": "MP3-TO-MIDI Uninstall",
        "ask": ("Remove MP3-TO-MIDI from this computer?\n\n"
                "Location to be removed:\n{install_dir}\n\n"
                "The whole MP3-TO-MIDI folder will be deleted (MP3toMIDI.exe and MP3toMIDI-uninstaller.exe).\n"
                "Settings and logs (%APPDATA%\\MP3-TO-MIDI) will also be deleted.\n"
                "Converted MIDI files (such as the MP3-TO-MIDI folder on your desktop) will not be deleted."),
        "done": "MP3-TO-MIDI has been uninstalled.",
    },
}

tr = Translator(STRINGS)

def desktop_dir():
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=NO_WINDOW, timeout=30)
    path = r.stdout.strip()
    return path or os.path.join(os.path.expanduser("~"), "Desktop")

def schedule_delete(install_dir):
    exe = os.path.join(install_dir, EXE_NAME + ".exe")
    me = os.path.join(install_dir, UNINSTALLER_NAME + ".exe")

    if os.path.basename(install_dir).lower() == APP_NAME.lower():
        remove = f'rmdir /s /q "{install_dir}" 2>nul'
    else:
        remove = f'del /f /q "{exe}" "{me}" 2>nul & rmdir "{install_dir}" 2>nul'

    inner = (f'taskkill /f /im {EXE_NAME}.exe >nul 2>nul & '
             f'for /l %i in (1,1,10) do @if exist "{me}" '
             f'(ping 127.0.0.1 -n 2 >nul & {remove})')
    comspec = os.environ.get("COMSPEC", "cmd.exe")
    command = f'"{comspec}" /s /c "{inner}"'

    flags = NO_WINDOW | NEW_GROUP
    for extra in (BREAKAWAY, 0):
        try:
            subprocess.Popen(command, creationflags=flags | extra, close_fds=True,
                             cwd=tempfile.gettempdir(),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
            return
        except OSError:
            continue

def main():
    enable_dpi_awareness()
    root = tk.Tk()
    root.withdraw()

    install_dir = os.path.dirname(os.path.abspath(sys.executable))
    title = tr("title")

    if not messagebox.askyesno(title, tr("ask", install_dir=install_dir)):
        return

    try:
        lnk = os.path.join(desktop_dir(), EXE_NAME + ".lnk")
        if os.path.exists(lnk):
            os.remove(lnk)
    except Exception:
        pass

    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG_PATH)
    except Exception:
        pass

    shutil.rmtree(app_data_dir(), ignore_errors=True)

    schedule_delete(install_dir)
    messagebox.showinfo(title, tr("done"))

if __name__ == "__main__":
    main()
