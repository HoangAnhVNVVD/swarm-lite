# swarm-lite

[English](../README.md) · [Tiếng Việt](README.vi.md) · [简体中文](README.zh.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md)

**Un orquestador de programación con IA ligero, multilenguaje y sin dependencias externas, con frenos de seguridad — ~1.090 líneas de Python stdlib puro.**

Pensado para desarrolladores que trabajan en repositorios reales (especialmente **Windows UTF-8** y **APIs compatibles con OpenAI sin descuento de caché**) sin frameworks pesados ni sobrescrituras ciegas.

---

## Características principales

- **Router determinista de 0 tokens + Fast-Path:** omite el Planner cuando la tarea apunta claramente a 1–2 archivos simples y escala automáticamente si falla.
- **Límite RPM entre procesos + semáforos por nivel:** ventana deslizante (`msvcrt` en Windows, fallback en memoria en POSIX) liberando el lock *antes* de dormir.
- **Parcheador `SEARCH/REPLACE` seguro para BOM / CRLF / UTF-8:** `lectura + coincidencia + escritura` atómica bajo lock por archivo; rechaza archivos no UTF-8; bloquea sobrescritura completa en archivos existentes.
- **Rollback `pre-image` compare-and-restore + Scope Lock:** bloquea path traversal (`../`), symlinks y escrituras fuera de `allowed_write` (protege `tests/` por defecto).
- **Verificador multilenguaje (`shell=False`):** `compile()` de Python en memoria (sin `__pycache__`), `json.loads`, `node --check`, `tsc --noEmit`, `cargo check` o `--verify-cmd` personalizado (soporta `.cmd/.bat` en Windows vía `COMSPEC` y `taskkill /F /T`).
- **Control estricto de `finish_reason`:** cualquier respuesta sin `finish_reason == "stop"` **nunca escribe en disco**; `BLOCKED:` evita adivinar; `--strict` revierte estados `UNVERIFIED`.

## Niveles de modelos y enrutamiento

| Nivel / Rol | Modelo por defecto | Variables de entorno (Model / Key) | `max_tokens` | Concurrencia | Thinking | Cuándo se ejecuta |
|---|---|---|---|---|---|---|
| **Capa 0 — Router y guardas** | *Python 0 tokens* | — | `0` | En proceso / file lock | — | Siempre primero: `pick_files()`, `classify_task()`, `route_task()`, Fast-Path, límite RPM, Scope Lock |
| **Worker rápido (`fast`)** | `gpt-4.1-nano` | `SWARM_FAST_MODEL` / `SWARM_FAST_KEY` | `8192` | `6` | Off (`SWARM_FAST_DISABLE_THINKING=1`) | Fast-Path en un único archivo simple (no `.rs`/`.ts`/`.tsx`) en el primer intento (`prior_fails == 0`) |
| **Worker fuerte (`strong`)** | `gpt-4.1-mini` | `SWARM_WORKER_MODEL` / `SWARM_WORKER_KEY` | `24000` | `6` | On | Varios archivos, `.rs`/`.ts`/`.tsx`, reintentos (`prior_fails >= 1`) y **Judge** por defecto (`max_tokens=4096`) si no es `heavy` |
| **Planner (`planner`)** | `gpt-4.1` | `SWARM_PLANNER_MODEL` / `SWARM_PLANNER_KEY` | `32000` | `1` | On | Se omite en Fast-Path; corre cuando los archivos no están claros, `complexity >= 0.30` o hace falta planificación |
| **Heavy (`heavy`)** | `gpt-4.1` | `SWARM_HEAVY_MODEL` / `SWARM_HEAVY_KEY` | `32000` | `1` | On | Escalado de Planner y Judge cuando `complexity >= 0.65`, `> 3` archivos o `prior_fails >= 2` |
| **Capa 4 — Verificación y rollback** | *Local 0 tokens* | `--verify-cmd`, `--strict` | `0` | Local | — | Siempre al final: `BLOCKED:` / placeholders, `compile()` / `json.loads` / `node --check` / `tsc` / `cargo`, rollback compare-and-restore si falla |

> **Modelos por defecto vs. benchmark `90/100`:** `gpt-4.1`, `gpt-4.1-mini` y `gpt-4.1-nano` son **valores placeholder** compatibles con OpenAI. El benchmark interno `90/100` se ejecutó con estos 4 modelos:
> - `planner`: `gemini-4-neon-xhigh` · `heavy`: `claude-opus-5.5-high` · `strong`: `claude-sonnet-5.5-high` · `fast`: `deepseek-v4.1-flash-1214`
>
> Configura cualquier ID mediante `SWARM_*_MODEL`.

## Inicio rápido

Requiere **Python 3.10+** (cero paquetes de terceros).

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

## Benchmarks y limitaciones

- **Tests unitarios:** `5/5 PASS` (LLM simulado).
- **Benchmark de 100 problemas en una pasada (`n=1`, límite 60 RPM):** **`90/100 (90.0%)`**, `0` errores `429` (`rolled_back: 8`, `finish=length: 2`).
- **Limitaciones conocidas (¡PRs bienvenidos!):**
  - `SEARCH/REPLACE` exige coincidencia exacta de líneas (diferencias de espacios provocan rollback seguro).
  - Falta lock entre procesos POSIX (`fcntl.flock`).
  - Los esqueletos de solo lectura solo analizan AST de Python por ahora.

Consulta [CONTRIBUTING.md](../CONTRIBUTING.md) para contribuir.

## Licencia

[MIT](../LICENSE)
