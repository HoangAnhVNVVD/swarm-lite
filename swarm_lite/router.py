"""router.py — 0-token pick_files/CLASSIFY, cross-process RPM bucket, per-tier semaphores, SSE + strict finish_reason."""
from __future__ import annotations

import json
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

HOME = Path.home()
RPM_DIR = Path(os.environ.get("SWARM_STATE_DIR") or os.environ.get("LOCALAPPDATA") or HOME)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Never forward Authorization: Bearer headers across HTTP redirects."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, f"Redirect blocked ({newurl})", headers, fp)


_OPENER = urllib.request.build_opener(_NoRedirectHandler)


def _default_api_url() -> str:
    url = (os.environ.get("SWARM_API_URL") or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").strip()
    parsed = urlparse(url)
    is_local = (parsed.hostname or "").lower() in ("localhost", "127.0.0.1", "::1")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and is_local):
        raise ValueError(f"Refusing insecure API URL scheme '{parsed.scheme}' (use https://, or http://localhost)")
    url = url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url = url + "/chat/completions"
    return url


MODELS: dict[str, dict[str, Any]] = {
    "planner": {
        "id": os.environ.get("SWARM_PLANNER_MODEL", "gpt-4.1"),
        "env": "SWARM_PLANNER_KEY",
        "key_file_env": "SWARM_PLANNER_KEY_FILE",
        "max_tokens": int(os.environ.get("SWARM_PLANNER_MAX_TOKENS", "32000")),
        "disable_thinking": False,
        "concurrency": int(os.environ.get("SWARM_PLANNER_CONCURRENCY", "1")),
    },
    "heavy": {
        "id": os.environ.get("SWARM_HEAVY_MODEL", "gpt-4.1"),
        "env": "SWARM_HEAVY_KEY",
        "key_file_env": "SWARM_HEAVY_KEY_FILE",
        "max_tokens": int(os.environ.get("SWARM_HEAVY_MAX_TOKENS", "32000")),
        "disable_thinking": False,
        "concurrency": int(os.environ.get("SWARM_HEAVY_CONCURRENCY", "1")),
    },
    "strong": {
        "id": os.environ.get("SWARM_WORKER_MODEL", "gpt-4.1-mini"),
        "env": "SWARM_WORKER_KEY",
        "key_file_env": "SWARM_WORKER_KEY_FILE",
        "max_tokens": int(os.environ.get("SWARM_WORKER_MAX_TOKENS", "24000")),
        "disable_thinking": False,
        "concurrency": int(os.environ.get("SWARM_WORKER_CONCURRENCY", "6")),
    },
    "fast": {
        "id": os.environ.get("SWARM_FAST_MODEL", "gpt-4.1-nano"),
        "env": "SWARM_FAST_KEY",
        "key_file_env": "SWARM_FAST_KEY_FILE",
        "max_tokens": int(os.environ.get("SWARM_FAST_MAX_TOKENS", "8192")),
        "disable_thinking": os.environ.get("SWARM_FAST_DISABLE_THINKING", "1").lower() in ("1", "true", "yes"),
        "concurrency": int(os.environ.get("SWARM_FAST_CONCURRENCY", "6")),
    },
}

_MODEL_SEMS: dict[str, threading.Semaphore] = {
    k: threading.Semaphore(max(1, int(v["concurrency"]))) for k, v in MODELS.items()
}


def load_key(role_model: str) -> str:
    spec = MODELS[role_model]
    for env_name in (spec["env"], "SWARM_API_KEY", "OPENAI_API_KEY"):
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    kf_env = os.environ.get(spec["key_file_env"], "").strip()
    if kf_env:
        kf = Path(kf_env).expanduser()
        if kf.is_file():
            return kf.read_text(encoding="utf-8-sig").strip().lstrip("\ufeff")
    raise RuntimeError(
        f"Missing API key for role '{role_model}'. Set {spec['env']}, SWARM_API_KEY, OPENAI_API_KEY, or {spec['key_file_env']}."
    )


