"""patcher.py — Atomic per-file lock (read+match+write), BOM/EOL-safe SEARCH/REPLACE, pre-image, scope lock."""
from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path
from typing import Any

_FILE_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()

SR_RE = re.compile(
    r"<<<<<<<\s*SEARCH\r?\n([\s\S]*?)\r?\n=======\r?\n([\s\S]*?)\r?\n>>>>>>>\s*REPLACE",
)


def _get_lock(path: Path) -> threading.Lock:
    key = os.path.realpath(str(path)).casefold()
    with _LOCKS_GUARD:
        if key not in _FILE_LOCKS:
            _FILE_LOCKS[key] = threading.Lock()
        return _FILE_LOCKS[key]


def _is_reparse_or_link(p: Path) -> bool:
    if p.is_symlink():
        return True
    if os.name == "nt" and p.exists():
        import ctypes
        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(p))
        if attrs != -1 and (attrs & 0x0400):
            return True
    return False


def safe_resolve(repo_root: Path, rel_path: str, allowed_write: set[str]) -> Path:
    """Reject traversal, symlinks/reparse points, and writes outside allowed_write."""
    root_real = os.path.realpath(str(repo_root))
    cand_real = os.path.realpath(str(repo_root / rel_path))
    if os.path.commonpath([root_real, cand_real]) != root_real:
        raise PermissionError(f"Path escape rejected: {rel_path}")
    cand = Path(cand_real)
    for parent in [cand, *cand.parents]:
        if _is_reparse_or_link(parent):
            raise PermissionError(f"Symlink/reparse point rejected: {parent}")
        if os.path.realpath(str(parent)) == root_real:
            break
    rel_norm = Path(os.path.relpath(cand_real, root_real)).as_posix().casefold()
    allowed_norm = {Path(a).as_posix().casefold() for a in allowed_write}
    if rel_norm not in allowed_norm:
        raise PermissionError(f"Scope lock rejected write to {rel_path} (not in allowed_write)")
    return cand


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    for i in range(4):
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            if i == 3:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.05)


def parse_search_replace(text: str) -> list[tuple[str, str]]:
    blocks = SR_RE.findall(text or "")
    return [(s, r) for s, r in blocks if s.strip() != ""]


def _apply_sr_preserving_eol(raw_bytes: bytes, blocks: list[tuple[str, str]]) -> bytes:
    has_bom = raw_bytes.startswith(b"\xef\xbb\xbf")
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ValueError(f"Non-UTF8 file refused (avoiding mojibake): {e}") from e

    cur_text = text
    for search, replace in blocks:
        s_lf = search.replace("\r\n", "\n")
        r_lf = replace.replace("\r\n", "\n")
        c_chars: list[str] = []
        c_map: list[int] = []
        j, m = 0, len(cur_text)
        while j < m:
            if cur_text[j] == "\r" and j + 1 < m and cur_text[j + 1] == "\n":
                c_chars.append("\n")
                c_map.append(j)
                j += 2
            else:
                c_chars.append(cur_text[j])
                c_map.append(j)
                j += 1
        c_map.append(m)
        c_lf = "".join(c_chars)

        idx = c_lf.find(s_lf)
        if idx < 0:
            raise ValueError("SEARCH block not found in file")
        if c_lf.find(s_lf, idx + 1) >= 0:
            raise ValueError("SEARCH block matched multiple locations")
        orig_start = c_map[idx]
        orig_end = c_map[idx + len(s_lf)]
        region = cur_text[orig_start:orig_end]
        eol = "\r\n" if "\r\n" in region else ("\r\n" if "\r\n" in cur_text and "\n" not in cur_text.replace("\r\n", "") else "\n")
        rep_out = r_lf.replace("\n", eol)
        cur_text = cur_text[:orig_start] + rep_out + cur_text[orig_end:]

    out_bytes = cur_text.encode("utf-8")
    return (b"\xef\xbb\xbf" + out_bytes) if has_bom else out_bytes


def apply_update(
    repo_root: Path,
    rel_path: str,
    allowed_write: set[str],
    blocks: list[tuple[str, str]] | None,
    full_code: str | None,
) -> dict[str, Any]:
    """Read+match+write atomically under per-file lock; full-file allowed ONLY for new files."""
    target = safe_resolve(repo_root, rel_path, allowed_write)
    with _get_lock(target):
        existed = target.is_file()
        pre_bytes = target.read_bytes() if existed else None

        if existed:
            if not blocks:
                raise ValueError(f"Existing file {rel_path} requires valid SEARCH/REPLACE blocks (full-file overwrite disabled)")
            new_bytes = _apply_sr_preserving_eol(pre_bytes, blocks)
        else:
            if blocks:
                raise ValueError(f"New file {rel_path} cannot use SEARCH/REPLACE")
            if full_code is None or not full_code.strip():
                raise ValueError(f"New file {rel_path} has empty content")
            new_bytes = full_code.encode("utf-8")

        _atomic_write_bytes(target, new_bytes)
        return {
            "path": str(target),
            "existed": existed,
            "pre_bytes": pre_bytes,
            "written_bytes": new_bytes,
        }


def compare_and_restore(rec: dict[str, Any]) -> bool:
    """Restore pre-image ONLY if current file bytes still match what this patch wrote."""
    target = Path(rec["path"])
    with _get_lock(target):
        if not target.is_file():
            return False
        cur = target.read_bytes()
        if cur != rec["written_bytes"]:
            return False
        if rec["pre_bytes"] is None:
            target.unlink(missing_ok=True)
        else:
            _atomic_write_bytes(target, rec["pre_bytes"])
        return True
