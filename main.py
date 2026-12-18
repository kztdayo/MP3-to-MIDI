# pip install -r requirements.txt  /  pip install --no-deps basic-pitch==0.4.0
# ビルド: build.bat（PyInstaller の引数はそちらを参照）
import sys

from i18n import enable_dpi_awareness
from utils.logger import setup_logging
from core.config import load_config


def main():
    cfg = load_config()
    setup_logging(cfg.log_level)
    enable_dpi_awareness()
    from gui.app import App   # tkinter を使う側は起動の最後に読み込む
    App().mainloop()


if __name__ == "__main__":
    sys.exit(main())
