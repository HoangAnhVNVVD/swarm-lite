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
