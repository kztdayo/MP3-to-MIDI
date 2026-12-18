"""音声の検証と前処理。どの形式の入力も、ffmpeg で一時 WAV（PCM 16bit）にそろえる。"""
import logging
import os
import shutil
import subprocess
import sys
import wave
from dataclasses import dataclass
from typing import Optional

import numpy as np

from utils.appinfo import AUDIO_EXTENSIONS
from utils.errors import AudioLoadError, CancelledError, DependencyError, EmptyResultError

log = logging.getLogger("mp3midi.audio")

# これより小さい最大振幅は無音とみなす（16bit 換算で 3 程度）
SILENCE_PEAK = 1e-4


@dataclass
class LoadedAudio:
    wav_path: str
    duration: float   # 秒
    source: str


def find_ffmpeg() -> str:
    """同梱の imageio-ffmpeg を優先し、無ければ PATH 上の ffmpeg を探す。どちらも無ければ DependencyError。"""
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception as e:  # 未導入・同梱欠落のどちらでも次の手段へ進む
        log.debug("imageio-ffmpeg を使えません: %r", e)
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    raise DependencyError("ffmpeg not found (imageio-ffmpeg and PATH)")


def validate_source(path: str) -> None:
    """ファイルの存在・拡張子を確認する（デコード可否は変換時に判定）。"""
    name = os.path.basename(path)
    if not os.path.isfile(path):
        raise AudioLoadError(f"file not found: {path}", file=name)
    ext = os.path.splitext(path)[1].lower()
    if ext not in AUDIO_EXTENSIONS:
        raise AudioLoadError(f"unsupported extension {ext!r}: {path}", file=name)


def load_audio(path: str, work_dir: str, sample_rate: int = 22050, channels: int = 1,
               cancel=None, tag: str = "input") -> LoadedAudio:
    """`path` を検証し、work_dir に WAV として書き出して返す。

    basic-pitch は内部で 22050Hz モノラルにそろえるので既定をそれに合わせる。
    Demucs に渡す場合は 44100Hz / 2ch を指定する。
    """
    validate_source(path)
    ffmpeg = find_ffmpeg()
    name = os.path.basename(path)
    out = os.path.join(work_dir, f"{tag}_{sample_rate}_{channels}.wav")
    cmd = [ffmpeg, "-nostdin", "-v", "error", "-y", "-i", path, "-vn",
           "-ac", str(channels), "-ar", str(sample_rate), "-c:a", "pcm_s16le", out]
    log.debug("ffmpeg: %s", cmd)
    kwargs = {}
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW  # --noconsole の exe でコンソールを出さない
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs)
    except OSError as e:
        raise DependencyError(f"cannot run ffmpeg: {e}") from e
    stderr = b""
    while True:
        try:
            _, stderr = proc.communicate(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            if cancel is not None and cancel.is_set():
                proc.kill()
                proc.communicate()
                raise CancelledError("cancelled during decode")
    if proc.returncode != 0:
        detail = stderr.decode("utf-8", "replace").strip()
        raise AudioLoadError(f"ffmpeg failed ({proc.returncode}): {detail}", file=name)

    duration, peak = _inspect_wav(out, name)
    if duration <= 0:
        raise AudioLoadError("decoded audio is empty", file=name)
    if peak < SILENCE_PEAK:
        raise EmptyResultError(f"silent audio (peak={peak:.2e}): {name}")
    return LoadedAudio(out, duration, path)


def _inspect_wav(path: str, name: str):
    try:
        with wave.open(path, "rb") as w:
            frames = w.getnframes()
            rate = w.getframerate()
            data = w.readframes(frames)
    except (wave.Error, OSError, EOFError) as e:
        raise AudioLoadError(f"cannot read decoded wav: {e}", file=name) from e
    if frames == 0:
        return 0.0, 0.0
    samples = np.frombuffer(data, dtype="<i2")
    peak = float(np.abs(samples).max()) / 32768.0 if samples.size else 0.0
    return frames / float(rate), peak
