"""CLI 版（テスト・バッチ用）。例:  python cli.py song.mp3 other.wav -o out --onset 0.6"""
import argparse
import os
import sys
import threading

from core.config import ConvertConfig, load_config, note_choices
from core.pipeline import ConvertPipeline
from strings import error_text, tr
from utils.errors import ConvertError
from utils.logger import setup_logging
from utils.appinfo import default_output_dir


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="MP3 → MIDI converter (basic-pitch)")
    p.add_argument("inputs", nargs="+", help="入力ファイル（MP3/WAV/FLAC/OGG）")
    p.add_argument("-o", "--output-dir", default=None, help="出力フォルダ（既定: デスクトップの MP3-TO-MIDI）")
    p.add_argument("--config", default=None, help="設定 JSON のパス（省略時は保存済みの設定）")
    p.add_argument("--onset", type=float, dest="onset_threshold", help="onset_threshold 0.1〜0.9")
    p.add_argument("--frame", type=float, dest="frame_threshold", help="frame_threshold 0.1〜0.9")
    p.add_argument("--min-length", type=float, dest="minimum_note_length", help="最短音長 ms 30〜1000")
    p.add_argument("--min-note", choices=note_choices(), help="音域の下限（例 C2）")
    p.add_argument("--max-note", choices=note_choices(), help="音域の上限（例 C6）")
    p.add_argument("--tempo", type=float, dest="midi_tempo", help="出力 MIDI のテンポ BPM 20〜300")
    p.add_argument("--multiple-pitch-bends", action="store_true", default=None)
    p.add_argument("--separate", action="store_true", dest="use_separation", default=None,
                   help="Demucs でパート分離してから変換")
    p.add_argument("--keep-drums", action="store_false", dest="exclude_drums", default=None,
                   help="分離時にドラムのパートも変換する")
    p.add_argument("--debug", action="store_true", help="詳細ログ")
    return p


def make_config(args) -> ConvertConfig:
    cfg = load_config(args.config)
    for key in ("onset_threshold", "frame_threshold", "minimum_note_length", "min_note", "max_note",
                "midi_tempo", "multiple_pitch_bends", "use_separation", "exclude_drums"):
        value = getattr(args, key, None)
        if value is not None:
            setattr(cfg, key, value)
    if args.debug:
        cfg.log_level = "DEBUG"
    return cfg


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    cfg = make_config(args)
    setup_logging(cfg.log_level)

    bad = cfg.validate()
    if bad:
        print(tr("invalid_setting_msg", names=", ".join(tr("p_" + b) for b in bad)), file=sys.stderr)
        return 2

    out_dir = args.output_dir or default_output_dir()
    last = {"line": ""}

    def on_progress(index, total, fraction, stage):
        line = f"[{index + 1}/{total}] {tr(stage)} {fraction * 100:3.0f}%"
        if line != last["line"]:
            print("\r" + line.ljust(60), end="", flush=True)
            last["line"] = line

    cancel = threading.Event()
    try:
        batch = ConvertPipeline().run_batch(args.inputs, cfg, out_dir, on_progress=on_progress, cancel=cancel)
    except ConvertError as e:
        print("\n" + error_text(e), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        cancel.set()
        print("\n" + tr("status_cancelled"))
        return 130
    print()
    for item in batch.items:
        name = os.path.basename(item.source)
        if item.result:
            r = item.result
            print(f"OK  {name} -> {r.output_path}  ({r.note_count} notes, {r.elapsed:.1f}s)")
        else:
            print("NG  " + tr("err_line", name=name, message=error_text(item.error)).replace("\n", " "))
    return 0 if not batch.failed else 1


if __name__ == "__main__":
    sys.exit(main())
