"""MIDI の簡易再生。Windows 標準の MCI（winmm）を使うので追加ライブラリ・サウンドフォント不要。

音は OS 付属の GS Wavetable Synth で鳴るため、音色は簡素。確認用のプレビューであり、
本格的な試聴は DAW で行う想定。Windows 以外では available=False（再生ボタンを無効にする）。
すべてのメソッドは UI スレッドから呼ぶこと。
"""
import ctypes
import logging
import sys

log = logging.getLogger("mp3midi.player")

_ALIAS = "mp3midi_preview"


class MidiPlayer:
    def __init__(self):
        self.available = sys.platform.startswith("win")
        self._opened = False
        self._winmm = ctypes.windll.winmm if self.available else None

    def _send(self, command: str):
        buf = ctypes.create_unicode_buffer(256)
        code = self._winmm.mciSendStringW(command, buf, len(buf), 0)
        if code:
            err = ctypes.create_unicode_buffer(256)
            self._winmm.mciGetErrorStringW(code, err, len(err))
            log.debug("MCI error %d for %r: %s", code, command, err.value)
            return code, err.value
        return 0, buf.value

    def play(self, path: str) -> bool:
        if not self.available:
            return False
        self.stop()
        code, msg = self._send(f'open "{path}" type sequencer alias {_ALIAS}')
        if code:
            log.warning("MIDI を再生できませんでした: %s", msg)
            return False
        self._opened = True
        self._send(f"set {_ALIAS} time format milliseconds")   # 既定は曲位置（拍）単位のため、秒に換算できるようにする
        code, msg = self._send(f"play {_ALIAS} from 0")
        if code:
            log.warning("MIDI を再生できませんでした: %s", msg)
            self.stop()
            return False
        return True

    def is_playing(self) -> bool:
        if not self._opened:
            return False
        code, mode = self._send(f"status {_ALIAS} mode")
        return code == 0 and mode == "playing"

    def position(self) -> float:
        """再生位置（秒）。"""
        if not self._opened:
            return 0.0
        code, pos = self._send(f"status {_ALIAS} position")
        try:
            return int(pos) / 1000.0 if code == 0 else 0.0
        except ValueError:
            return 0.0

    def stop(self):
        if self._opened:
            self._send(f"stop {_ALIAS}")
            self._send(f"close {_ALIAS}")
            self._opened = False
