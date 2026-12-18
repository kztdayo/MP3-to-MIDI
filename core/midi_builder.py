"""後処理と MIDI 書き出し。ノートイベント（transcriber の出力）を受け取り、.mid を作る。"""
import logging
import os
from typing import Dict, List

import pretty_midi

from core.config import ConvertConfig
from core.transcriber import NoteEvent
from utils.errors import EmptyResultError, OutputError

log = logging.getLogger("mp3midi.midi")

# 同じ音程で、開始がこの秒数以内のものは重複とみなす
DUPLICATE_WINDOW = 0.03

# パート分離時の音色（General MIDI の program 番号、0 始まり）
PART_PROGRAMS = {
    "vocals": 52,   # Choir Aahs
    "bass": 33,     # Electric Bass (finger)
    "other": 0,     # Acoustic Grand Piano
    "drums": 0,
}
DEFAULT_PROGRAM = 4  # Electric Piano 1（basic-pitch の既定と同じ）


def clean_events(events: List[NoteEvent], cfg: ConvertConfig) -> List[NoteEvent]:
    """最短音長に満たないノートと、同音程・ほぼ同時刻の重複を取り除く。"""
    min_len = cfg.minimum_note_length / 1000.0
    kept = []
    for ev in sorted(events, key=lambda e: (e[2], e[0])):
        start, end, pitch, amp, bends = ev
        if not 0 <= pitch <= 127 or end - start < min_len:
            continue
        if kept and kept[-1][2] == pitch and start - kept[-1][0] <= DUPLICATE_WINDOW:
            if end - start > kept[-1][1] - kept[-1][0]:  # 長いほうを残す
                kept[-1] = ev
            continue
        kept.append(ev)
    kept.sort(key=lambda e: (e[0], e[2]))
    removed = len(events) - len(kept)
    if removed:
        log.debug("後処理で %d ノートを除去（極短・重複）", removed)
    return kept


def _events_to_midi(events: List[NoteEvent], cfg: ConvertConfig) -> pretty_midi.PrettyMIDI:
    from basic_pitch.note_creation import note_events_to_midi  # ピッチベンドの変換規則は basic-pitch に合わせる
    return note_events_to_midi(events, cfg.multiple_pitch_bends, cfg.midi_tempo)


def build_midi(events: List[NoteEvent], cfg: ConvertConfig) -> pretty_midi.PrettyMIDI:
    """単一パートのノートから PrettyMIDI を作る。有効なノートが 0 件なら EmptyResultError。"""
    cleaned = clean_events(events, cfg)
    if not cleaned:
        raise EmptyResultError("no notes after post-processing")
    return _events_to_midi(cleaned, cfg)


def build_midi_multitrack(parts: Dict[str, List[NoteEvent]], cfg: ConvertConfig) -> pretty_midi.PrettyMIDI:
    """パート名 → ノート列 から、パートごとに別トラックの 1 つの MIDI を作る。ノートが無いパートは省く。"""
    out = pretty_midi.PrettyMIDI(initial_tempo=cfg.midi_tempo)
    for name, events in parts.items():
        cleaned = clean_events(events, cfg)
        if not cleaned:
            log.info("パート %s: 有効なノートがないため省きます", name)
            continue
        for inst in _events_to_midi(cleaned, cfg).instruments:
            inst.program = PART_PROGRAMS.get(name, DEFAULT_PROGRAM)
            inst.name = name
            out.instruments.append(inst)
    if not out.instruments:
        raise EmptyResultError("no notes in any part")
    return out


def count_notes(midi: pretty_midi.PrettyMIDI) -> int:
    return sum(len(i.notes) for i in midi.instruments)


def unique_path(directory: str, stem: str, ext: str = ".mid") -> str:
    """同名ファイルは上書きせず、「名前 (1).mid」のように連番を付ける。"""
    path = os.path.join(directory, stem + ext)
    n = 1
    while os.path.exists(path):
        path = os.path.join(directory, f"{stem} ({n}){ext}")
        n += 1
    return path


def save_midi(midi: pretty_midi.PrettyMIDI, directory: str, stem: str) -> str:
    """保存して実際のパスを返す。書けない場合は OutputError。"""
    try:
        os.makedirs(directory, exist_ok=True)
        path = unique_path(directory, stem)
        midi.write(path)
    except OSError as e:
        raise OutputError(f"cannot write to {directory!r}: {e}", folder=directory) from e
    return path
