# swarm-lite

[English](../README.md) · [Tiếng Việt](README.vi.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md)

**一个轻量、零依赖、带安全刹车的跨语言 AI 编程编排器——仅约 1,090 行纯 Python 标准库代码。**

专为希望在真实仓库（尤其是 **Windows UTF-8** 环境和**无提示缓存折扣的 OpenAI 兼容 API**）上安全使用 LLM 编程的开发者设计，无沉重框架、无数据库、杜绝盲目覆盖文件。

---

## 核心特性

- **零 Token 确定性路由器 + 快速通道（Fast-Path）：** 当任务明确涉及 1–2 个简单文件时跳过 Planner LLM；失败时自动升级到 Planner / 更强 Worker。
- **跨进程 RPM 限流器 + 分层信号量：** 滑动窗口限流（Windows 使用 `msvcrt` 文件锁，POSIX 回退为进程内限流），**先释放锁再 sleep** 防止死锁。
- **兼容 BOM / CRLF / UTF-8 的 `SEARCH/REPLACE` 补丁器：** 单文件锁下原子执行 `读取 + 匹配 + 写入`；拒绝非 UTF-8 文件以防乱码；禁止对已有文件执行全量覆盖。
- **Compare-and-Restore `pre-image` 回滚 + Scope Lock：** 拦截路径穿越（`../`）、符号链接/重解析点以及越权写入 `allowed_write` 之外的文件（默认保护 `tests/`）。
- **多语言验证器（`shell=False`）：** 内存级 Python `compile()`（不产生 `__pycache__`）、`json.loads`、`node --check`、`tsc --noEmit`、`cargo check` 或自定义 `--verify-cmd`（Windows `.cmd/.bat` 通过 `COMSPEC` 调用，超时使用 `taskkill /F /T` 结束进程树）。
- **严格的 `finish_reason` 与防猜测保护：** 任何非 `stop`（或缺失）的 `finish_reason` **绝不落盘**；输出 `BLOCKED:` 立即停止猜测；`--strict` 将 `UNVERIFIED` 视为失败并回滚。

## 5 个核心模块

| 文件 | 职责 |
|---|---|
| `swarm_lite/router.py` | 零 Token 路由、OpenAI 兼容 SSE 客户端、跨进程 RPM 限流、信号量 |
| `swarm_lite/patcher.py` | 保留 BOM/EOL 的 `SEARCH/REPLACE`、原子写入、路径与作用域锁 |
| `swarm_lite/checkpoint.py` | 新文件快照与反向 compare-and-restore 回滚 |
| `swarm_lite/verify.py` | `BLOCKED:` / 占位符检查、Python/JSON 内存校验、`shell=False` 项目校验 |
| `swarm_lite/swarm.py` | CLI（`run`、`resume`、`status`）、只读骨架上下文、单文件重试、Judge 审查 |

## 模型分层与路由表

所有任务先经过零 Token 确定性保护层，再路由到成本最低且够用的模型层（`swarm_lite/router.py`）。所有模型名、API Key、`max_tokens` 与并发数均可通过环境变量配置（见 `.env.example`）。

| 层级 / 角色 | 默认模型 | 环境变量（Model / Key） | `max_tokens` | 并发 | Thinking | 触发条件 |
|---|---|---|---|---|---|---|
| **第 0 层 — 路由与安全护栏** | *Python 零 Token* | — | `0` | 进程内 / 文件锁 | — | 始终最先运行：`pick_files()`、`classify_task()`、`route_task()`、Fast-Path 判断、RPM 限流、Scope Lock |
| **快速 Worker（`fast`）** | `gpt-4.1-nano` | `SWARM_FAST_MODEL` / `SWARM_FAST_KEY` | `8192` | `6` | 关闭（`SWARM_FAST_DISABLE_THINKING=1`） | Fast-Path 下的单个简单非 `.rs`/`.ts`/`.tsx` 文件首次尝试（`prior_fails == 0`） |
| **强力 Worker（`strong`）** | `gpt-4.1-mini` | `SWARM_WORKER_MODEL` / `SWARM_WORKER_KEY` | `24000` | `6` | 开启 | 多文件任务、`.rs`/`.ts`/`.tsx` 文件、任何重试（`prior_fails >= 1`），以及非 `heavy` 时的默认 **Judge**（`max_tokens=4096`） |
| **Planner（`planner`）** | `gpt-4.1` | `SWARM_PLANNER_MODEL` / `SWARM_PLANNER_KEY` | `32000` | `1` | 开启 | Fast-Path 时跳过；目标文件不明确、`complexity >= 0.30` 或需多文件契约规划时运行 |
| **Heavy（`heavy`）** | `gpt-4.1` | `SWARM_HEAVY_MODEL` / `SWARM_HEAVY_KEY` | `32000` | `1` | 开启 | 当 `complexity >= 0.65`、文件数 `> 3` 或 `prior_fails >= 2` 时，Planner 与 Judge 自动升级至此层 |
| **第 4 层 — 验证与回滚** | *本地零 Token* | `--verify-cmd`、`--strict` | `0` | 本地 | — | 始终最后运行：`BLOCKED:` / 占位符检查、`compile()` / `json.loads` / `node --check` / `tsc` / `cargo`，失败时 compare-and-restore 回滚 |

> **默认模型与 `90/100` 基准配置说明：** `gpt-4.1`、`gpt-4.1-mini`、`gpt-4.1-nano` 仅为兼容 OpenAI API 的**占位默认值**。内部 `90/100` 基准测试实际使用的 4 个模型为：
> - `planner`: `gemini-4-neon-xhigh` · `heavy`: `claude-opus-5.5-high` · `strong`: `claude-sonnet-5.5-high` · `fast`: `deepseek-v4.1-flash-1214`
>
> 请通过 `SWARM_*_MODEL` 映射到您自己的模型 ID。
>
> **路由摘要：** 明确匹配 `1–2` 个简单文件且 `complexity < 0.30`、`prior_fails == 0` → 走 Fast-Path（跳过 Planner 与 Judge）；失败自动升级；密钥按 `<ROLE>_KEY` → `SWARM_API_KEY` → `OPENAI_API_KEY` → `<ROLE>_KEY_FILE` 回退；每批最多 `max_workers=3` 线程。

## 快速开始

需要 **Python 3.10+**（零第三方依赖）。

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

## 诚实的基准测试与已知限制

- **单元测试：** `5/5 PASS`（Mock LLM）。
- **100 题单次基准测试（`n=1`，无缓存折扣 API，60 RPM 上限）：** **`90/100 (90.0%)`**，`0` 次 `429` 错误（`rolled_back: 8`，`finish=length: 2`）。
- **已知限制（欢迎 PR）：**
  - `SEARCH/REPLACE` 需要严格逐行匹配；空白差异会触发安全回滚。
  - 跨进程 RPM 锁目前仅在 Windows 使用 `msvcrt`，POSIX 需补充 `fcntl.flock`。
  - 只读骨架目前仅解析 Python AST（Rust/TS/JS 依赖 Planner 契约）。
  - 尚缺少独立的跨语言基准测试集。

详见 [CONTRIBUTING.md](../CONTRIBUTING.md)。

## 许可证

[MIT](../LICENSE)
