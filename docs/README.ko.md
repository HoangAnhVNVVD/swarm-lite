# swarm-lite

[English](../README.md) · [Tiếng Việt](README.vi.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md)

**안전 브레이크가 포함된 가벼운 제로 의존성 다국어 AI 코딩 오케스트레이터(순수 Python 표준 라이브러리 약 1,090줄).**

무거운 프레임워크나 데이터베이스 없이 **Windows UTF-8** 환경과 **캐시 할인이 없는 OpenAI 호환 API**에서 안전하게 LLM으로 코드를 수정하고 싶은 개발자를 위해 설계되었습니다.

---

## 핵심 기능

- **0토큰 결정론적 라우터 + Fast-Path:** 대상이 명확한 단순 파일 1~2개 작업은 Planner LLM을 건너뛰고, 실패 시에만 자동 승격.
- **프로세스 간 RPM 제한기 + 티어별 세마포어:** 슬라이딩 윈도우 제어(Windows `msvcrt`, POSIX 프로세스 내 폴백). **락 해제 후 sleep**으로 데드락 방지.
- **BOM / CRLF / UTF-8 안전한 `SEARCH/REPLACE` 패처:** 파일별 락 아래에서 원자적 읽기·매칭·쓰기 수행. 비 UTF-8 파일 거부(인코딩 깨짐 방지), 기존 파일 전체 덮어쓰기 금지.
- **Compare-and-Restore `pre-image` 롤백 + Scope Lock:** 경로 이탈(`../`), 심볼릭 링크, `allowed_write` 외 파일 쓰기(기본적으로 `tests/` 보호) 차단.
- **다국어 검증(`shell=False`):** 인프로세스 Python `compile()`(`__pycache__` 미생성), `json.loads`, `node --check`, `tsc --noEmit`, `cargo check`, 사용자 정의 `--verify-cmd`(Windows `.cmd/.bat`는 `COMSPEC`, 타임아웃 시 `taskkill /F /T`).
- **엄격한 `finish_reason` 및 추측 방지:** `stop`이 아닌(또는 누락된) 응답은 **디스크에 절대 쓰지 않음**. `BLOCKED:` 출력 시 즉시 중단. `--strict` 모드는 `UNVERIFIED`를 롤백.

## 모델 계층 및 라우팅

| 계층 / 역할 | 기본 모델 | 환경 변수 (Model / Key) | `max_tokens` | 동시성 | Thinking | 실행 조건 |
|---|---|---|---|---|---|---|
| **Layer 0 — 라우터 & 가드** | *Python 0토큰* | — | `0` | 프로세스 내 / 파일 락 | — | 항상 먼저 실행: `pick_files()`, `classify_task()`, `route_task()`, Fast-Path 판정, RPM 제한, Scope Lock |
| **빠른 Worker (`fast`)** | `gpt-4.1-nano` | `SWARM_FAST_MODEL` / `SWARM_FAST_KEY` | `8192` | `6` | 끔 (`SWARM_FAST_DISABLE_THINKING=1`) | Fast-Path에서 `.rs`/`.ts`/`.tsx`가 아닌 단순 단일 파일 첫 시도 (`prior_fails == 0`) |
| **강력한 Worker (`strong`)** | `gpt-4.1-mini` | `SWARM_WORKER_MODEL` / `SWARM_WORKER_KEY` | `24000` | `6` | 켬 | 다중 파일, `.rs`/`.ts`/`.tsx`, 재시도(`prior_fails >= 1`), 비-`heavy` 시 기본 **Judge** (`max_tokens=4096`) |
| **Planner (`planner`)** | `gpt-4.1` | `SWARM_PLANNER_MODEL` / `SWARM_PLANNER_KEY` | `32000` | `1` | 켬 | Fast-Path에서는 생략; 대상 파일 불명확, `complexity >= 0.30`, 다중 파일 계약 설계 시 실행 |
| **Heavy (`heavy`)** | `gpt-4.1` | `SWARM_HEAVY_MODEL` / `SWARM_HEAVY_KEY` | `32000` | `1` | 켬 | `complexity >= 0.65`, 파일 `> 3`개, 또는 `prior_fails >= 2`일 때 Planner 및 Judge가 승격 |
| **Layer 4 — 검증 & 롤백** | *로컬 0토큰* | `--verify-cmd`, `--strict` | `0` | 로컬 | — | 항상 마지막 실행: `BLOCKED:` / 플레이스홀더 검사, `compile()` / `json.loads` / `node --check` / `tsc` / `cargo`, 실패 시 compare-and-restore 롤백 |

> **기본 모델 vs. `90/100` 벤치마크 구성:** `gpt-4.1` / `gpt-4.1-mini` / `gpt-4.1-nano`는 OpenAI 호환 API용 **기본 플레이스홀더**입니다. 내부 `90/100` 벤치마크는 아래 4개 모델로 실행했습니다:
> - `planner`: `gemini-4-neon-xhigh` · `heavy`: `claude-opus-5.5-high` · `strong`: `claude-sonnet-5.5-high` · `fast`: `deepseek-v4.1-flash-1214`
>
> `SWARM_*_MODEL` 환경 변수로 원하는 모델 ID를 지정하세요.

## 빠른 시작

**Python 3.10+** 필요(외부 패키지 설치 불필요).

```bash
export SWARM_API_URL="https://api.openai.com/v1"
export OPENAI_API_KEY="your-key"

python -m unittest discover -s tests -v

python -m swarm_lite run \
  --repo /path/to/repo \
  --task "Fix discount calculation in calc.py" \
  --verify-cmd "python -m unittest test_app.py -q" \
  --strict
```

## 벤치마크 및 한계

- **유닛 테스트:** `5/5 PASS`(Mock LLM).
- **100문항 단일 실행 벤치마크(`n=1`, 60 RPM 상한):** **`90/100 (90.0%)`**, `429` 오류 `0`건(`rolled_back: 8`, `finish=length: 2`).
- **알려진 한계(PR 환영):**
  - `SEARCH/REPLACE`는 정확한 줄 일치가 필요합니다(공백 차이는 안전하게 롤백).
  - POSIX 프로세스 간 락(`fcntl.flock`) 미구현.
  - 읽기 전용 스켈레톤은 현재 Python AST만 지원합니다.

기여 방법은 [CONTRIBUTING.md](../CONTRIBUTING.md)를 참고하세요.

## 라이선스

[MIT](../LICENSE)
