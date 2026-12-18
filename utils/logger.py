"""ログ設定。logs/app.log にローテーション付きで保存し、GUI のログ欄へも同じ内容を流す。"""
import logging
import queue
from logging.handlers import RotatingFileHandler
import os

from utils.appinfo import log_dir

ROOT_NAME = "mp3midi"
_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
_configured = False
_gui_queue: "queue.Queue[str]" = queue.Queue()


class _QueueHandler(logging.Handler):
    """GUI 用。ワーカースレッドからも呼ばれるので、文字列を queue に積むだけにする。"""

    def emit(self, record):
        try:
            _gui_queue.put(self.format(record))
        except Exception:  # ログ処理の失敗で変換を止めない
            self.handleError(record)


def setup_logging(level: str = "INFO") -> logging.Logger:
    global _configured
    logger = logging.getLogger(ROOT_NAME)
    if not _configured:
        logger.propagate = False
        fmt = logging.Formatter(_FORMAT, "%H:%M:%S")
        try:
            os.makedirs(log_dir(), exist_ok=True)
            fh = RotatingFileHandler(os.path.join(log_dir(), "app.log"), maxBytes=1_000_000,
                                     backupCount=3, encoding="utf-8")
            fh.setFormatter(fmt)
            logger.addHandler(fh)
        except OSError as e:
            # ログファイルが作れなくても本体は動かす。GUI 側のログ欄には出る。
            logger.warning("ログファイルを作成できませんでした: %s", e)
        qh = _QueueHandler()
        qh.setFormatter(fmt)
        qh.setLevel(logging.INFO)  # GUI の欄は INFO 以上（設計書 8 章）
        logger.addHandler(qh)
        # basic-pitch などが root へ出す警告が、stderr の無い exe で問題にならないようにする
        logging.getLogger().addHandler(logging.NullHandler())
        _configured = True
    set_level(level)
    return logger


def set_level(level: str):
    lv = logging.DEBUG if str(level).upper() == "DEBUG" else logging.INFO
    logging.getLogger(ROOT_NAME).setLevel(lv)


def drain_gui_messages() -> list:
    out = []
    while True:
        try:
            out.append(_gui_queue.get_nowait())
        except queue.Empty:
            return out
