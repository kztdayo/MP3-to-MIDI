"""config.json の読み書き。

言語（i18n）・変換設定（core.config）・GUI の保存先などが 1 つのファイルを共有するため、
書き込みは「読み込み → キーを更新 → 書き戻し」で、他の機能のキーを消さないようにする。
"""
import json
import logging
import os

log = logging.getLogger("mp3midi.jsonstore")


def read_json(path: str) -> dict:
    """ファイルが無ければ {}。壊れている場合は警告を残して {} を返す（呼び出し側は初期値で動く）。"""
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log.warning("設定ファイルを読み込めませんでした（初期値で起動します）: %s (%s)", path, e)
        return {}
    if not isinstance(data, dict):
        log.warning("設定ファイルの形式が不正です（初期値で起動します）: %s", path)
        return {}
    return data


def update_json(path: str, values: dict) -> bool:
    """既存のキーを保ったまま values を反映する。書けなかった場合は警告を残して False。"""
    data = read_json(path)
    data.update(values)
    tmp = path + ".tmp"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except OSError as e:
        log.warning("設定ファイルを保存できませんでした: %s (%s)", path, e)
        return False
