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
