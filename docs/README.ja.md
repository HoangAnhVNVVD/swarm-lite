# swarm-lite

[English](../README.md) · [Tiếng Việt](README.vi.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md)

**安全ブレーキを備えた、軽量・依存ゼロの多言語 AI コーディング・オーケストレーター（純粋な Python 標準ライブラリ約 1,090 行）。**

重いフレームワークやデータベースなしに、**Windows UTF-8 環境**や**キャッシュ割引のない OpenAI 互換 API** で安全に LLM コーディングを行いたい開発者向けです。

---

## 主な特徴

- **0 トークン決定論的ルーター + Fast-Path:** 対象が明確な 1〜2 ファイルの単純タスクでは Planner LLM をスキップし、失敗時のみ自動昇格。
- **プロセス間 RPM バケット + ティア別セマフォ:** スライディングウィンドウ制御（Windows は `msvcrt`、POSIX はプロセス内フォールバック）。ロックを**解放してから sleep** するためデッドロックを回避。
- **BOM / CRLF / UTF-8 安全な `SEARCH/REPLACE` パッチャー:** ファイル単位ロック下で原子的に読み込み・照合・書き込み。非 UTF-8 ファイルを拒否し文字化けを防止。既存ファイルの全量上書きを禁止。
- **Compare-and-Restore `pre-image` ロールバック + Scope Lock:** パストラバーサル、シンボリックリンク、および `allowed_write` 外（デフォルトで `tests/` を保護）への書き込みを遮断。
- **多言語検証（`shell=False`）:** Python インプロセス `compile()`（`__pycache__` を汚さない）、`json.loads`、`node --check`、`tsc --noEmit`、`cargo check`、カスタム `--verify-cmd`（Windows `.cmd/.bat` は `COMSPEC` 経由、タイムアウト時は `taskkill /F /T`）。
- **厳格な `finish_reason` と推測防止:** `stop` 以外（または欠落）のレスポンスは**絶対に書き込まない**。`BLOCKED:` 出力で推測停止。`--strict` は `UNVERIFIED` をロールバック。

## クイックスタート

**Python 3.10+**（外部パッケージ不要）。

```bash
export SWARM_API_URL="https://api.openai.com/v1"
export OPENAI_API_KEY="your-key"

python -m unittest discover -s tests -v

python -m swarm_lite run \
  --repo /path/to/repo \
  --task "Fix discount calculation in calc.py" \
  --verify-cmd "python -m unittest test_app.py -q" \
  --strict
```

## ベンチマークと既知の制限

- **ユニットテスト:** `5/5 PASS`（Mock LLM）。
- **100 問シングルパス検証（`n=1`、60 RPM 上限）:** **`90/100 (90.0%)`**、`429` エラー `0` 件（`rolled_back: 8`、`finish=length: 2`）。
- **既知の制限（PR 歓迎）:**
  - `SEARCH/REPLACE` は厳密な行一致が必要（空白差は安全にロールバック）。
  - POSIX のプロセス間ロック（`fcntl.flock`）は未実装。
  - 読み取り専用スケルトンは現在 Python AST のみ対応。

詳細は [CONTRIBUTING.md](../CONTRIBUTING.md) を参照してください。

## ライセンス

[MIT](../LICENSE)
