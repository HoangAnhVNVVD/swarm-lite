# Contributing to `swarm-lite`

Contributions are welcome — especially pull requests that keep the codebase **small, pure Python stdlib, and Windows-friendly**.

## Priority Areas (Known Weaknesses)

1. **Fuzzy whitespace matching** in `swarm_lite/patcher.py` for `SEARCH/REPLACE` blocks (without sacrificing strict scope lock or mixed-EOL preservation).
2. **POSIX cross-process RPM locking** (`fcntl.flock`) in `swarm_lite/router.py` (currently `msvcrt` is implemented for Windows; non-Windows falls back to in-process deque).
3. **Optional full-file mode** for clean small files (`<= 800` lines) via an explicit CLI flag (never silently overwriting dirty user changes).
4. **Multi-language symbol skeletons** (Rust / TypeScript / Go) in `swarm_lite/swarm.py` without adding external dependencies.
5. **Independent multi-language benchmark** (Rust, JS/TS, Python) reporting real pass rates, token counts, and wall-clock time.

## Rules

- Keep zero external pip dependencies (Python 3.10+ stdlib only).
- Never commit API keys, `.env` files, or local transcripts.
- Every bugfix or feature must include unit tests in `tests/`.
- Run tests before opening a PR:

```bash
python -m unittest discover -s tests -v
```
