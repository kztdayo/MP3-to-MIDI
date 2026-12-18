"""ピアノロール表示（簡易プレビュー）。Canvas に PrettyMIDI のノートを描く。"""
import tkinter as tk
from typing import Optional

import pretty_midi

BG = "#17141f"
GRID = "#2a2538"
OCTAVE = "#3d3556"
NOTE_DARK = (92, 70, 168)     # 弱いノートの色
NOTE_LIGHT = (196, 176, 255)  # 強いノートの色
CURSOR = "#ffffff"
TEXT = "#8f86a8"

MIN_SEMITONES = 24  # 縦方向に最低でもこの幅（音数が少なくても潰れないように）


def _note_color(velocity: int) -> str:
    t = max(0.0, min(1.0, velocity / 127.0))
    rgb = [round(a + (b - a) * t) for a, b in zip(NOTE_DARK, NOTE_LIGHT)]
    return "#%02x%02x%02x" % tuple(rgb)


class PianoRoll(tk.Canvas):
    def __init__(self, master, empty_text: str, **kw):
        super().__init__(master, background=BG, highlightthickness=0, **kw)
        self.empty_text = empty_text
        self.midi: Optional[pretty_midi.PrettyMIDI] = None
        self._duration = 0.0
        self._pad_x = 8
        self._pad_y = 6
        self._pitch_lo = 48
        self._pitch_hi = 84
        self.bind("<Configure>", lambda e: self.redraw())

    def set_midi(self, midi: Optional[pretty_midi.PrettyMIDI]):
        self.midi = midi
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        notes = [n for inst in self.midi.instruments for n in inst.notes] if self.midi else []
        if not notes or w < 20 or h < 20:
            self.create_text(w / 2, h / 2, text=self.empty_text, fill=TEXT)
            self._duration = 0.0
            return

        self._duration = max(n.end for n in notes)
        lo, hi = min(n.pitch for n in notes) - 1, max(n.pitch for n in notes) + 2
        if hi - lo < MIN_SEMITONES:
            mid = (hi + lo) / 2
            lo, hi = int(mid - MIN_SEMITONES / 2), int(mid + MIN_SEMITONES / 2)
        self._pitch_lo, self._pitch_hi = lo, hi

        row = (h - 2 * self._pad_y) / (hi - lo)
        for p in range(lo, hi + 1):  # 音程の罫線（C は濃く）
            y = self._y(p, row, h)
            self.create_line(0, y, w, y, fill=OCTAVE if p % 12 == 0 else GRID)
        span = w - 2 * self._pad_x
        for n in notes:
            x0 = self._pad_x + n.start / self._duration * span
            x1 = max(x0 + 1.5, self._pad_x + n.end / self._duration * span)
            y1 = self._y(n.pitch, row, h)
            self.create_rectangle(x0, y1 - row, x1, y1, fill=_note_color(n.velocity), outline="")
        self.create_text(w - 4, 2, anchor="ne", fill=TEXT, text=f"{self._duration:.1f}s")

    def _y(self, pitch, row, h):
        return h - self._pad_y - (pitch - self._pitch_lo) * row

    def set_cursor(self, seconds: Optional[float]):
        """再生位置の縦線。None で消す。"""
        self.delete("cursor")
        if seconds is None or self._duration <= 0:
            return
        x = self._pad_x + min(seconds, self._duration) / self._duration * (self.winfo_width() - 2 * self._pad_x)
        self.create_line(x, 0, x, self.winfo_height(), fill=CURSOR, tags="cursor")
