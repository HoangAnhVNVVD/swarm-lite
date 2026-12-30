# Changelog

All notable changes to `swarm-lite` are documented here.

## [2.0.0] — 2026-12-30

First public open-source release (version number carried over from the private local v2 rewrite; there is no earlier public `v1.x` tag on GitHub).

### Included
- 5 zero-dependency stdlib modules (`router.py`, `patcher.py`, `checkpoint.py`, `verify.py`, `swarm.py`)
- Security hardening (`https://` check, redirect blocking, `RUN_ID` & path containment, `_scrub_env`, `_redact`, sensitive file filtering, `resume` ignoring stored `verify_cmd`)
- `pyproject.toml` (`pip install -e .`, `swarm-lite` CLI)
- GitHub Actions CI (`ubuntu-latest` + `windows-latest`, Python `3.10`, `3.12`, `3.13`)
- `SECURITY.md`, `CONTRIBUTING.md`, Issue & PR templates
- Internal 100-problem Python benchmark suite (`benchmarks/problems/C01..C10_*.json`), raw `bench100_swarm_lite.jsonl` (`90/100`), replay GIF, and `benchmarks/run_bench.py`
- Unit & security test suite (`tests/test_swarm_lite.py`)
