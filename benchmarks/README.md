# `swarm-lite` 100-Problem Benchmark

Self-contained Python benchmark suite (**10 categories × 10 problems = 100 tasks**) used for the reported single-pass `n=1` result (**`90/100`**).

- `problems/C01..C10_*.json`: 100 task definitions (mixed English & Vietnamese prompts) with automated assertions.
- `results/bench100_swarm_lite.jsonl`: exact raw outcomes (`90 PASS`, `8 rolled_back`, `2 finish=length`, `0` HTTP `429`) rendered in [`../docs/bench100_replay.gif`](../docs/bench100_replay.gif).

## Category Breakdown (`90/100`)

| Category | Score | Focus | Failed IDs |
|---|---:|---|---|
| `C01_algorithms` | `10/10` | Algorithms (`dijkstra`, `merge_intervals`, …) | — |
| `C02_data_structures` | `9/10` | Data structures (`CircularBuffer`, `BiMap`, …) | `C02_data_structures_06` (`rolled_back`) |
| `C03_parsing_text` | `8/10` | Parsing & text (`evaluate`, `Version`, …) | `C03_parsing_text_02` (`rolled_back`), `C03_parsing_text_03` (`finish=length`) |
| `C04_vietnamese_utf8` | `9/10` | Vietnamese Unicode (`bo_dau`, `slugify`, …) | `C04_vietnamese_utf8_10` (`rolled_back`) |
| `C05_bug_hunting` | `9/10` | Targeted bug fixes (`binary_search`, mutable defaults, …) | `C05_bug_hunting_09` (`rolled_back`) |
| `C06_security_hardening` | `8/10` | Security (`safe_join`, `redact_secrets`, …) | `C06_security_hardening_01` (`finish=length`), `C06_security_hardening_10` (`rolled_back`) |
| `C07_stdlib_systems` | `9/10` | Stdlib systems (`TokenBucket`, `CircuitBreaker`, …) | `C07_stdlib_systems_09` (`rolled_back`) |
| `C08_math_finance` | `10/10` | Math & finance (`invoice_total`, `compound_interest`, …) | — |
| `C09_multi_file_contracts` | `9/10` | Multi-file contracts (`core.py` → `service.py`, …) | `C09_multi_file_contracts_01` (`rolled_back`) |
| `C10_adversarial_edge` | `9/10` | Adversarial edge cases (`flatten_json`, `unflatten_json`, …) | `C10_adversarial_edge_08` (`rolled_back`) |

> **Honest scope note:** This is an internal synthetic Python suite (mostly 1–2 files per task) — it is **not** SWE-bench and does not yet cover Rust/TypeScript/JavaScript repositories. Dummy strings like `sk-abcdef123456` and `Bearer abcdefgh12345` in `C06_security_hardening.json` are intentional test fixtures for `redact_secrets()`.
