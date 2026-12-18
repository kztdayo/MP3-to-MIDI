"""変換設定（設計書 7 章）。JSON と相互変換する。GUI / CLI / core が共有する。"""
import logging
import re
from dataclasses import dataclass, asdict, fields
from typing import List, Optional

from utils.appinfo import config_path
from utils.jsonstore import read_json, update_json

log = logging.getLogger("mp3midi.config")

_NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
_NOTE_RE = re.compile(r"^([A-Ga-g])(#?)(\d)$")
_NATURAL = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

# 設計書 7 章のパラメータ範囲
ONSET_RANGE = (0.1, 0.9)
FRAME_RANGE = (0.1, 0.9)
MIN_LENGTH_RANGE = (30.0, 1000.0)
TEMPO_RANGE = (20.0, 300.0)
NOTE_LOW, NOTE_HIGH = "C0", "C8"


def note_to_midi(name: str) -> int:
    """'C4' -> 60（C4 = 中央ハ）。不正な音名は ValueError。"""
    m = _NOTE_RE.match(str(name).strip())
    if not m:
        raise ValueError(f"invalid note name: {name!r}")
    letter, sharp, octave = m.group(1).upper(), m.group(2), int(m.group(3))
    return 12 * (octave + 1) + _NATURAL[letter] + (1 if sharp else 0)


def midi_to_note(number: int) -> str:
    return f"{_NOTE_NAMES[number % 12]}{number // 12 - 1}"


def note_to_hz(name: str) -> float:
    return 440.0 * 2.0 ** ((note_to_midi(name) - 69) / 12.0)


def note_choices() -> List[str]:
    """GUI のプルダウン用。C0〜C8 の全音名（半音含む）。"""
    return [midi_to_note(n) for n in range(note_to_midi(NOTE_LOW), note_to_midi(NOTE_HIGH) + 1)]


@dataclass
class ConvertConfig:
    onset_threshold: float = 0.5
    frame_threshold: float = 0.3
    minimum_note_length: float = 127.0   # ms
    min_note: Optional[str] = None       # None = 下限なし
    max_note: Optional[str] = None       # None = 上限なし
    midi_tempo: float = 120.0            # BPM。音の長さは変えず、テンポ表示だけが変わる
    multiple_pitch_bends: bool = False
    use_separation: bool = False         # Demucs でパート分離してから変換
    exclude_drums: bool = True           # 分離時、ドラムのパートは変換しない
    log_level: str = "INFO"              # "INFO" | "DEBUG"

    @property
    def min_hz(self) -> Optional[float]:
        return note_to_hz(self.min_note) if self.min_note else None

    @property
    def max_hz(self) -> Optional[float]:
        return note_to_hz(self.max_note) if self.max_note else None

    def validate(self) -> List[str]:
        """範囲外・不正な項目名の一覧（空なら問題なし）。"""
        bad = []
        if not ONSET_RANGE[0] <= self.onset_threshold <= ONSET_RANGE[1]:
            bad.append("onset_threshold")
        if not FRAME_RANGE[0] <= self.frame_threshold <= FRAME_RANGE[1]:
            bad.append("frame_threshold")
        if not MIN_LENGTH_RANGE[0] <= self.minimum_note_length <= MIN_LENGTH_RANGE[1]:
            bad.append("minimum_note_length")
        if not TEMPO_RANGE[0] <= self.midi_tempo <= TEMPO_RANGE[1]:
            bad.append("midi_tempo")
        lo = hi = None
        for attr in ("min_note", "max_note"):
            value = getattr(self, attr)
            if value is None:
                continue
            try:
                n = note_to_midi(value)
            except ValueError:
                bad.append(attr)
                continue
            if not note_to_midi(NOTE_LOW) <= n <= note_to_midi(NOTE_HIGH):
                bad.append(attr)
            elif attr == "min_note":
                lo = n
            else:
                hi = n
        if lo is not None and hi is not None and lo >= hi:
            bad.append("note_range")
        return bad

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "ConvertConfig":
        """項目ごとに型と範囲を確認し、壊れた項目だけ初期値に戻す（警告をログへ）。"""
        default = cls()
        cfg = cls()
        for f in fields(cls):
            if f.name not in data:
                continue
            raw = data[f.name]
            try:
                setattr(cfg, f.name, _coerce(f.name, raw, getattr(default, f.name)))
            except (TypeError, ValueError):
                log.warning("設定 %s の値が不正なため初期値を使います: %r", f.name, raw)
        for name in cfg.validate():
            if name == "note_range":
                log.warning("音域の上下が不正なため音域の指定を無効にします")
                cfg.min_note = cfg.max_note = None
            else:
                log.warning("設定 %s が範囲外のため初期値を使います: %r", name, getattr(cfg, name))
                setattr(cfg, name, getattr(default, name))
        return cfg


def _coerce(name, raw, default):
    if name in ("min_note", "max_note"):
        if raw in (None, ""):
            return None
        note_to_midi(raw)  # 不正なら ValueError
        return str(raw).strip().upper()
    if name == "log_level":
        return "DEBUG" if str(raw).upper() == "DEBUG" else "INFO"
    if isinstance(default, bool):
        if not isinstance(raw, bool):
            raise ValueError("bool expected")
        return raw
    if isinstance(default, float):
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise ValueError("number expected")
        return float(raw)
    return raw


# ---- プリセット（設計書 7 章「案」）。値は出発点であり、実音源での調整が前提 ----
PRESETS = {
    "standard": {},
    "piano_guitar": {"onset_threshold": 0.6, "frame_threshold": 0.3},
    "vocal": {"min_note": "C2", "max_note": "C6", "minimum_note_length": 200.0},
}


def apply_preset(cfg: ConvertConfig, name: str) -> ConvertConfig:
    """プリセットの項目だけを上書きした新しい設定を返す。ほかの項目（テンポ等）は保つ。"""
    base = ConvertConfig()
    out = ConvertConfig.from_dict(cfg.to_dict())
    for key in ("onset_threshold", "frame_threshold", "minimum_note_length", "min_note", "max_note"):
        setattr(out, key, getattr(base, key))
    for key, value in PRESETS[name].items():
        setattr(out, key, value)
    return out


def load_config(path: Optional[str] = None) -> ConvertConfig:
    data = read_json(path or config_path())
    return ConvertConfig.from_dict(data)


def save_config(cfg: ConvertConfig, path: Optional[str] = None) -> bool:
    return update_json(path or config_path(), cfg.to_dict())
