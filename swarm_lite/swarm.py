"""swarm.py — Minimal CLI orchestrator: Fast-Path, read_halo, SEARCH/REPLACE patcher, per-file retry, cost/time caps."""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .checkpoint import create_checkpoint, rollback_patches
from .patcher import apply_update, compare_and_restore, parse_search_replace, safe_resolve
from .router import GlobalRPMBucket, call_llm, pick_files, route_task
from .verify import check_blocked, check_placeholder, run_verify, verify_file_inproc

_SECRET_SCRUB_RE = re.compile(r"(?:sk-[A-Za-z0-9_-]{16,}|Bearer\s+\S+)", re.I)
_SENSITIVE_NAME_RE = re.compile(
    r"(?:^\.env(?:\..+)?$|\.key$|_key\.txt$|\.pem$|\.p12$|\.pfx$|^id_rsa|^id_ed25519|^credentials|^secrets\.|\.netrc$|\.npmrc$|\.pypirc$)",
    re.I,
)


def _redact(text: str) -> str:
    return _SECRET_SCRUB_RE.sub("[REDACTED]", text or "")


def _is_sensitive_path(rel_path: str) -> bool:
    name = Path(rel_path).name
    if name.lower() == ".env.example":
        return False
    return bool(_SENSITIVE_NAME_RE.search(name))

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

CODE_FENCE_RE = re.compile(r"```[a-zA-Z0-9_-]*\r?\n([\s\S]*?)```")
_JOURNAL_LOCK = threading.Lock()


def _extract_json(text: str) -> Any:
    m = re.search(r"\{[\s\S]*\}|\[[\s\S]*\]", text)
    if not m:
        raise ValueError("No JSON found in LLM output")
    return json.loads(m.group(0))


def _extract_code(text: str) -> str:
    m = CODE_FENCE_RE.search(text)
    return (m.group(1) if m else text).strip() + "\n"


def _repo_tree(repo_root: Path, limit: int = 100) -> list[str]:
    skip = {".git", ".swarm", "node_modules", "target", "__pycache__", ".venv", "venv"}
    out: list[str] = []
    for p in sorted(repo_root.rglob("*")):
        if any(part in skip for part in p.parts):
            continue
        if p.is_file() and not _is_sensitive_path(p.name):
            out.append(p.relative_to(repo_root).as_posix())
            if len(out) >= limit:
                break
    return out


def _py_skeleton(path: Path, max_lines: int = 40) -> str:
    try:
        src = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(src)
    except Exception:
        return ""
    lines: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = [a.arg for a in node.args.args]
            lines.append(f"def {node.name}({', '.join(args)})")
        elif isinstance(node, ast.ClassDef):
            lines.append(f"class {node.name}:")
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    args = [a.arg for a in sub.args.args]
                    lines.append(f"  def {sub.name}({', '.join(args)})")
    return "\n".join(lines[:max_lines])


def _read_halo_context(repo_root: Path, repo_tree: list[str], target_files: list[str]) -> str:
    """Read-only skeletons of tests and sibling Python files (NEVER in allowed_write)."""
    tset = {Path(t).as_posix().casefold() for t in target_files}
    halo: list[str] = []
    for rel in repo_tree:
        if rel.casefold() in tset:
            continue
        if rel.lower().endswith(".py") and ("test" in rel.lower() or Path(rel).parent == Path(target_files[0]).parent):
            sk = _py_skeleton(repo_root / rel)
            if sk:
                halo.append(f"### READ-ONLY SKELETON: {rel}\n{sk}")
        if len(halo) >= 4:
            break
    return "\n\n".join(halo)


def _append_journal(repo_root: Path, event: dict[str, Any]) -> None:
    sw = repo_root / ".swarm"
    sw.mkdir(parents=True, exist_ok=True)
    rec = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **event}
    line = json.dumps(rec, ensure_ascii=False) + "\n"
    with _JOURNAL_LOCK:
        with (sw / "journal.jsonl").open("a", encoding="utf-8", newline="\n") as f:
            f.write(line)


def _save_state(repo_root: Path, state: dict[str, Any]) -> None:
    sw = repo_root / ".swarm"
    sw.mkdir(parents=True, exist_ok=True)
    p = sw / "state.json"
    tmp = sw / f"state.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    for i in range(4):
        try:
            os.replace(tmp, p)
            return
        except PermissionError:
            if i == 3:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.05)


