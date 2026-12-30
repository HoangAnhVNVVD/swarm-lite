"""verify.py — In-process Python compile(), Windows .cmd COMSPEC, taskkill on timeout, strict gate."""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any

BLOCKED_RE = re.compile(r"^\s*(?:```[a-zA-Z0-9_-]*\s*)?BLOCKED\s*:\s*(.+)", re.I | re.S)
PLACEHOLDER_PATTERNS = [
    re.compile(r"#\s*\.\.\.\s*(?:unchanged|existing|rest)", re.I),
    re.compile(r"/\*\s*(?:existing|unchanged)\s+code\s*\*/", re.I),
    re.compile(r"\bTODO\s*:\s*implement\b", re.I),
]
UNCHECKED_ALLOWLIST = {".md", ".txt"}


_SHELL_META_RE = re.compile(r"[&|><^%!]")


def check_blocked(text: str) -> str | None:
    m = BLOCKED_RE.match(text or "")
    if not m:
        return None
    lines = m.group(1).strip().splitlines()
    return lines[0][:240] if lines else "unspecified"


def check_placeholder(text: str) -> str | None:
    for pat in PLACEHOLDER_PATTERNS:
        m = pat.search(text or "")
        if m:
            return m.group(0)
    return None


def _scrub_env() -> dict[str, str]:
    """Drop API keys/tokens/secrets from child verification subprocesses."""
    drop = ("KEY", "TOKEN", "SECRET", "PASSWORD")
    return {k: v for k, v in os.environ.items() if not any(tok in k.upper() for tok in drop)}


def _win_resolve_cmd(parts: list[str]) -> list[str]:
    if not parts:
        return parts
    for tok in parts:
        if _SHELL_META_RE.search(tok):
            raise ValueError(f"Unsafe shell metacharacter rejected in verify command token: {tok!r}")
    exe = shutil.which(parts[0]) or parts[0]
    if os.name == "nt" and exe.lower().endswith((".cmd", ".bat")):
        comspec = os.environ.get("COMSPEC", "cmd.exe")
        return [comspec, "/d", "/s", "/c", exe, *parts[1:]]
    return [exe, *parts[1:]]


def _run_killable(parts: list[str], cwd: Path, timeout: int = 120) -> tuple[int, str]:
    cmd = _win_resolve_cmd(parts)
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        shell=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_scrub_env(),
    )
    try:
        out, _ = proc.communicate(timeout=timeout)
        return int(proc.returncode or 0), out or ""
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
        else:
            proc.kill()
        try:
            out, _ = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            out = ""
        return -1, (out or "") + f"\n[TIMEOUT after {timeout}s]"


def verify_file_inproc(repo_root: Path, rel_path: str) -> dict[str, Any]:
    """Fast per-file syntax check without dirtying __pycache__."""
    p = repo_root / rel_path
    if not p.is_file():
        return {"status": "FAIL", "detail": f"missing file: {rel_path}"}
    ext = p.suffix.lower()
    if ext == ".py":
        try:
            src = p.read_text(encoding="utf-8-sig")
            compile(src, rel_path, "exec")
            return {"status": "PASS", "detail": "py compile OK"}
        except Exception as e:
            return {"status": "FAIL", "detail": f"{type(e).__name__}: {e}"}
    if ext == ".json":
        try:
            json.loads(p.read_text(encoding="utf-8-sig"))
            return {"status": "PASS", "detail": "json OK"}
        except Exception as e:
            return {"status": "FAIL", "detail": f"JSONDecodeError: {e}"}
    if ext in (".js", ".mjs", ".cjs") and shutil.which("node"):
        code, out = _run_killable(["node", "--check", "--", rel_path], repo_root, timeout=30)
        return {"status": "PASS" if code == 0 else "FAIL", "detail": out[-800:]}
    if ext in UNCHECKED_ALLOWLIST:
        return {"status": "PASS", "detail": "doc allowlisted"}
    return {"status": "UNVERIFIED", "detail": f"no per-file checker for {ext}"}


def run_verify(repo_root: Path, files: list[str], verify_cmd: str | None = None) -> dict[str, Any]:
    """Run per-file checks + project-level command (cargo/tsc/--verify-cmd)."""
    for rel in files:
        if Path(rel).suffix.lower() in (".py", ".json", ".js", ".mjs", ".cjs"):
            r = verify_file_inproc(repo_root, rel)
            if r["status"] == "FAIL":
                return {"status": "FAIL", "cmd": f"inproc:{rel}", "code": 1, "detail": r["detail"]}

    if verify_cmd:
        parts = shlex.split(verify_cmd, posix=(os.name != "nt"))
        code, out = _run_killable(parts, repo_root, timeout=120)
        tail = "\n".join(out.splitlines()[-40:])
        return {"status": "PASS" if code == 0 else "FAIL", "cmd": verify_cmd, "code": code, "detail": tail}

    exts = {Path(f).suffix.lower() for f in files}
    if ".rs" in exts and (repo_root / "Cargo.toml").is_file() and shutil.which("cargo"):
        code, out = _run_killable(["cargo", "check"], repo_root, timeout=120)
        return {"status": "PASS" if code == 0 else "FAIL", "cmd": "cargo check", "code": code, "detail": "\n".join(out.splitlines()[-40:])}
    if (exts & {".ts", ".tsx"}) and (repo_root / "tsconfig.json").is_file() and shutil.which("tsc"):
        code, out = _run_killable(["tsc", "--noEmit"], repo_root, timeout=120)
        return {"status": "PASS" if code == 0 else "FAIL", "cmd": "tsc --noEmit", "code": code, "detail": "\n".join(out.splitlines()[-40:])}

    if files and all(Path(f).suffix.lower() in ({".py", ".json", ".js", ".mjs", ".cjs"} | UNCHECKED_ALLOWLIST) for f in files):
        return {"status": "PASS", "cmd": "per-file", "code": 0, "detail": "OK"}

    return {"status": "UNVERIFIED", "cmd": "", "code": -1, "detail": "No project checker; pass --verify-cmd"}
