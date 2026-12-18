"""basic-pitch のラッパー。

basic_pitch.inference.predict() は進捗もキャンセルも受け付けない一括呼び出しなので、
その内部（run_inference / predict）と同じ手順を窓（約 2 秒）単位で自前で回し、
窓ごとに進捗通知とキャンセル確認を行う。使うのは basic-pitch 0.4.0 の公開関数・定数のみ
（requirements.txt で固定）。
"""
import logging
import threading
from typing import Callable, List, Optional, Tuple

import numpy as np

from core.config import ConvertConfig
from utils.errors import CancelledError, ModelLoadError

log = logging.getLogger("mp3midi.transcribe")

# (開始秒, 終了秒, MIDI ノート番号, 強さ 0〜1, ピッチベンド列 or None) — basic-pitch の note_events と同じ形
NoteEvent = Tuple[float, float, int, float, Optional[List[int]]]


class Transcriber:
    _model = None
    _lock = threading.Lock()

    @classmethod
    def _load_model(cls):
        """モデルは初回だけ読み込んで使い回す。"""
        with cls._lock:
            if cls._model is not None:
                return cls._model
            try:
                import logging as _logging
                # basic-pitch が import 時に出す「TensorFlow がありません」等の警告は、ONNX 利用では無関係
                root = _logging.getLogger()
                prev = root.level
                root.setLevel(_logging.ERROR)
                try:
                    from basic_pitch import ICASSP_2022_MODEL_PATH
                    from basic_pitch.inference import Model
                finally:
                    root.setLevel(prev)
                log.info("採譜モデルを読み込み中: %s", ICASSP_2022_MODEL_PATH)
                cls._model = Model(ICASSP_2022_MODEL_PATH)
            except Exception as e:
                raise ModelLoadError(f"{type(e).__name__}: {e}") from e
            return cls._model

    def run(self, wav_path: str, cfg: ConvertConfig,
            on_progress: Optional[Callable[[float], None]] = None,
            cancel: Optional[threading.Event] = None) -> List[NoteEvent]:
        model = self._load_model()
        try:
            import basic_pitch.note_creation as infer
            from basic_pitch.constants import (ANNOTATIONS_FPS, AUDIO_N_SAMPLES, AUDIO_SAMPLE_RATE, FFT_HOP)
            from basic_pitch.inference import get_audio_input, unwrap_output
        except Exception as e:
            raise ModelLoadError(f"{type(e).__name__}: {e}") from e

        n_overlapping_frames = 30
        overlap_len = n_overlapping_frames * FFT_HOP
        hop_size = AUDIO_N_SAMPLES - overlap_len

        outputs = {"note": [], "onset": [], "contour": []}
        total = None
        original_length = 0
        for i, (window, _, original_length) in enumerate(get_audio_input(wav_path, overlap_len, hop_size)):
            if cancel is not None and cancel.is_set():
                raise CancelledError("cancelled during inference")
            if total is None:
                # generator は最初の窓で元の長さが分かる。窓の数は run_inference の分割と同じ式
                total = max(1, -(-(original_length + overlap_len // 2) // hop_size))
            for key, value in model.predict(window).items():
                outputs[key].append(value)
            if on_progress:
                on_progress(min(1.0, (i + 1) / total))

        if not outputs["note"]:
            return []
        unwrapped = {
            key: unwrap_output(np.concatenate(outputs[key]), original_length, n_overlapping_frames)
            for key in outputs
        }
        min_note_len = int(np.round(cfg.minimum_note_length / 1000 * (AUDIO_SAMPLE_RATE / FFT_HOP)))
        _, events = infer.model_output_to_notes(
            unwrapped,
            onset_thresh=cfg.onset_threshold,
            frame_thresh=cfg.frame_threshold,
            min_note_len=min_note_len,
            min_freq=cfg.min_hz,
            max_freq=cfg.max_hz,
            multiple_pitch_bends=cfg.multiple_pitch_bends,
            midi_tempo=cfg.midi_tempo,
        )
        # numpy 型を素の Python 型にそろえる（後段・テストで扱いやすくする）
        return [(float(s), float(e), int(p), float(a), [int(b) for b in bends] if bends else None)
                for s, e, p, a, bends in events]