def pick_files(task: str, repo_tree: list[str]) -> list[str]:
    """0-token file picker: matches explicit filenames/paths mentioned in task."""
    norm_tree = [Path(p).as_posix() for p in repo_tree]
    low_task = task.replace("\\", "/").lower()
    matched: list[str] = []
    for rel in norm_tree:
        rl = rel.lower()
        base = Path(rel).name.lower()
        if rl in low_task or (len(base) >= 4 and re.search(rf"(?<![a-z0-9_]){re.escape(base)}(?![a-z0-9_])", low_task)):
            if not base.startswith("test_") and "/tests/" not in f"/{rl}":
                matched.append(rel)
    return matched[:4]


def classify_task(task: str, picked_files: list[str]) -> float:
    low = task.lower()
    score = min(len(picked_files), 6) * 0.12
    if any(k in low for k in ("architect", "security", "auth", "refactor", "database", "migration", "create", "new file", "bảo mật", "kiến trúc")):
        score += 0.35
    exts = {Path(f).suffix.lower() for f in picked_files}
    if exts & {".rs", ".ts", ".tsx"}:
        score += 0.18
    if not picked_files:
        score += 0.40
    return min(1.0, score)


def route_task(task: str, files: list[str], prior_fails: int = 0) -> dict[str, Any]:
    """0-token deterministic router with Fast-Path when files are clear & simple."""
    complexity = classify_task(task, files)
    fast_path = bool(files) and len(files) <= 2 and complexity < 0.30 and prior_fails == 0
    exts = {Path(f).suffix.lower() for f in files}
    heavy = complexity >= 0.65 or len(files) > 3 or prior_fails >= 2

    planner = None if fast_path else ("heavy" if heavy else "planner")
    worker = "strong" if (len(files) > 1 or bool(exts & {".rs", ".ts", ".tsx"}) or prior_fails >= 1) else "fast"
    judge = "heavy" if heavy else ("strong" if (not fast_path or prior_fails > 0) else None)
    return {
        "planner": planner,
        "worker": worker,
        "judge": judge,
        "fast_path": fast_path,
        "complexity": round(complexity, 2),
        "max_workers": 3,
    }


def _norm_finish(finish: str | None) -> str:
    if not finish:
        return "missing"
    f = finish.strip().lower()
    if f in ("stop", "end_turn", "normal"):
        return "stop"
    if f in ("length", "max_tokens", "empty_reasoning"):
        return "length"
    return f


class GlobalRPMBucket:
    """Cross-process sliding-window rate limiter; releases lock BEFORE sleeping."""

    def __init__(self, max_rpm: int = 50, lock_file: Path | None = None) -> None:
        self.max_rpm = max(1, int(max_rpm))
        self._lock = threading.Lock()
        self._ts: deque[float] = deque()
        self._state_file = lock_file or (RPM_DIR / ".swarm_rpm_window.json")

    def _try_cross_proc(self) -> bool | None:
        if os.name != "nt":
            return None
        import msvcrt
        self._state_file.parent.mkdir(parents=True, exist_ok=True)
        lf = self._state_file.with_suffix(".lock")
        with lf.open("a+b") as f:
            if f.tell() == 0:
                f.write(b"\0")
                f.flush()
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            try:
                now = time.time()
                try:
                    raw = json.loads(self._state_file.read_text(encoding="utf-8")) if self._state_file.is_file() else []
                    if not isinstance(raw, list):
                        raw = []
                except Exception:
                    raw = []
                ts: list[float] = []
                for x in raw:
                    try:
                        val = float(x)
                    except (TypeError, ValueError):
                        continue
                    if (now - 60.0) < val <= (now + 5.0):
                        ts.append(min(val, now))
                if len(ts) < self.max_rpm:
                    ts.append(now)
                    tmp = self._state_file.with_suffix(".tmp")
                    with tmp.open("w", encoding="utf-8") as tf:
                        tf.write(json.dumps(ts))
                        tf.flush()
                        if hasattr(os, "fsync"):
                            os.fsync(tf.fileno())
                    tmp.replace(self._state_file)
                    return True
                return False
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)

    def acquire(self) -> None:
        while True:
            with self._lock:
                ok = self._try_cross_proc()
                if ok is True:
                    return
                if ok is None:
                    now = time.monotonic()
                    while self._ts and now - self._ts[0] >= 60.0:
                        self._ts.popleft()
                    if len(self._ts) < self.max_rpm:
                        self._ts.append(now)
                        return
            time.sleep(0.4 + random.uniform(0.0, 0.25))


