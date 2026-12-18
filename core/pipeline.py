"""読み込み → （任意で分離）→ 採譜 → 後処理 → 保存 を順に呼ぶオーケストレータ。

GUI には依存しない。進捗はコールバック、キャンセルは threading.Event 風のフラグ（is_set()）で受け渡す。
進捗コールバックは `on_progress(fraction, stage_key)`:
  fraction  … このファイル 1 つの中での進み具合 0.0〜1.0
  stage_key … strings.py の工程名キー（stage_load / stage_separate / stage_transcribe / stage_save）
"""
import logging
import os
import tempfile
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional

import pretty_midi

from core import audio_loader, midi_builder
from core.config import ConvertConfig
from core.separator import Separator
from core.transcriber import Transcriber
from utils.errors import (AudioLoadError, CancelledError, ConvertError, DependencyError,
                          ModelLoadError, SeparationError, TooLargeError)

log = logging.getLogger("mp3midi.pipeline")

ProgressFn = Callable[[float, str], None]


@dataclass
class ConvertResult:
    source: str
    output_path: str
    note_count: int
    duration: float          # 入力音声の長さ（秒）
    elapsed: float           # 変換にかかった時間（秒）
    midi: pretty_midi.PrettyMIDI = field(repr=False, default=None)


@dataclass
class BatchItem:
    source: str
    result: Optional[ConvertResult] = None
    error: Optional[ConvertError] = None


@dataclass
class BatchResult:
    items: List[BatchItem] = field(default_factory=list)
    cancelled: bool = False

    @property
    def succeeded(self) -> List[ConvertResult]:
        return [i.result for i in self.items if i.result]

    @property
    def failed(self) -> List[BatchItem]:
        return [i for i in self.items if i.error]


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise CancelledError("cancelled")


class ConvertPipeline:
    def __init__(self, transcriber: Optional[Transcriber] = None, separator: Optional[Separator] = None):
        self.transcriber = transcriber or Transcriber()
        self.separator = separator or Separator()

    # ------------------------------------------------------------------ 1 ファイル
    def run(self, path: str, cfg: ConvertConfig, out_dir: str,
            on_progress: Optional[ProgressFn] = None, cancel=None) -> ConvertResult:
        def report(fraction, stage):
            if on_progress:
                on_progress(max(0.0, min(1.0, fraction)), stage)

        name = os.path.basename(path)
        started = time.perf_counter()
        log.info("変換開始: %s", name)
        log.info("パラメータ: %s", cfg.to_dict())
        try:
            # 一時ファイルは with を抜ける時に（キャンセル・失敗でも）必ず削除される
            with tempfile.TemporaryDirectory(prefix="mp3midi_") as work:
                _check(cancel)
                midi, duration = (self._run_separated if cfg.use_separation else self._run_plain)(
                    path, cfg, work, report, cancel)
                _check(cancel)
                report(0.0, "stage_save")
                stem = os.path.splitext(name)[0]
                out_path = midi_builder.save_midi(midi, out_dir, stem)
                report(1.0, "stage_save")
        except MemoryError as e:
            raise TooLargeError(f"MemoryError: {e}", file=name) from e

        elapsed = time.perf_counter() - started
        notes = midi_builder.count_notes(midi)
        log.info("変換完了: %s -> %s / ノート数 %d / 音声 %.1f秒 / 処理 %.1f秒",
                 name, out_path, notes, duration, elapsed)
        return ConvertResult(path, out_path, notes, duration, elapsed, midi)

    def _run_plain(self, path, cfg, work, report, cancel):
        report(0.0, "stage_load")
        audio = audio_loader.load_audio(path, work, cancel=cancel)
        report(1.0, "stage_load")
        events = self.transcriber.run(audio.wav_path, cfg,
                                      lambda f: report(0.1 + 0.8 * f, "stage_transcribe"), cancel)
        log.info("検出ノート数（後処理前）: %d", len(events))
        return midi_builder.build_midi(events, cfg), audio.duration

    def _run_separated(self, path, cfg, work, report, cancel):
        if not self.separator.available():
            raise SeparationError("demucs is not installed")
        report(0.0, "stage_load")
        audio = audio_loader.load_audio(path, work, sample_rate=44100, channels=2, cancel=cancel)
        report(0.05, "stage_separate")
        parts = self.separator.run(audio.wav_path, os.path.join(work, "demucs"), cancel)
        if cfg.exclude_drums:
            parts.pop("drums", None)
        names = sorted(parts)
        per_part = {}
        for i, part in enumerate(names):
            _check(cancel)
            base = 0.55 + 0.4 * i / len(names)
            span = 0.4 / len(names)
            log.info("パート %s を採譜中", part)
            per_part[part] = self.transcriber.run(
                parts[part], cfg, lambda f, b=base, s=span: report(b + s * f, "stage_transcribe"), cancel)
        return midi_builder.build_midi_multitrack(per_part, cfg), audio.duration

    # ------------------------------------------------------------------ 複数ファイル
    def run_batch(self, paths: List[str], cfg: ConvertConfig, out_dir: str,
                  on_progress: Optional[Callable[[int, int, float, str], None]] = None,
                  on_item: Optional[Callable[[int, int, BatchItem], None]] = None,
                  cancel=None) -> BatchResult:
        """順に変換する。1 ファイルの失敗は記録して次へ進む。

        ffmpeg / モデルの不備はどのファイルでも同じ結果になるため、バッチ全体を中止して例外を送出する。
        `on_progress(index, total, fraction, stage_key)` の index は 0 始まり。
        """
        result = BatchResult()
        total = len(paths)
        for index, path in enumerate(paths):
            if cancel is not None and cancel.is_set():
                result.cancelled = True
                break
            item = BatchItem(path)
            try:
                item.result = self.run(
                    path, cfg, out_dir,
                    (lambda f, s, i=index: on_progress(i, total, f, s)) if on_progress else None,
                    cancel)
            except CancelledError:
                result.cancelled = True
                log.info("中止しました: %s", os.path.basename(path))
                break
            except (DependencyError, ModelLoadError) as e:
                log.error("変換を中断します: %s", e.detail or e.message_key, exc_info=True)
                raise
            except ConvertError as e:
                item.error = e
                log.error("変換に失敗: %s — %s: %s", os.path.basename(path),
                          type(e).__name__, e.detail or e.message_key)
                if not isinstance(e, AudioLoadError):
                    log.debug("詳細", exc_info=True)
            result.items.append(item)
            if on_item:
                on_item(index, total, item)
        return result