def _plan_tasks(
    repo_root: Path,
    task: str,
    tree: list[str],
    planner_model: str,
    bucket: GlobalRPMBucket,
    neg_mem: list[str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    sys_p = (
        'Output ONLY valid JSON: {"contract": "shared interfaces/signatures", '
        '"tasks": [{"file": "rel/path", "instruction": "exact change"}]}. '
        "Never invent nonexistent files unless creating a new file."
    )
    usr_p = f"REPO TREE:\n{chr(10).join(tree) or '(empty)'}\n\nTASK:\n{task}"
    if neg_mem:
        usr_p += "\n\nPREVIOUS ERRORS (DO NOT REPEAT):\n" + "\n".join(neg_mem[-6:])
    try:
        res = call_llm(planner_model, sys_p, usr_p, bucket=bucket, temperature=0.2)
    except Exception:
        fallback = "strong" if planner_model == "planner" else "planner"
        res = call_llm(fallback, sys_p, usr_p, bucket=bucket, temperature=0.2)
    obj = _extract_json(res["text"])
    contract = str(obj.get("contract") or "") if isinstance(obj, dict) else ""
    items = obj.get("tasks") if isinstance(obj, dict) else obj
    if not isinstance(items, list) or not items:
        raise ValueError("Planner returned empty tasks list")
    plan = []
    for x in items:
        raw_rel = str(x["file"])
        rel = Path(raw_rel).as_posix()
        if Path(raw_rel).is_absolute() or ".." in Path(rel).parts or _is_sensitive_path(rel):
            raise PermissionError(f"Planner proposed forbidden/unsafe path: {raw_rel}")
        plan.append({"file": rel, "instruction": str(x["instruction"]), "contract": contract})
    return plan, res.get("usage") or {}


def _run_worker_item(
    repo_root: Path,
    item: dict[str, Any],
    allowed_write: set[str],
    halo_ctx: str,
    worker_model: str,
    bucket: GlobalRPMBucket,
    neg_mem: list[str],
) -> dict[str, Any]:
    rel = Path(item["file"]).as_posix()
    if _is_sensitive_path(rel):
        return {"file": rel, "ok": False, "error": f"Refused sensitive file: {rel}", "usage": {}}
    try:
        target = safe_resolve(repo_root, rel, allowed_write)
    except PermissionError as e:
        return {"file": rel, "ok": False, "error": str(e), "usage": {}}
    existed = target.is_file()

    if existed:
        try:
            cur = target.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as e:
            return {"file": rel, "ok": False, "error": f"Non-UTF8 file refused: {e}", "usage": {}}
        sys_p = (
            "Edit ONLY the target file using one or more exact SEARCH/REPLACE blocks:\n"
            "<<<<<<< SEARCH\nexact existing lines\n=======\nreplacement lines\n>>>>>>> REPLACE\n"
            "RULE: Do NOT guess missing symbols or rewrite unrelated code. If ambiguous, output ONLY: BLOCKED: <reason>"
        )
    else:
        cur = ""
        sys_p = (
            "Create the new file inside a single code fence. "
            "RULE: Do NOT guess missing symbols. If ambiguous, output ONLY: BLOCKED: <reason>"
        )

    usr_p = f"FILE: {rel}\nINSTRUCTION: {item['instruction']}\n"
    if item.get("contract"):
        usr_p += f"SHARED CONTRACT:\n{item['contract']}\n"
    if halo_ctx:
        usr_p += f"\n{halo_ctx}\n"
    if cur:
        usr_p += f"\nCURRENT CONTENT:\n```\n{cur}\n```"
    if neg_mem:
        usr_p += "\n\nPREVIOUS ERRORS TO FIX:\n" + "\n".join(neg_mem[-6:])

    res = call_llm(worker_model, sys_p, usr_p, bucket=bucket, temperature=0.1)
    usage = res.get("usage") or {}
    blk = check_blocked(res["text"])
    if blk:
        return {"file": rel, "ok": False, "blocked": blk, "usage": usage, "finish_reason": res.get("finish_reason")}

    blocks = parse_search_replace(res["text"]) if existed else None
    full_code = None if existed else _extract_code(res["text"])

    check_txt = "\n".join(r for _, r in blocks) if blocks else (full_code or "")
    ph = check_placeholder(check_txt)
    if ph:
        return {"file": rel, "ok": False, "error": f"Placeholder detected: {ph}", "usage": usage, "finish_reason": res.get("finish_reason")}

    try:
        patch_rec = apply_update(repo_root, rel, allowed_write, blocks, full_code)
    except Exception as e:
        return {"file": rel, "ok": False, "error": str(e), "usage": usage, "finish_reason": res.get("finish_reason")}

    vfile = verify_file_inproc(repo_root, rel)
    if vfile["status"] == "FAIL":
        compare_and_restore(patch_rec)
        return {"file": rel, "ok": False, "error": f"Per-file verify failed: {vfile['detail']}", "usage": usage, "finish_reason": res.get("finish_reason")}

    return {"file": rel, "ok": True, "patch": patch_rec, "usage": usage, "finish_reason": res.get("finish_reason")}


def _judge_changes(
    repo_root: Path,
    task: str,
    files: list[str],
    ver: dict[str, Any],
    judge_model: str,
    bucket: GlobalRPMBucket,
) -> dict[str, Any]:
    snippets = []
    allowed_set = {Path(f).as_posix() for f in files}
    for rel in files[:6]:
        if _is_sensitive_path(rel):
            continue
        try:
            p = safe_resolve(repo_root, rel, allowed_set)
        except PermissionError:
            continue
        if p.is_file():
            snippets.append(f"### {rel}\n```\n{p.read_text(encoding='utf-8-sig', errors='replace')[:3000]}\n```")
    sys_p = 'Output ONLY valid JSON: {"approve": true|false, "reason": "short reason"}. Reject ONLY on clear contract violation, broken logic, or incomplete implementation.'
    usr_p = f"TASK: {task}\nVERIFY: {ver['status']} ({ver.get('detail','')[:400]})\n\n" + "\n".join(snippets)
    res = call_llm(judge_model, sys_p, usr_p, bucket=bucket, temperature=0.0, max_tokens=4096)
    try:
        obj = _extract_json(res["text"])
        return {"approve": bool(obj.get("approve", True)), "reason": str(obj.get("reason", ""))[:240], "model": judge_model, "usage": res.get("usage") or {}, "finish_reason": res.get("finish_reason")}
    except Exception:
        return {"approve": True, "reason": "judge_parse_fallback", "model": judge_model, "usage": res.get("usage") or {}, "finish_reason": res.get("finish_reason")}


def execute_run(
    repo_root: Path,
    task: str,
    *,
    verify_cmd: str | None = None,
    max_rpm: int = 50,
    strict: bool = False,
    no_fast_path: bool = False,
    max_tokens_budget: int = 200000,
    max_wallclock: int = 600,
    resume_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    t_start = time.monotonic()
    repo_root = repo_root.resolve()
    bucket = GlobalRPMBucket(max_rpm=max_rpm)
    run_id = (resume_state or {}).get("run_id") or uuid.uuid4().hex[:8]
    tree = _repo_tree(repo_root)

    neg_mem: list[str] = list((resume_state or {}).get("neg_mem") or [])
    total_tokens = int((resume_state or {}).get("total_tokens") or 0)
    plan: list[dict[str, Any]] | None = (resume_state or {}).get("plan")
    picked = [] if no_fast_path else pick_files(task, tree)
    route = route_task(task, picked if picked else ([x["file"] for x in plan] if plan else []), prior_fails=0)

    if plan is None:
        if route["fast_path"] and picked:
            plan = [{"file": f, "instruction": task, "contract": ""} for f in picked]
        else:
            plan, p_usage = _plan_tasks(repo_root, task, tree, route["planner"] or "planner", bucket, neg_mem)
            total_tokens += int(p_usage.get("total_tokens", 0))
            route = route_task(task, [x["file"] for x in plan], prior_fails=0)

    def _run_batch(cur_plan: list[dict[str, Any]], cur_route: dict[str, Any]) -> dict[str, Any]:
        nonlocal total_tokens
        files = [x["file"] for x in cur_plan]
        allowed_write = set(files)
        halo_ctx = _read_halo_context(repo_root, tree, files)
        create_checkpoint(repo_root, run_id, files)
        pending = list(cur_plan)
        patches_by_file: dict[str, dict[str, Any]] = {}

        for attempt in range(2):
            if (time.monotonic() - t_start) > max_wallclock or total_tokens > max_tokens_budget:
                restored = rollback_patches(list(patches_by_file.values()))
                return {"status": "budget_exceeded", "restored": restored}

            w_model = "strong" if attempt > 0 else cur_route["worker"]
            results: list[dict[str, Any]] = []
            with ThreadPoolExecutor(max_workers=cur_route["max_workers"]) as pool:
                futs = [pool.submit(_run_worker_item, repo_root, item, allowed_write, halo_ctx, w_model, bucket, neg_mem) for item in pending]
                for fut in as_completed(futs):
                    results.append(fut.result())

            for r in results:
                total_tokens += int((r.get("usage") or {}).get("total_tokens", 0))
            _append_journal(repo_root, {"run_id": run_id, "event": "worked", "attempt": attempt, "worker": w_model, "fast_path": cur_route["fast_path"], "results": [{k: v for k, v in r.items() if k != "patch"} for r in results]})

            blocked = [r for r in results if r.get("blocked")]
            if blocked:
                rollback_patches(list(patches_by_file.values()))
                return {"status": "blocked", "blocked": blocked}

            failed_items = []
            for r in results:
                if r["ok"]:
                    patches_by_file[r["file"]] = r["patch"]
                else:
                    neg_mem.append(f"{r['file']}: {r.get('error', 'failed')}")
                    failed_items.extend([it for it in pending if it["file"] == r["file"]])
            if not failed_items:
                break
            pending = failed_items
        else:
            restored = rollback_patches(list(patches_by_file.values()))
            return {"status": "rolled_back", "restored": restored, "last_error": "\n".join(neg_mem[-4:])}

        ver = run_verify(repo_root, files, verify_cmd=verify_cmd)
        _append_journal(repo_root, {"run_id": run_id, "event": "verify", "verify": ver})
        if ver["status"] == "FAIL" or (ver["status"] == "UNVERIFIED" and strict):
            neg_mem.append(f"verify({ver['cmd']}): {ver['detail'][-300:]}")
            restored = rollback_patches(list(patches_by_file.values()))
            return {"status": "rolled_back", "restored": restored, "last_error": ver["detail"][-600:], "verify": ver}

        if cur_route.get("judge"):
            j_res = _judge_changes(repo_root, task, files, ver, cur_route["judge"], bucket)
            total_tokens += int((j_res.get("usage") or {}).get("total_tokens", 0))
            _append_journal(repo_root, {"run_id": run_id, "event": "judge", "judge": j_res})
            if not j_res.get("approve", True):
                neg_mem.append(f"judge: {j_res.get('reason', '')}")
                restored = rollback_patches(list(patches_by_file.values()))
                return {"status": "rolled_back", "restored": restored, "last_error": j_res.get("reason", ""), "judge": j_res}
            return {"status": ver["status"], "verify": ver, "judge": j_res, "patches": list(patches_by_file.values())}

        return {"status": ver["status"], "verify": ver, "patches": list(patches_by_file.values())}

    res = _run_batch(plan, route)
    if res["status"] == "rolled_back" and route["fast_path"] and total_tokens <= max_tokens_budget:
        plan, p_usage = _plan_tasks(repo_root, task, tree, "planner", bucket, neg_mem)
        total_tokens += int(p_usage.get("total_tokens", 0))
        route = route_task(task, [x["file"] for x in plan], prior_fails=1)
        res = _run_batch(plan, route)

    state: dict[str, Any] = {
        "schema_version": 2,
        "run_id": run_id,
        "task": _redact(task),
        "plan": plan,
        "route": route,
        "neg_mem": [_redact(x) for x in neg_mem[-10:]],
        "total_tokens": total_tokens,
        "status": res["status"],
    }
    for k in ("verify", "judge", "blocked", "restored", "last_error"):
        if k in res:
            val = res[k]
            state[k] = _redact(val) if isinstance(val, str) else val
    _save_state(repo_root, state)
    return state


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="swarm-lite", description="Zero-dependency multi-language coding orchestrator with safety brakes")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pr = sub.add_parser("run")
    pr.add_argument("--task", required=True)
    pr.add_argument("--repo", default=".")
    pr.add_argument("--verify-cmd", default=None)
    pr.add_argument("--max-rpm", type=int, default=50)
    pr.add_argument("--strict", action="store_true")
    pr.add_argument("--no-fast-path", action="store_true")
    pr.add_argument("--max-tokens", type=int, default=200000)
    pr.add_argument("--max-wallclock", type=int, default=600)

    pres = sub.add_parser("resume")
    pres.add_argument("--repo", default=".")
    pres.add_argument("--verify-cmd", default=None, help="Explicit verify command (never trusted from state.json)")
    pres.add_argument("--max-rpm", type=int, default=50)
    pres.add_argument("--strict", action="store_true")

    pst = sub.add_parser("status")
    pst.add_argument("--repo", default=".")

    args = ap.parse_args(argv)
    repo = Path(args.repo).resolve()

    if args.cmd == "status":
        sp = repo / ".swarm" / "state.json"
        print(sp.read_text(encoding="utf-8") if sp.is_file() else "NO STATE (.swarm/state.json not found)")
        return 0

    if args.cmd == "resume":
        sp = repo / ".swarm" / "state.json"
        if not sp.is_file():
            print("ERROR: .swarm/state.json not found", file=sys.stderr)
            return 1
        st = json.loads(sp.read_text(encoding="utf-8-sig"))
        out = execute_run(repo, st["task"], verify_cmd=args.verify_cmd, max_rpm=args.max_rpm, strict=args.strict, resume_state=st)
    else:
        out = execute_run(
            repo, args.task, verify_cmd=args.verify_cmd, max_rpm=args.max_rpm,
            strict=args.strict, no_fast_path=args.no_fast_path,
            max_tokens_budget=args.max_tokens, max_wallclock=args.max_wallclock,
        )

    print(json.dumps({"run_id": out["run_id"], "status": out["status"], "total_tokens": out.get("total_tokens", 0)}, ensure_ascii=False))
    return 0 if out["status"] in ("PASS", "UNVERIFIED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
