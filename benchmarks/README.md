# `swarm-lite` 100-Problem Benchmark

Self-contained Python benchmark suite (**10 categories × 10 problems = 100 tasks**) used for the reported single-pass `n=1` result (**`90/100`**).

- `problems/C01..C10_*.json`: 100 task definitions (mixed English & Vietnamese prompts) with automated assertions.
- `results/bench100_swarm_lite.jsonl`: exact raw outcomes (`90 PASS`, `8 rolled_back`, `2 finish=length`, `0` HTTP `429`) rendered in [`../docs/bench100_replay.gif`](../docs/bench100_replay.gif).
- `run_bench.py`: stdlib-only runner to execute any subset locally (`python benchmarks/run_bench.py --dry-run` or `--limit 5`).

> **Note on reported `90/100` model IDs:** The original run used custom gateway aliases (`gemini-4-neon-xhigh`, `claude-opus-5.5-high`, `claude-sonnet-5.5-high`, `deepseek-v4.1-flash-1214`), not standard public OpenAI/Anthropic IDs. Token usage was not logged in `bench100_swarm_lite.jsonl`; `run_bench.py` now records `total_tokens` and `ms` per task.

## Category Breakdown (`90/100`)

| Category | Score | All 10 Tasks (`❌` = failed) |
|---|---:|---|
| `C01_algorithms` | `10/10` | `dijkstra`, `merge_intervals`, `topological_sort`, `LRUCache`, `UnionFind`, `Trie`, `lis`, `edit_distance`, `coin_change`, `MedianFinder` |
| `C02_data_structures` | `9/10` | `CircularBuffer`, `BiMap`, `VersionedKV`, `SparseVector`, `MinMaxStack`, ❌ `EventEmitter` (`#16 rolled_back`), `OrderedMultiDict`, `IntervalMap`, `PriorityQueue`, `RollingWindowStats` |
| `C03_parsing_text` | `8/10` | `evaluate`, ❌ `Version` (`#22 rolled_back`), ❌ `parse_csv` (`#24 finish=length`), `parse_ini`, `glob_match`, `parse_query`, `parse_markdown_table`, `parse_duration`, `render`, `parse_hunk_header` |
| `C04_vietnamese_utf8` | `9/10` | `bo_dau`, `slugify`, `chuan_hoa_nfc_lf`, `sap_xep_ten_vn`, `doc_so_vn`, `che_thong_tin_vn`, `word_wrap_utf8`, `kiem_tra_jsonl_utf8`, `dem_tu_vn`, ❌ `cat_ngan_an_toan` (`#45 rolled_back`) |
| `C05_bug_hunting` | `9/10` | `binary_search`, `append_item`, `deep_merge`, `remove_negatives`, `approx_equal`, `factorial`, `sort_numeric_strings`, `is_palindrome`, ❌ `rotate_list` (`#49 rolled_back`), `clamp` |
| `C06_security_hardening` | `8/10` | ❌ `safe_join` (`#53 finish=length`), `redact_secrets`, `html_escape`, `validate_argv`, `verify_hmac_sha256`, `is_safe_url`, `check_password_policy`, `safe_rel_members`, `build_select_where`, ❌ `sanitize_filename` (`#60 rolled_back`) |
| `C07_stdlib_systems` | `9/10` | `TokenBucket`, `CircuitBreaker`, `TTLCache`, `deep_merge`, `HashLedger`, `plan_waves`, `StateMachine`, `backoff_delays`, ❌ `fingerprint_error` (`#69 rolled_back`), `parse_flags` |
| `C08_math_finance` | `10/10` | `invoice_total`, `compound_interest`, `amortization_schedule`, `progressive_tax`, `stats_summary`, `percentile`, `matrix_mul`, `base62_encode`, `roman_to_int`, `simplify_fraction` |
| `C09_multi_file_contracts` | `9/10` | ❌ `User` (`#78 rolled_back`), `Money`, `Task`, `Token`, `Metric`, `Entry`, `Product`, `Rule`, `LogEvent`, `Booking` |
| `C10_adversarial_edge` | `9/10` | `flatten_json`, `unflatten_json`, `diff_dicts`, `chunk_items`, `dedupe_preserve_order`, `group_by_multi`, `top_k_frequent`, ❌ `find_cycles_directed` (`#98 rolled_back`), `validate_schema`, `idempotent_merge_ranges` |

