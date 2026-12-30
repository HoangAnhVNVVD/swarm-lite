# Security & Data-Flow Policy

`swarm-lite` modifies local repository files and sends code context to an LLM API you configure. This document states exactly **what leaves your machine**, **what protections exist**, and **what is NOT protected**.

---

## What Leaves Your Machine

When you run `swarm-lite run` (or `resume`), requests are sent **only** to the OpenAI-compatible endpoint configured in `SWARM_API_URL` / `OPENAI_BASE_URL` (default `https://api.openai.com/v1`). No telemetry or background analytics exist.

Data included in LLM requests:
- Your `--task` text and previous error summaries (`neg_mem`, redacted for `sk-...` / `Bearer ...`).
- Repository relative file paths (up to 100 files, skipping `.git`, `.swarm`, `node_modules`, `target`, `__pycache__`, `.venv`, and sensitive filenames listed below).
- Read-only Python AST skeletons (function/class signatures only, up to 40 lines each) for up to 4 sibling/test `.py` files.
- Full contents of target files being edited (so the model can produce exact `SEARCH/REPLACE` blocks).
- For the optional judge step: up to 3,000 characters per changed file (max 6 files) + verifier status/detail snippet.

## Built-in Protections

- **Transport & credentials:**
  - Enforces `https://` (`http://` allowed only for `localhost`, `127.0.0.1`, `::1`).
  - HTTP redirects are blocked so `Authorization: Bearer` headers are never forwarded to another host.
  - API keys are read from env vars or an explicit `*_KEY_FILE` path and never logged.
  - `_redact()` scrubs `sk-...` and `Bearer ...` patterns before writing `.swarm/state.json` or `journal.jsonl`.
- **Sensitive file exclusion:**
  - `_SENSITIVE_NAME_RE` skips `.env`, `.env.*` (except `.env.example`), `*.key`, `*_key.txt`, `*.pem`, `*.p12`, `*.pfx`, `id_rsa*`, `id_ed25519*`, `credentials*`, `secrets.*`, `.netrc`, `.npmrc`, and `.pypirc` from repo tree discovery, reads, and planning.
- **Filesystem & patch safety:**
  - Path traversal (`..`), absolute paths, and writes outside `allowed_write` are rejected by `safe_resolve()`.
  - Non-UTF-8 files are refused to prevent mojibake; BOM and line endings (`CRLF`/`LF`) are preserved.
  - Any response with `finish_reason != "stop"` (or missing `finish_reason`) **never writes to disk**.
- **Verifier execution:**
  - Runs with `shell=False` and `stdin=subprocess.DEVNULL` (Windows `.cmd`/`.bat` shims invoke `COMSPEC` only after rejecting shell metacharacters `& | > < ^ % !`).
  - `_scrub_env()` strips environment variables containing `KEY`, `TOKEN`, `SECRET`, or `PASSWORD` from verifier child processes.
  - `swarm-lite resume` **never trusts** `verify_cmd` saved in `.swarm/state.json` — you must pass `--verify-cmd` explicitly.

## Honest Limitations (What Is NOT Guaranteed)

- **Prompt injection:** Repository file contents and error outputs are sent to the LLM as context. While `SEARCH/REPLACE`, Scope Lock, and `finish_reason` checks limit damage, a sufficiently crafted prompt injection inside untrusted code could still influence patches within `allowed_write`. **Do not run against untrusted repositories without reviewing diffs.**
- **Local command execution:** `--verify-cmd`, `cargo check` (build scripts), and `tsc` execute code with your OS user permissions. Only run them on repositories you trust or inside a sandbox/container.
- **Rollback scope:** `compare_and_restore` reverts files modified by `swarm-lite`'s own patcher (and deletes files created during the run). It **cannot** undo side effects caused by `--verify-cmd`, external scripts, or manual edits made concurrently.
- **Secrets in arbitrary files:** Filename-based filtering cannot detect credentials hardcoded inside ordinary source files (e.g. `config.py` or `app.js`).

## Recommended Safe Usage

1. Run on a clean Git branch so you can always inspect `git diff` or revert.
2. Use a dedicated API key with a **spend limit**.
3. Run `--verify-cmd` only with commands you trust.

## Reporting a Vulnerability

Please report security issues privately via **GitHub Security Advisories** (`Security → Report a vulnerability` on this repository) instead of opening a public issue.
