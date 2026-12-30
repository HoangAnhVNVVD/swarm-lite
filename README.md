# swarm-lite

[![tests](https://github.com/HoangAnhVNVVD/swarm-lite/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/HoangAnhVNVVD/swarm-lite/actions/workflows/test.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![python: 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)

[English](README.md) · [Tiếng Việt](docs/README.vi.md) · [简体中文](docs/README.zh.md) · [日本語](docs/README.ja.md) · [한국어](docs/README.ko.md) · [Español](docs/README.es.md)

**A lean, zero-dependency multi-language AI coding orchestrator with safety brakes — built in ~1,090 lines of pure Python stdlib.**

Designed for developers who want reliable LLM-assisted coding on real repositories (especially **Windows UTF-8** and **OpenAI-compatible APIs without prompt-cache discounts**) without heavy frameworks, databases, or blind file overwrites.

<p align="center">
  <img src="docs/bench100_replay.gif" alt="swarm-lite 100-problem benchmark replay (1 to 100)" width="860" />
  <br />
  <sub><em>Real 100-problem benchmark replay (90/100 PASS, n=1). Full suite &amp; raw JSONL in <a href="benchmarks/README.md">benchmarks/</a>.</em></sub>
</p>

## Quick Start

Requires **Python 3.10+** (zero third-party packages; optional `pip install -e .` exposes the `swarm-lite` CLI).

```bash
# 1. Configure any OpenAI-compatible endpoint & key (see .env.example)
export SWARM_API_URL="https://api.openai.com/v1"
export OPENAI_API_KEY="your-key"

# PowerShell (Windows):
$env:SWARM_API_URL = "https://api.openai.com/v1"
$env:OPENAI_API_KEY = "your-key"

# 2. Run unit tests (mocked LLM — 0 API tokens)
python -m unittest discover -s tests -v

# 3. Run a task on a target repository (always use a clean Git branch)
python -m swarm_lite run \
  --repo /path/to/repo \
  --task "Fix discount calculation in calc.py" \
  --verify-cmd "python -m unittest test_app.py -q" \
  --strict

# 4. Inspect or resume
python -m swarm_lite status --repo /path/to/repo
python -m swarm_lite resume --repo /path/to/repo --verify-cmd "python -m unittest test_app.py -q" --strict
```

> **Security & data flow:** Read [SECURITY.md](SECURITY.md) before pointing `swarm-lite` at a real repository (exactly what leaves your machine, prompt-injection caveats, and rollback limits).

---

## Why `swarm-lite`?

Most small agent scripts fail in predictable ways: they overwrite entire files blindly, ignore Windows CRLF/BOM encodings, hit `429` rate limits across parallel workers, silently write truncated outputs, or report `PASS` without checking anything.

`swarm-lite` stays small (5 core modules, **0 pip dependencies**) and focuses on mechanical safety around the models:

- **0-token deterministic router + Fast-Path:** skips the planner LLM when the target 1–2 files are explicitly named and simple; automatically promotes to planner/stronger worker on failure.
- **Cross-process RPM bucket + per-tier semaphores:** sliding-window rate limiter (`msvcrt` file lock on Windows, in-process fallback on POSIX) that releases locks *before* sleeping.
- **BOM / CRLF / UTF-8-safe `SEARCH/REPLACE` patcher:** atomic `read + match + write` under a per-file lock; refuses non-UTF-8 files to prevent mojibake; refuses full-file overwrites on existing files.
- **Compare-and-restore `pre-image` rollback + Scope Lock:** rejects path traversal, symlinks/reparse points, and writes outside `allowed_write` (including `tests/` unless targeted).
- **Multi-language verifier (`shell=False`):** in-process Python `compile()` (no `__pycache__` clutter), `json.loads`, `node --check`, `tsc --noEmit`, `cargo check`, or custom `--verify-cmd` (resolves Windows `.cmd/.bat` via `COMSPEC` + `taskkill /F /T` on timeout).
- **Strict finish-reason & anti-guess guards:** any non-`stop` `finish_reason` (or missing `finish_reason`) **never writes to disk**; `BLOCKED:` stops guessing; `--strict` rolls back `UNVERIFIED` stacks.

## Architecture (5 Core Modules)

<p align="center">
  <img src="docs/demo.svg" alt="swarm-lite conceptual workflow demo" width="820" />
  <br />
  <sub><em>Conceptual workflow animation (simulation only — illustrates Fast-Path, atomic rollback, and tier escalation).</em></sub>
</p>

```text
User Task
   │
   ▼
router.py     ── 0-token pick_files() + classify_task() + RPM bucket + SSE client
   │             (Fast-Path skips planner when 1–2 simple files match)
   ▼
checkpoint.py ── snapshot & compare-and-restore rollback manifest
   │
   ▼
swarm.py      ── plan → read-only halo skeletons → parallel workers → selective retry
   │             (writes atomic .swarm/state.json & journal.jsonl)
   ▼
patcher.py    ── per-file locked SEARCH/REPLACE (preserves BOM/EOL) + Scope Lock
   │
   ▼
verify.py     ── in-proc py/json check + node/tsc/cargo/--verify-cmd (--strict)
```

| File | Responsibility |
|---|---|
| `swarm_lite/router.py` | 0-token routing, OpenAI-compatible SSE client, cross-process RPM limiter, per-tier semaphores |
| `swarm_lite/patcher.py` | BOM/EOL-safe `SEARCH/REPLACE`, atomic writes with Windows AV retry, path/scope lock |
| `swarm_lite/checkpoint.py` | Snapshot for new files & reverse compare-and-restore rollback |
| `swarm_lite/verify.py` | `BLOCKED:` / placeholder guards, in-proc Python/JSON checks, `shell=False` project verifier |
| `swarm_lite/swarm.py` | CLI (`run`, `resume`, `status`), read-only halo context, per-file retry, judge review |

## Model Tiers & Execution Flow

Every task flows through deterministic guards first, then routes to the cheapest tier that fits the task's complexity (`swarm_lite/router.py`). All model IDs, keys, token caps, and concurrency limits are configurable via environment variables (see `.env.example`).

| Tier / Role | Default Model | Env Vars (Model / Key) | `max_tokens` | Concurrency | Thinking | When It Runs |
|---|---|---|---|---|---|---|
| **Layer 0 — Router & Guards** | *0-token Python* | — | `0` | In-proc / file lock | — | Always runs first: `pick_files()`, `classify_task()`, `route_task()`, Fast-Path check, RPM bucket, Scope Lock |
| **Fast Worker (`fast`)** | `gpt-4.1-nano` | `SWARM_FAST_MODEL` / `SWARM_FAST_KEY` | `8192` | `6` | Off (`SWARM_FAST_DISABLE_THINKING=1`) | Fast-Path single simple non-`.rs`/`.ts`/`.tsx` file on first attempt (`prior_fails == 0`) |
| **Strong Worker (`strong`)** | `gpt-4.1-mini` | `SWARM_WORKER_MODEL` / `SWARM_WORKER_KEY` | `24000` | `6` | On | Multi-file tasks, `.rs`/`.ts`/`.tsx` files, any retry (`prior_fails >= 1`), and default **Judge** (`max_tokens=4096`) when not `heavy` |
| **Planner (`planner`)** | `gpt-4.1` | `SWARM_PLANNER_MODEL` / `SWARM_PLANNER_KEY` | `32000` | `1` | On | Skipped on Fast-Path; runs when `files` are unclear, `complexity >= 0.30`, or task needs multi-file contract planning |
| **Heavy (`heavy`)** | `gpt-4.1` | `SWARM_HEAVY_MODEL` / `SWARM_HEAVY_KEY` | `32000` | `1` | On | Escalation for Planner & Judge when `complexity >= 0.65`, `> 3` files, or `prior_fails >= 2` |
| **Layer 4 — Verify & Rollback** | *0-token Local* | `--verify-cmd`, `--strict` | `0` | Local | — | Always runs last: `BLOCKED:` / placeholder check, `compile()` / `json.loads` / `node --check` / `tsc` / `cargo`, compare-and-restore rollback on failure |

> **Note on default models vs. `90/100` benchmark:** `gpt-4.1`, `gpt-4.1-mini`, and `gpt-4.1-nano` are **placeholder defaults** for OpenAI-compatible compatibility. The internal `90/100` benchmark was run through a **custom gateway with non-standard model aliases** (not public OpenAI/Anthropic IDs):
> - `planner`: `gemini-4-neon-xhigh` · `heavy`: `claude-opus-5.5-high` · `strong`: `claude-sonnet-5.5-high` · `fast`: `deepseek-v4.1-flash-1214`
>
> Override any slot via `SWARM_*_MODEL` in your environment.
>
> **Routing rule (summary):**
> - **Fast-Path:** `1–2` explicitly matched files + `complexity < 0.30` + `prior_fails == 0` → skips Planner & Judge (`planner=None`, `judge=None`).
> - **Escalation:** `prior_fails >= 1` switches Worker to `strong`; `prior_fails >= 2` or `complexity >= 0.65` or `> 3` files escalates Planner & Judge to `heavy`.
> - **Key fallback:** each role checks `<ROLE>_KEY` → `SWARM_API_KEY` → `OPENAI_API_KEY` → `<ROLE>_KEY_FILE`.
> - **Parallelism:** up to `max_workers=3` threads per batch, bounded by each role's semaphore and the shared `GlobalRPMBucket`.

## Honest Benchmarks & Limitations

From internal testing (`n=1` single-pass run, Python-focused 100-problem suite using the 4-model setup listed above, **0% prompt cache discount**, `60 RPM` cap — see [`benchmarks/`](benchmarks/README.md) for all 100 problem definitions and raw `bench100_swarm_lite.jsonl` results):

- **Unit & security tests:** `12/12 PASS` (mocked LLM covering Fast-Path escalation, BOM/CRLF/cp1252/scope lock, sibling-prefix escape, truncated `finish_reason`, HTTPS/redirect blocking, `RUN_ID` containment, env scrubbing, secret redaction, sensitive file filter, `resume` verify-cmd trust boundary, Windows `.cmd` via `COMSPEC`, in-proc compile).
- **100-problem single-pass benchmark:** **`90/100 (90.0%)`**, `0` HTTP `429` errors (`rolled_back: 8`, `finish=length: 2`). Reproducible runner: [`benchmarks/run_bench.py`](benchmarks/run_bench.py) (`--dry-run`, `--limit`).

| Category | Score | All 10 Tasks (`❌` = failed) |
|---|---:|---|
| **C01 Algorithms** | `10/10` | `dijkstra`, `merge_intervals`, `topological_sort`, `LRUCache`, `UnionFind`, `Trie`, `lis`, `edit_distance`, `coin_change`, `MedianFinder` |
| **C02 Data Structures** | `9/10` | `CircularBuffer`, `BiMap`, `VersionedKV`, `SparseVector`, `MinMaxStack`, ❌ `EventEmitter` (`#16 rolled_back`), `OrderedMultiDict`, `IntervalMap`, `PriorityQueue`, `RollingWindowStats` |
| **C03 Parsing & Text** | `8/10` | `evaluate`, ❌ `Version` (`#22 rolled_back`), ❌ `parse_csv` (`#24 finish=length`), `parse_ini`, `glob_match`, `parse_query`, `parse_markdown_table`, `parse_duration`, `render`, `parse_hunk_header` |
| **C04 Vietnamese UTF-8** | `9/10` | `bo_dau`, `slugify`, `chuan_hoa_nfc_lf`, `sap_xep_ten_vn`, `doc_so_vn`, `che_thong_tin_vn`, `word_wrap_utf8`, `kiem_tra_jsonl_utf8`, `dem_tu_vn`, ❌ `cat_ngan_an_toan` (`#45 rolled_back`) |
| **C05 Bug Hunting** | `9/10` | `binary_search`, `append_item`, `deep_merge`, `remove_negatives`, `approx_equal`, `factorial`, `sort_numeric_strings`, `is_palindrome`, ❌ `rotate_list` (`#49 rolled_back`), `clamp` |
| **C06 Security Hardening** | `8/10` | ❌ `safe_join` (`#53 finish=length`), `redact_secrets`, `html_escape`, `validate_argv`, `verify_hmac_sha256`, `is_safe_url`, `check_password_policy`, `safe_rel_members`, `build_select_where`, ❌ `sanitize_filename` (`#60 rolled_back`) |
| **C07 Stdlib & Systems** | `9/10` | `TokenBucket`, `CircuitBreaker`, `TTLCache`, `deep_merge`, `HashLedger`, `plan_waves`, `StateMachine`, `backoff_delays`, ❌ `fingerprint_error` (`#69 rolled_back`), `parse_flags` |
| **C08 Math & Finance** | `10/10` | `invoice_total`, `compound_interest`, `amortization_schedule`, `progressive_tax`, `stats_summary`, `percentile`, `matrix_mul`, `base62_encode`, `roman_to_int`, `simplify_fraction` |
| **C09 Multi-File Contracts** | `9/10` | ❌ `User` (`#78 rolled_back`), `Money`, `Task`, `Token`, `Metric`, `Entry`, `Product`, `Rule`, `LogEvent`, `Booking` |
| **C10 Adversarial & Edge** | `9/10` | `flatten_json`, `unflatten_json`, `diff_dicts`, `chunk_items`, `dedupe_preserve_order`, `group_by_multi`, `top_k_frequent`, ❌ `find_cycles_directed` (`#98 rolled_back`), `validate_schema`, `idempotent_merge_ranges` |
- **Known limits (PRs welcome!):**
  - `SEARCH/REPLACE` requires exact line matching — minor whitespace drift causes a safe `rolled_back` rather than a partial edit.
  - Cross-process RPM lock uses `msvcrt` on Windows; POSIX currently falls back to in-process rate limiting.
  - Read-only halo skeletons currently parse Python AST only (Rust/TS/JS rely on planner contract).
  - Independent multi-language benchmarks (Rust/TS/JS) are not included yet.

See [CONTRIBUTING.md](CONTRIBUTING.md) for priority PR ideas.

## Security, Changelog & License

- **Security & data flow:** [SECURITY.md](SECURITY.md)
- **Changelog:** [CHANGELOG.md](CHANGELOG.md) *(first public release is `v2.0.0`, carried over from the private local rewrite)*
- **License:** [MIT](LICENSE)
