# MP3 → MIDI 変換ツール

MP3（WAV・FLAC・OGGも可）を、機械学習モデル（Spotify の [basic-pitch](https://github.com/spotify/basic-pitch)）で **MIDI（.mid）** に変換する、Windows向けのデスクトップアプリです。耳コピの下書きとして、音符データ（和音を含む）を自動で起こします。変換はすべてローカルで行い、音声を外部へ送信しません。

> 出力は「下書き」です。単音の楽器やピアノはかなり使えますが、楽器が重なるミックス音源は手直し前提です。

GitHub:https://github.com/kztdayo/MP3-TO-MIDI

<img width="803" height="1015" alt="image" src="https://github.com/user-attachments/assets/beef8e69-a7f5-4c36-9dae-3163a73ba404" />

[![ダウンロード数](https://img.shields.io/github/downloads/kztdayo/MP3-TO-MIDI/total?label=Downloads)](https://github.com/kztdayo/MP3-TO-MIDI/releases)


## 機能

* MP3 / WAV / FLAC / OGG の読み込み（ドラッグ&ドロップ・複数ファイル対応）
* 和音を含む MIDI への変換、複数ファイルの一括変換
* 感度（オンセット / フレーム）・最短音長・音域・テンポの指定と、プリセット
* 進捗表示とキャンセル（変換中も画面は固まりません）
* 変換結果のプレビュー（ピアノロール表示、MIDI 再生）
* 設定の自動保存、日本語 / English の切り替え
* 任意機能: Demucs によるパート分離（ボーカル・ベース・その他を別トラックにして 1 ファイルに出力）

## 実行方法（開発環境）

Python 3.10 以上が必要です（動作確認は Python 3.14 / Windows 11）。

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install --no-deps basic-pitch==0.4.0
python main.py
```

`basic-pitch` だけ `--no-deps` で入れるのは、Windows では TensorFlow（2.15 未満）を要求する一方、TensorFlow が新しい Python に対応していないためです。このツールは basic-pitch 同梱の ONNX モデルを `onnxruntime` で動かすので、TensorFlow は不要です。

exe を作る場合は `build.bat` を実行します（`dist\MP3toMIDI.exe` ができます）。

## インストーラー

`make-setup.bat` を実行すると、セットアップ `MP3toMIDI-setup.exe` ができます。セットアップを起動し、画面に従って（同意 → オプション → インストール先 → インストール）進めてください。

* インストール先 PC に Python 3.10 以上（tkinter 付き）とインターネット接続が必要です。セットアップがライブラリを取得し、その PC で `MP3toMIDI.exe` をビルドするため、時間がかかります。
* 既定のインストール先は `%LOCALAPPDATA%\Programs\MP3-TO-MIDI` です。デスクトップのショートカットと、「設定 > アプリ」への登録（アンインストール用）も行います。
* アンインストールは「設定 > アプリ」から、またはインストール先の `MP3toMIDI-uninstaller.exe` で行います。設定とログは削除されますが、変換した MIDI ファイルは削除されません。

## 使い方

1. 起動します。
2. 音声ファイルをウィンドウへドラッグ&ドロップするか、「追加...」で選びます（複数可）。
3. 必要に応じて出力フォルダ（「参照...」）と設定を調整します。
4. 「変換開始」を押します。進捗が表示され、「キャンセル」でいつでも中止できます。
5. 完了するとピアノロールが表示されます。「再生」で確認し、「フォルダを開く」で出力先を開けます。
6. 出力された `.mid` を DAW や楽譜ソフトで開いて手直しします。

### 保存先

初期設定では、デスクトップの `MP3-TO-MIDI` フォルダに、入力ファイルと同じ名前の `.mid` で保存されます。同名のファイルがある場合は上書きせず、`名前 (1).mid` のように連番を付けます。

設定とログは `%APPDATA%\MP3-TO-MIDI\`（`config.json`、`logs\app.log`）に保存されます。ヘルプメニューからログフォルダを開けます。

### 設定項目

| 項目 | 範囲 | 初期値 | 効果 |
| --- | --- | --- | --- |
| オンセット感度 | 0.1〜0.9 | 0.5 | 下げると音の始まりを拾いやすくなるが、誤検出も増える |
| フレーム感度 | 0.1〜0.9 | 0.3 | 下げると音が長く伸びる。上げると短く切れる |
| 最短音長 | 30〜1000 ms | 127 | これより短いノートを捨てる。ノイズ除去に効く |
| 音域 | C0〜C8 | 指定なし | 範囲外の音を無視する |
| テンポ | 20〜300 BPM | 120 | 出力 MIDI のテンポ。音の長さ自体は変えず、テンポ表示だけが変わる |
| ピッチベンドを複数チャンネルに分ける | on / off | off | 重なった音にもピッチベンドを付けられるが、トラック（楽器）が増える |
| パート分離（Demucs） | on / off | off | 分離してから変換する（要 Demucs） |

プリセット（「標準」「ピアノ・ギター」「歌声・単音」）の値は出発点の案です。実際の音源で調整してください。

### パート分離（任意）

Demucs（PyTorch）は大きく重いため、本体には含めていません。使う場合は開発環境で `pip install demucs` を行ってください（exe では使えません）。未導入ならチェックボックスは自動的に無効になります。分離した場合、ボーカル・ベース・その他が別トラックになり、ドラムは既定で変換しません。

### コマンドライン版

```powershell
python cli.py song.mp3 other.wav -o out --onset 0.6 --min-length 150
```

## トラブルシューティング

| 症状 | 対処方法 |
| --- | --- |
| 「音を検出できませんでした」と表示される | オンセット感度・フレーム感度を下げてください。無音のファイルでも表示されます。 |
| 「ファイルを開けませんでした」と表示される | ファイルが存在するか、壊れていないかを確認してください。バッチ変換では、そのファイルだけスキップして続行します。 |
| 「ffmpegが必要です」と表示される | `pip install imageio-ffmpeg` を実行するか、ffmpeg を導入して PATH に追加してください。 |
| 余分な音が多い | オンセット感度を上げる、最短音長を長くする、音域を絞る、プリセットを試す。 |
| 再生しても音が出ない / 音色が簡素 | 再生は Windows 標準の MIDI 音源（GS Wavetable Synth）を使う簡易確認用です。DAW で開いて確認してください。 |
| その他の不具合 | `%APPDATA%\MP3-TO-MIDI\logs\app.log` を確認してください（ヘルプ → 詳細ログ で DEBUG に切り替え可能）。 |

## 使用上の注意

* 個人制作のツールです。利用は自己責任で行ってください。
* **個人利用が前提です。** 変換元の楽曲や、変換して得た MIDI を、権利者の許可なく公開・配布しないでください。著作権法を守って利用してください。
* 自分で作った音源や、利用する権利のある音源を対象としています。
* 楽譜（五線譜）への自動清書、ドラムの完全な採譜、テンポ・拍子の自動推定は行いません（テンポは手動指定です）。

## テスト

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

## 使用ライブラリ

* [basic-pitch](https://github.com/spotify/basic-pitch) — 採譜モデル（Apache License 2.0）
* [onnxruntime](https://github.com/microsoft/onnxruntime) — モデルの実行
* [pretty_midi](https://github.com/craffel/pretty-midi) / [librosa](https://librosa.org/) — MIDI の生成・音声処理
* [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) — FFmpeg の同梱（音声のデコード）
* [tkinterdnd2](https://github.com/Eliav2/tkinterdnd2) — ドラッグ&ドロップ
* [Demucs](https://github.com/facebookresearch/demucs) — パート分離（任意）
* tkinter — GUI
* [PyInstaller](https://pyinstaller.org/) — 実行ファイルの作成