def _parse_sse(resp) -> tuple[str, dict[str, Any], str | None]:
    chunks: list[str] = []
    usage: dict[str, Any] = {}
    finish: str | None = None
    for raw in resp:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line or not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if payload == "[DONE]":
            break
        try:
            obj = json.loads(payload)
        except Exception:
            continue
        if obj.get("usage"):
            usage = obj["usage"]
        choices = obj.get("choices") or []
        if not choices:
            continue
        c0 = choices[0]
        if c0.get("finish_reason"):
            finish = c0["finish_reason"]
        delta = (c0.get("delta") or {}).get("content")
        if delta:
            chunks.append(delta)
    return "".join(chunks), usage, finish


def call_llm(
    role_model: str,
    system: str,
    user_msg: str,
    *,
    bucket: GlobalRPMBucket | None = None,
    temperature: float = 0.1,
    max_tokens: int | None = None,
    timeout: int = 300,
    retries: int = 2,
) -> dict[str, Any]:
    """Call an OpenAI-compatible chat/completions endpoint with SSE, RPM bucket, semaphore, and strict finish_reason."""
    spec = MODELS[role_model]
    key = load_key(role_model)
    api_url = _default_api_url()
    cur_mt = max_tokens or int(spec["max_tokens"])

    body_dict: dict[str, Any] = {
        "model": spec["id"],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_msg},
        ],
        "temperature": temperature,
        "max_tokens": cur_mt,
        "stream": True,
    }
    if spec["disable_thinking"]:
        body_dict["enable_thinking"] = False

    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    sem = _MODEL_SEMS[role_model]
    last_err = ""

    for attempt in range(retries + 1):
        if bucket is not None:
            bucket.acquire()
        body_dict["max_tokens"] = cur_mt
        data = json.dumps(body_dict, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(api_url, data=data, headers=headers, method="POST")
        try:
            with sem, _OPENER.open(req, timeout=timeout) as resp:
                text, usage, raw_finish = _parse_sse(resp)
            fin = _norm_finish(raw_finish)
            if fin != "stop":
                last_err = f"truncated response (finish={fin})"
                if fin == "length" and attempt < retries and cur_mt < 32000:
                    cur_mt = min(cur_mt * 2, 32000)
                    continue
                raise RuntimeError(last_err)
            if not text.strip():
                last_err = "empty response (finish=stop)"
                if attempt < retries:
                    time.sleep(1.0)
                    continue
                raise RuntimeError(last_err)
            return {
                "model": spec["id"],
                "role_model": role_model,
                "text": text,
                "usage": usage,
                "finish_reason": fin,
            }
        except urllib.error.HTTPError as e:
            err_body = e.read(512).decode("utf-8", errors="replace")[:220]
            last_err = f"HTTP {e.code}: {err_body}"
            if e.code == 403:
                raise RuntimeError(last_err) from e
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                ra = e.headers.get("Retry-After") if e.headers else None
                delay = float(ra) if (ra and ra.isdigit()) else (1.5 * (2**attempt) + random.uniform(0, 0.5))
                time.sleep(min(delay, 20.0))
                continue
            raise RuntimeError(last_err) from e
        except Exception as e:
            last_err = str(e)
            if attempt < retries and "truncated response" not in last_err:
                time.sleep(1.5 * (2**attempt))
                continue
            raise RuntimeError(last_err) from e
    raise RuntimeError(last_err or "LLM call failed")
