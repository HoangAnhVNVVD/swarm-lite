"""checkpoint.py — Run-level snapshot for created files + per-patch pre-image rollback."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .patcher import compare_and_restore

_RUN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _safe_child(base: Path, rel: str) -> Path:
    if not rel or Path(rel).is_absolute():
        raise PermissionError(f"Absolute/empty path rejected in checkpoint: {rel}")
    base_real = os.path.realpath(str(base))
    cand_real = os.path.realpath(str(base / rel))
    if os.path.commonpath([base_real, cand_real]) != base_real:
        raise PermissionError(f"Path escape rejected in checkpoint: {rel}")
    return Path(cand_real)


def _check_run_id(run_id: str) -> str:
    if not _RUN_ID_RE.match(str(run_id or "")):
        raise ValueError(f"Invalid run_id: {run_id!r}")
    return run_id


def _run_git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )


def create_checkpoint(repo_root: Path, run_id: str, target_files: list[str]) -> dict[str, Any]:
    run_id = _check_run_id(run_id)
    snap_dir = repo_root / ".swarm" / "snapshots" / run_id
    snap_dir.mkdir(parents=True, exist_ok=True)
    r_git = _run_git(repo_root, "rev-parse", "--is-inside-work-tree")
    is_git = r_git.returncode == 0 and r_git.stdout.strip().lower() == "true"

    manifest: dict[str, Any] = {
        "run_id": run_id,
        "is_git": is_git,
        "existed": [],
        "created": [],
        "patches": [],
    }
    for rel in target_files:
        norm = Path(rel).as_posix()
        src = _safe_child(repo_root, norm)
        rel_clean = Path(os.path.relpath(str(src), os.path.realpath(str(repo_root)))).as_posix()
        if src.is_file():
            dst = _safe_child(snap_dir, rel_clean)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            manifest["existed"].append(rel_clean)
        else:
            manifest["created"].append(rel_clean)

    (snap_dir / "manifest.json").write_text(
        json.dumps({k: v for k, v in manifest.items() if k != "patches"}, ensure_ascii=False, indent=2),
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def rollback_patches(patches: list[dict[str, Any]]) -> list[str]:
    """Safely revert patches in reverse order using compare-and-restore."""
    actions: list[str] = []
    for rec in reversed(patches):
        name = Path(rec["path"]).name
        if compare_and_restore(rec):
            actions.append(f"reverted:{name}")
        else:
            actions.append(f"skipped_modified:{name}")
    return actions


def rollback_checkpoint(repo_root: Path, manifest: dict[str, Any], touched_files: list[str] | None = None) -> list[str]:
    if manifest.get("patches"):
        return rollback_patches(manifest["patches"])
    run_id = _check_run_id(manifest["run_id"])
    snap_dir = repo_root / ".swarm" / "snapshots" / run_id
    restored: list[str] = []
    for norm in sorted(set(manifest.get("existed") or [])):
        src = _safe_child(snap_dir, norm)
        dst = _safe_child(repo_root, norm)
        if src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            restored.append(f"restored:{norm}")
    for norm in sorted(set(manifest.get("created") or [])):
        dst = _safe_child(repo_root, norm)
        if dst.is_file():
            dst.unlink()
            restored.append(f"removed:{norm}")
    return restored