> **Honest scope note:** This is an internal synthetic Python suite (mostly 1–2 files per task) — it is **not** SWE-bench and does not yet cover Rust/TypeScript/JavaScript repositories. Dummy strings like `sk-abcdef123456` and `Bearer abcdefgh12345` in `C06_security_hardening.json` are intentional test fixtures for `redact_secrets()`.

---

## Live Bug-Fix Run (Git Repo, Raw Output & Diff)

Executed with `python -m swarm_lite run --strict` on a fresh Git repository (`mini_shop/calc.py` + `test_calc.py`) using the custom gateway model aliases above:

- **Before (`python -m unittest test_calc.py -q`):** `FAILED (failures=1)` — `AssertionError: 155.0 != 148.5`
- **CLI stdout (`13,544 ms`, exit `0`):**
```json
{"run_id": "e8bc78ee", "status": "PASS", "total_tokens": 394}
```
- **Exact `git diff calc.py`:**
```diff
diff --git a/calc.py b/calc.py
index d412911..35082ba 100644
--- a/calc.py
+++ b/calc.py
@@ -5,6 +5,6 @@ def invoice_total(prices: list[float], discount_pct: float = 0.0, tax_pct: float
     if tax_pct < 0:
         raise ValueError("tax_pct negative")
     subtotal = sum(prices)
-    # BUG: tax applied before discount and subtracts flat discount instead of percentage
-    total = subtotal * (1 + tax_pct / 100.0) - discount_pct
+    discounted = subtotal * (1 - discount_pct / 100.0)
+    total = discounted * (1 + tax_pct / 100.0)
     return round(total, 2)
```
- **Journal summary (`.swarm/journal.jsonl`):** `fast_path: true`, `worker: "fast"`, `prompt_tokens: 303`, `completion_tokens: 91`, `reasoning_tokens: 0`, `finish_reason: "stop"`, verify `Ran 3 tests in 0.000s OK`.
- **Cost:** Gateway API does not return USD billing in response headers; exact dollar cost is `N/A` (total usage was `394` tokens).

---

## 5-Problem Baseline Ablation (`direct_fast_1shot` vs. `swarm-lite` full)

Same 5 tasks from `benchmarks/problems/`, isolated temp directories, `n=1`. `direct_fast_1shot` calls the `fast` model once returning a full file (no routing, no `SEARCH/REPLACE`, no rollback, no retry).

| Problem | `direct_fast_1shot` | `swarm-lite` full | Notes |
|---|---|---|---|
| `C01_algorithms_02` (new file) | `PASS` · `29.8s` · `423 tok` | `PASS` · `22.1s` · `1,474 tok` | Faster, `3.5×` tokens |
| `C02_data_structures_06` (new file) | `PASS` · `14.5s` · `709 tok` | `PASS` · `116.8s` · `12,708 tok` | Escalated (slow, `17.9×` tokens) |
| `C03_parsing_text_01` (new file) | `PASS` · `10.0s` · `1,225 tok` | `PASS` · `164.7s` · `23,751 tok` | Escalated (slow, `19.4×` tokens) |
| `C05_bug_hunting_01` (existing `sol.py`) | `PASS` · `14.8s` · `385 tok` | `PASS` · `11.2s` · `427 tok` | **Fast-Path win**: faster, `+11%` tokens |
| `C06_security_hardening_02` (new file) | `PASS` · `7.7s` · `550 tok` | `PASS` · `56.9s` · `4,094 tok` | Escalated (`7.4×` tokens) |
| **Total (5 tasks)** | **`5/5` · `76.8s` · `3,292 tok`** | **`5/5` · `371.7s` · `42,454 tok`** | **`4.8×` slower, `12.9×` tokens** |

> **Honest takeaway:** On targeted bug fixes in **existing files** (`calc.py`, `C05_bug_hunting_01`), `swarm-lite`'s Fast-Path is fast and nearly zero-overhead (`394–427` tokens). On **greenfield single-file tasks** where the file doesn't exist yet, Fast-Path does not trigger, so planner + judge escalation burned **`12.9×` more tokens** and **`4.8×` more wall-clock time** for the same `5/5` score. Cost in USD is `N/A` (custom gateway does not report dollar amounts).

