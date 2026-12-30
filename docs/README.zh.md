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
