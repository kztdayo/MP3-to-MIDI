"""独自例外。GUI/CLI はこのクラスだけを捕捉し、`message_key` からユーザー向け文言を引く。

ユーザー向けの文言（strings.py）と、ログに残す技術的な詳細（`detail`）は分けて持つ。
`params` は文言中の {file} などに埋め込む値。
"""


class ConvertError(Exception):
    message_key = "err_generic"

    def __init__(self, detail: str = "", **params):
        super().__init__(detail or self.message_key)
        self.detail = detail
        self.params = params


class AudioLoadError(ConvertError):
    """ファイルが無い・読めない・対応外の形式。バッチ変換ではそのファイルだけスキップする。"""
    message_key = "err_audio_load"


class DependencyError(ConvertError):
    """ffmpeg など必要なものが見つからない。変換を開始しない。"""
    message_key = "err_dependency"


class ModelLoadError(ConvertError):
    message_key = "err_model_load"


class TooLargeError(ConvertError):
    """メモリ不足（MemoryError）を包む。"""
    message_key = "err_memory"


class EmptyResultError(ConvertError):
    """ノートが 0 件。空の .mid は保存しない。"""
    message_key = "err_empty"


class OutputError(ConvertError):
    message_key = "err_output"


class SeparationError(ConvertError):
    message_key = "err_separation"


class CancelledError(ConvertError):
    message_key = "err_cancelled"
