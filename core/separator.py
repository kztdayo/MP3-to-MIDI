"""Demucs によるパート分離（任意機能）。

Demucs（PyTorch）は重いので本体の依存に含めない。`python -m demucs` を別プロセスで呼ぶため、
未導入でも本体は起動でき、キャンセル時はプロセスを止められる。
注意: PyInstaller の exe には含められない（開発環境の Python で Demucs を入れた場合のみ有効）。
"""
import glob
import importlib.util
import logging
import os
import subprocess
import sys
from typing import Callable, Dict, Optional

from utils.errors import CancelledError, SeparationError

log = logging.getLogger("mp3midi.separator")

MODEL = "htdemucs"


class Separator:
    @staticmethod
    def available() -> bool:
        if getattr(sys, "frozen", False):
            return False  # exe の sys.executable は Python ではないため `-m demucs` を呼べない
        return importlib.util.find_spec("demucs") is not None

    def run(self, wav_path: str, out_dir: str, cancel=None,
            on_progress: Optional[Callable[[float], None]] = None) -> Dict[str, str]:
        """分離して {パート名: WAV パス} を返す（vocals / drums / bass / other）。"""
        if not self.available():
            raise SeparationError("demucs is not installed")
        cmd = [sys.executable, "-m", "demucs", "-n", MODEL, "-o", out_dir, wav_path]
        log.info("Demucs でパート分離中（時間がかかります）")
        log.debug("demucs: %s", cmd)
        kwargs = {}
        if sys.platform.startswith("win"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs)
        except OSError as e:
            raise SeparationError(f"cannot start demucs: {e}") from e
        stderr = b""
        while True:
            try:
                _, stderr = proc.communicate(timeout=0.3)
                break
            except subprocess.TimeoutExpired:
                if cancel is not None and cancel.is_set():
                    proc.kill()
                    proc.communicate()
                    raise CancelledError("cancelled during separation")
        if proc.returncode != 0:
            raise SeparationError(f"demucs failed ({proc.returncode}): "
                                  f"{stderr.decode('utf-8', 'replace')[-2000:]}")
        parts = {}
        for path in glob.glob(os.path.join(out_dir, MODEL, "*", "*.wav")):
            parts[os.path.splitext(os.path.basename(path))[0]] = path
        if not parts:
            raise SeparationError(f"demucs produced no wav files under {out_dir}")
        if on_progress:
            on_progress(1.0)
        return parts
