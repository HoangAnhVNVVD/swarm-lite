#!/usr/bin/env python3
"""Minimal reproducible runner for benchmarks/problems/C01..C10_*.json.

Uses only Python stdlib and calls swarm_lite.swarm.execute_run() against an
isolated temporary repo per problem, recording status, wall-clock ms, and tokens.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from swarm_lite.swarm import execute_run  # noqa: E402


def load_problems(prob_dir: Path, category: str | None = None, limit: int | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for fp in sorted(prob_dir.glob("*.json")):
        if category and not fp.stem.startswith(category):
            continue
        data = json.loads(fp.read_text(encoding="utf-8"))
        for it in data:
            it.setdefault("category", fp.stem)
            items.append(it)
    return items[:limit] if limit else items


def materialize_problem(repo: Path, item: dict[str, Any]) -> None:
    files = item.get("starter_files") or item.get("files") or item.get("setup_files") or {}
    if isinstance(files, dict):
        for rel, content in files.items():
            dst = repo / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(str(content), encoding="utf-8", newline="\n")
    test_code = item.get("test_code") or item.get("tests") or ""
    if test_code:
        tpath = repo / "test_bench.py"
        tpath.write_text(str(test_code), encoding="utf-8", newline="\n")


def main() -> int:
    ap = argparse.ArgumentParser(description="Reproducible runner for swarm-lite bench100")
    ap.add_argument("--category", default=None, help="Filter by category prefix, e.g. C01")
    ap.add_argument("--limit", type=int, default=None, help="Run only first N problems")
    ap.add_argument("--max-rpm", type=int, default=50)
    ap.add_argument("--out", default=str(ROOT / "benchmarks" / "results" / "run_local.jsonl"))
    ap.add_argument("--dry-run", action="store_true", help="List selected problems without calling any API")
    args = ap.parse_args()

    prob_dir = ROOT / "benchmarks" / "problems"
    items = load_problems(prob_dir, category=args.category, limit=args.limit)
    print(f"Loaded {len(items)} problem(s) from {prob_dir}")

    if args.dry_run:
        for i, it in enumerate(items, 1):
            print(f"  {i:>3}. {it['id']} [{it['category']}]")
        return 0

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    passed = 0

    with out_path.open("w", encoding="utf-8", newline="\n") as out_f:
        for i, it in enumerate(items, 1):
            task = str(it.get("prompt") or it.get("task") or "")
            t0 = time.monotonic()
            status = "ERR"
            tokens = 0
            try:
                with tempfile.TemporaryDirectory() as td:
                    repo = Path(td)
                    materialize_problem(repo, it)
                    vcmd = "python -m unittest test_bench.py -q" if (repo / "test_bench.py").is_file() else None
                    res = execute_run(repo, task, verify_cmd=vcmd, max_rpm=args.max_rpm, strict=True)
                    status = res.get("status", "ERR")
                    tokens = int(res.get("total_tokens", 0))
            except Exception as exc:
                status = f"ERR:{exc}"
            ms = int((time.monotonic() - t0) * 1000)
            ok = status == "PASS"
            passed += int(ok)
            rec = {"id": it["id"], "category": it["category"], "pass": ok, "status": status, "ms": ms, "total_tokens": tokens}
            out_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out_f.flush()
            print(f"[{i}/{len(items)}] {it['id']}: {status} ({ms}ms, {tokens} tok)")

    print(f"DONE: {passed}/{len(items)} PASS -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
