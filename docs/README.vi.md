# swarm-lite

[![tests](https://github.com/HoangAnhVNVVD/swarm-lite/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/HoangAnhVNVVD/swarm-lite/actions/workflows/test.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](../LICENSE)
[![python: 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)

[English](../README.md) · [Tiếng Việt](README.vi.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md)

**Bộ điều phối coding agent đa ngôn ngữ siêu gọn, 0 thư viện ngoài, có "phanh an toàn" — chỉ ~1.090 dòng Python stdlib thuần.**

Được xây cho lập trình viên muốn dùng LLM sửa code trên dự án thật (đặc biệt trên **Windows UTF-8** và **API tương thích OpenAI không giảm giá prompt cache**) mà không phải gánh framework nặng, database hay rủi ro ghi đè hỏng file.

<p align="center">
  <img src="bench100_replay.gif" alt="swarm-lite 100-problem benchmark replay (1 to 100)" width="860" />
</p>

<p align="center">
  <img src="demo.svg" alt="swarm-lite conceptual workflow demo" width="820" />
  <br />
  <sub><em>Trên: replay kết quả thật 100 bài test (90/100 PASS, n=1). Dưới: minh họa quy trình chạy (mô phỏng).</em></sub>
</p>

---

## Điểm nổi bật

> **Bảo mật & luồng dữ liệu:** Xem [SECURITY.md](../SECURITY.md) để biết chính xác dữ liệu nào rời khỏi máy, giới hạn chống prompt injection và phạm vi rollback.

Các script agent nhỏ thường chết vì: ghi đè mù toàn bộ file, lỗi xuống dòng CRLF/BOM trên Windows, dính `429` khi chạy song song, ghi nhầm output bị cắt cụt, hoặc báo `PASS` khi chưa hề kiểm tra.

`swarm-lite` giữ đúng 5 file lõi (**0 pip dependency**) và tập trung vào lớp bảo vệ cơ học quanh model:

- **Router 0-token + Fast-Path:** bỏ qua bước gọi Planner khi đề bài chỉ rõ 1–2 file đơn giản; tự động nâng lên Planner/Worker mạnh hơn khi fail.
- **Khóa tốc độ RPM liên tiến trình + Semaphore theo từng model:** cửa sổ trượt (`msvcrt` trên Windows, fallback in-process trên Linux/macOS), **nhả lock trước khi sleep** để tránh treo máy.
- **Patcher `SEARCH/REPLACE` an toàn BOM/CRLF/UTF-8:** khóa `đọc + khớp + ghi` trên từng file; từ chối file không phải UTF-8 để tránh lỗi font; cấm ghi đè full-file lên file đã tồn tại.
- **Rollback `pre-image` compare-and-restore + Scope Lock:** chặn thoát thư mục (`../`), symlink/reparse point và cấm sửa file ngoài `allowed_write` (kể cả `tests/` trừ khi được chỉ định).
- **Kiểm chứng đa ngôn ngữ (`shell=False`):** `compile()` Python trong bộ nhớ (không tạo rác `__pycache__`), `json.loads`, `node --check`, `tsc --noEmit`, `cargo check`, hoặc `--verify-cmd` tùy chỉnh (xử lý `.cmd/.bat` trên Windows qua `COMSPEC` và `taskkill /F /T` khi timeout).
- **Chặn output cắt cụt & đoán bừa:** mọi `finish_reason` khác `stop` (hoặc bị thiếu) đều **tuyệt đối không ghi file**; worker trả `BLOCKED:` sẽ dừng ngay; `--strict` tự rollback nếu gặp `UNVERIFIED`.

## Kiến trúc 5 module lõi

| File | Vai trò |
|---|---|
| `swarm_lite/router.py` | Router 0-token, SSE client tương thích OpenAI, RPM bucket liên tiến trình, semaphore |
| `swarm_lite/patcher.py` | `SEARCH/REPLACE` giữ BOM/EOL, ghi atomic có retry AV Windows, Scope Lock |
| `swarm_lite/checkpoint.py` | Snapshot file mới & rollback compare-and-restore |
| `swarm_lite/verify.py` | Guard `BLOCKED:`/placeholder, check Python/JSON in-proc, verify dự án `shell=False` |
| `swarm_lite/swarm.py` | CLI (`run`, `resume`, `status`), skeleton read-only, retry theo từng file, judge review |

## Bảng các tầng model & luồng điều phối

Mọi task đi qua lớp lọc 0-token trước, sau đó mới định tuyến tới tầng model rẻ nhất đủ sức xử lý (`swarm_lite/router.py`). Toàn bộ tên model, API key, `max_tokens` và độ song song đều chỉnh được qua biến môi trường (xem `.env.example`).

| Tầng / Vai trò | Model mặc định | Biến môi trường (Model / Key) | `max_tokens` | Song song | Thinking | Khi nào được gọi |
|---|---|---|---|---|---|---|
| **Tầng 0 — Router & Phanh an toàn** | *Python 0-token* | — | `0` | In-proc / file lock | — | Luôn chạy đầu tiên: `pick_files()`, `classify_task()`, `route_task()`, check Fast-Path, khóa RPM, Scope Lock |
| **Worker nhanh (`fast`)** | `gpt-4.1-nano` | `SWARM_FAST_MODEL` / `SWARM_FAST_KEY` | `8192` | `6` | Tắt (`SWARM_FAST_DISABLE_THINKING=1`) | Fast-Path 1 file đơn giản (không phải `.rs`/`.ts`/`.tsx`) ở lượt đầu (`prior_fails == 0`) |
| **Worker mạnh (`strong`)** | `gpt-4.1-mini` | `SWARM_WORKER_MODEL` / `SWARM_WORKER_KEY` | `24000` | `6` | Bật | Task nhiều file, file `.rs`/`.ts`/`.tsx`, mọi lượt retry (`prior_fails >= 1`), và làm **Judge** mặc định (`max_tokens=4096`) khi chưa tới `heavy` |
| **Planner (`planner`)** | `gpt-4.1` | `SWARM_PLANNER_MODEL` / `SWARM_PLANNER_KEY` | `32000` | `1` | Bật | Bỏ qua khi trúng Fast-Path; chạy khi chưa rõ file đích, `complexity >= 0.30`, hoặc cần chia contract nhiều file |
| **Heavy (`heavy`)** | `gpt-4.1` | `SWARM_HEAVY_MODEL` / `SWARM_HEAVY_KEY` | `32000` | `1` | Bật | Leo thang cho cả Planner & Judge khi `complexity >= 0.65`, `> 3` file, hoặc `prior_fails >= 2` |
| **Tầng 4 — Verify & Rollback** | *Local 0-token* | `--verify-cmd`, `--strict` | `0` | Local | — | Luôn chạy cuối: check `BLOCKED:`/placeholder, `compile()` / `json.loads` / `node --check` / `tsc` / `cargo`, rollback compare-and-restore khi lỗi |

> **Model mặc định vs. cấu hình benchmark `90/100`:** `gpt-4.1`, `gpt-4.1-mini`, `gpt-4.1-nano` chỉ là **placeholder mặc định** để tương thích OpenAI-compatible out-of-the-box. Benchmark `90/100` nội bộ thực tế chạy bằng 4 model sau:
> - `planner`: `gemini-4-neon-xhigh` · `heavy`: `claude-opus-5.5-high` · `strong`: `claude-sonnet-5.5-high` · `fast`: `deepseek-v4.1-flash-1214`
>
> Map bất kỳ model ID nào bạn có qua biến `SWARM_*_MODEL`.
>
> **Luật điều phối (tóm tắt):**
> - **Fast-Path:** khớp rõ `1–2` file + `complexity < 0.30` + `prior_fails == 0` → bỏ qua cả Planner lẫn Judge (`planner=None`, `judge=None`).
> - **Tự leo thang:** `prior_fails >= 1` đẩy Worker lên `strong`; `prior_fails >= 2` hoặc `complexity >= 0.65` hoặc `> 3` file đẩy Planner & Judge lên `heavy`.
> - **Thứ tự lấy API key:** `<ROLE>_KEY` → `SWARM_API_KEY` → `OPENAI_API_KEY` → `<ROLE>_KEY_FILE`.
> - **Song song:** tối đa `max_workers=3` luồng mỗi batch, bị chặn cứng bởi semaphore của từng tầng và `GlobalRPMBucket` chung.

## Cài đặt & chạy nhanh

Cần **Python 3.10+** (không cần `pip install`).

```powershell
# 1. Đặt endpoint & API key (xem .env.example)
$env:SWARM_API_URL = "https://api.openai.com/v1"
$env:OPENAI_API_KEY = "your-key"

# 2. Chạy unit test (mock LLM — 0 token)
python -m unittest discover -s tests -v

# 3. Chạy trên dự án thật
python -m swarm_lite run `
  --repo "C:\path\to\repo" `
  --task "Fix discount calculation in calc.py" `
  --verify-cmd "python -m unittest test_app.py -q" `
  --strict

# 4. Xem trạng thái hoặc chạy tiếp
python -m swarm_lite status --repo "C:\path\to\repo"
python -m swarm_lite resume --repo "C:\path\to\repo" --strict
```

## Kết quả thực nghiệm & giới hạn (nói thẳng)

*(Replay GIF hiển thị ở đầu trang.)*

- **Unit & security test:** `12/12 PASS` (mock LLM: Fast-Path escalate, BOM/CRLF/cp1252/scope lock, sibling-prefix escape, cắt `finish_reason`, chặn HTTPS/redirect, `RUN_ID` containment, scrub env, redact secret, lọc file nhạy cảm, `resume` bỏ qua `verify_cmd`, `.cmd` qua `COMSPEC`, `compile()` không tạo `__pycache__`).
- **Benchmark 100 bài khó (1 lần sạch, `n=1`, cấu hình 4 model ở trên, API 0% cache, trần 60 RPM — toàn bộ 100 đề & kết quả gốc ở [`benchmarks/`](../benchmarks/README.md)):** **`90/100 (90.0%)`**, `0` lỗi `429` (`rolled_back: 8`, `finish=length: 2`).

| Nhóm | Điểm | Đủ 10 bài (`❌` = fail) |
|---|---:|---|
| **C01 Algorithms** | `10/10` | `dijkstra`, `merge_intervals`, `topological_sort`, `LRUCache`, `UnionFind`, `Trie`, `lis`, `edit_distance`, `coin_change`, `MedianFinder` |
| **C02 Data Structures** | `9/10` | `CircularBuffer`, `BiMap`, `VersionedKV`, `SparseVector`, `MinMaxStack`, ❌ `EventEmitter` (`#16 rolled_back`), `OrderedMultiDict`, `IntervalMap`, `PriorityQueue`, `RollingWindowStats` |
| **C03 Parsing & Text** | `8/10` | `evaluate`, ❌ `Version` (`#22 rolled_back`), ❌ `parse_csv` (`#24 finish=length`), `parse_ini`, `glob_match`, `parse_query`, `parse_markdown_table`, `parse_duration`, `render`, `parse_hunk_header` |
| **C04 Vietnamese UTF-8** | `9/10` | `bo_dau`, `slugify`, `chuan_hoa_nfc_lf`, `sap_xep_ten_vn`, `doc_so_vn`, `che_thong_tin_vn`, `word_wrap_utf8`, `kiem_tra_jsonl_utf8`, `dem_tu_vn`, ❌ `cat_ngan_an_toan` (`#45 rolled_back`) |
| **C05 Bug Hunting** | `9/10` | `binary_search`, `append_item`, `deep_merge`, `remove_negatives`, `approx_equal`, `factorial`, `sort_numeric_strings`, `is_palindrome`, ❌ `rotate_list` (`#49 rolled_back`), `clamp` |
| **C06 Security Hardening** | `8/10` | ❌ `safe_join` (`#53 finish=length`), `redact_secrets`, `html_escape`, `validate_argv`, `verify_hmac_sha256`, `is_safe_url`, `check_password_policy`, `safe_rel_members`, `build_select_where`, ❌ `sanitize_filename` (`#60 rolled_back`) |
| **C07 Stdlib & Systems** | `9/10` | `TokenBucket`, `CircuitBreaker`, `TTLCache`, `deep_merge`, `HashLedger`, `plan_waves`, `StateMachine`, `backoff_delays`, ❌ `fingerprint_error` (`#69 rolled_back`), `parse_flags` |
| **C08 Math & Finance** | `10/10` | `invoice_total`, `compound_interest`, `amortization_schedule`, `progressive_tax`, `stats_summary`, `percentile`, `matrix_mul`, `base62_encode`, `roman_to_int`, `simplify_fraction` |
| **C09 Multi-File Contracts** | `9/10` | ❌ `User` (`#78 rolled_back`), `Money`, `Task`, `Token`, `Metric`, `Entry`, `Product`, `Rule`, `LogEvent`, `Booking` |
| **C10 Adversarial & Edge** | `9/10` | `flatten_json`, `unflatten_json`, `diff_dicts`, `chunk_items`, `dedupe_preserve_order`, `group_by_multi`, `top_k_frequent`, ❌ `find_cycles_directed` (`#98 rolled_back`), `validate_schema`, `idempotent_merge_ranges` |
- **Giới hạn hiện tại (rất hoan nghênh PR!):**
  - `SEARCH/REPLACE` cần khớp chính xác từng dòng — lệch khoảng trắng nhỏ sẽ rollback an toàn thay vì ghi đè sai.
  - Lock RPM liên tiến trình mới hỗ trợ Windows (`msvcrt`), POSIX đang dùng fallback in-process.
  - Skeleton read-only mới hỗ trợ AST Python (Rust/TS/JS dựa vào contract của Planner).
  - Chưa có bộ benchmark đa ngôn ngữ độc lập.

Xem [CONTRIBUTING.md](../CONTRIBUTING.md) để đóng góp PR.

## Bảo mật & Giấy phép

- **Bảo mật & luồng dữ liệu:** [SECURITY.md](../SECURITY.md)
- **Giấy phép:** [MIT](../LICENSE)
