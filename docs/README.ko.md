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
