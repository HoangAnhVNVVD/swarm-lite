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

## モデル階層とルーティング

| 階層 / 役割 | デフォルトモデル | 環境変数（Model / Key） | `max_tokens` | 並列数 | Thinking | 実行条件 |
|---|---|---|---|---|---|---|
| **Layer 0 — ルーター & ガード** | *Python 0 トークン* | — | `0` | プロセス内 / ファイルロック | — | 常に最初に実行：`pick_files()`、`classify_task()`、`route_task()`、Fast-Path 判定、RPM 制御、Scope Lock |
| **高速 Worker（`fast`）** | `gpt-4.1-nano` | `SWARM_FAST_MODEL` / `SWARM_FAST_KEY` | `8192` | `6` | オフ（`SWARM_FAST_DISABLE_THINKING=1`） | Fast-Path で `.rs`/`.ts`/`.tsx` 以外の単一・単純ファイルの初回実行（`prior_fails == 0`） |
| **強力 Worker（`strong`）** | `gpt-4.1-mini` | `SWARM_WORKER_MODEL` / `SWARM_WORKER_KEY` | `24000` | `6` | オン | 複数ファイル、`.rs`/`.ts`/`.tsx`、リトライ時（`prior_fails >= 1`）、および非 `heavy` 時の既定 **Judge**（`max_tokens=4096`） |
| **Planner（`planner`）** | `gpt-4.1` | `SWARM_PLANNER_MODEL` / `SWARM_PLANNER_KEY` | `32000` | `1` | オン | Fast-Path 時はスキップ；対象が不明確・`complexity >= 0.30`・複数ファイル計画時に実行 |
| **Heavy（`heavy`）** | `gpt-4.1` | `SWARM_HEAVY_MODEL` / `SWARM_HEAVY_KEY` | `32000` | `1` | オン | `complexity >= 0.65`、ファイル数 `> 3`、または `prior_fails >= 2` で Planner / Judge が昇格 |
| **Layer 4 — 検証 & ロールバック** | *ローカル 0 トークン* | `--verify-cmd`、`--strict` | `0` | ローカル | — | 常に最後に実行：`BLOCKED:` / プレースホルダー検査、`compile()` / `json.loads` / `node --check` / `tsc` / `cargo`、失敗時は compare-and-restore |

> **デフォルトモデルと `90/100` ベンチマーク構成:** `gpt-4.1` / `gpt-4.1-mini` / `gpt-4.1-nano` は OpenAI 互換 API 向けの**プレースホルダー**です。内部 `90/100` ベンチマークは以下 4 モデルで計測しました：
> - `planner`: `gemini-4-neon-xhigh` · `heavy`: `claude-opus-5.5-high` · `strong`: `claude-sonnet-5.5-high` · `fast`: `deepseek-v4.1-flash-1214`
>
> `SWARM_*_MODEL` で任意のモデル ID を指定してください。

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
