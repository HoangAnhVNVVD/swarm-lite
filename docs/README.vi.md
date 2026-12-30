# swarm-lite

[English](../README.md) · [Tiếng Việt](README.vi.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md)

**Bộ điều phối coding agent đa ngôn ngữ siêu gọn, 0 thư viện ngoài, có "phanh an toàn" — chỉ ~1.090 dòng Python stdlib thuần.**

Được xây cho lập trình viên muốn dùng LLM sửa code trên dự án thật (đặc biệt trên **Windows UTF-8** và **API tương thích OpenAI không giảm giá prompt cache**) mà không phải gánh framework nặng, database hay rủi ro ghi đè hỏng file.

---

## Điểm nổi bật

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

- **Unit test:** `5/5 PASS` (mock LLM: Fast-Path escalate, BOM/CRLF/cp1252/scope lock, cắt `finish_reason`, `.cmd` qua `COMSPEC`, `compile()` không tạo `__pycache__`).
- **Benchmark 100 bài khó (1 lần sạch, `n=1`, API 0% cache, trần 60 RPM):** **`90/100 (90.0%)`**, `0` lỗi `429` (`rolled_back: 8`, `finish=length: 2`).
- **Giới hạn hiện tại (rất hoan nghênh PR!):**
  - `SEARCH/REPLACE` cần khớp chính xác từng dòng — lệch khoảng trắng nhỏ sẽ rollback an toàn thay vì ghi đè sai.
  - Lock RPM liên tiến trình mới hỗ trợ Windows (`msvcrt`), POSIX đang dùng fallback in-process.
  - Skeleton read-only mới hỗ trợ AST Python (Rust/TS/JS dựa vào contract của Planner).
  - Chưa có bộ benchmark đa ngôn ngữ độc lập.

Xem [CONTRIBUTING.md](../CONTRIBUTING.md) để đóng góp PR.

## Giấy phép

[MIT](../LICENSE)
