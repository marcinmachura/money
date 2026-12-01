# GitHub Copilot Instructions — "Margin Call" Portfolio Engine

Before suggesting any code, read the following context files:

- `docs/generated/stateOfTheUnion.md` — full project state, architecture, roadmap, lessons learned
- `docs/generated/plan.md` — prioritised execution plan (v0.1 target)
- `docs/generated/implementation_plan.md` — detailed implementation steps
- `docs/llm/CODING_STYLE.md` — **mandatory** coding standards (enforce strictly)
- `docs/user/TODO.txt` — human backlog

## Hard Rules

- **Python only** — no JavaScript/Node.js.
- **Pydantic v2** for all models; strict type annotations on every function.
- **Pyright strict** — no `Any`, no runtime type-guessing.
- **Conda env `money`** (Python 3.13, `money.yml`). New packages go in `money.yml`.
- **No databases, no heavy orchestration** (no Airflow, dbt, Dagster, Postgres).
- Financial/portfolio logic must live in pure Python functions, **never** entangled with LLM/prompt code.
- `.md` documentation in Polish; code, variable names, and inline comments in English.

## Architecture at a Glance

```
portfolio/<broker>_<account>/   # raw CSV / .dat files (gitignored)
src/data_pipeline/              # ETL: parsers, models, enrichment
src/agents/                     # LLM personas (Ollama/OpenAI-compatible)
src/tools/                      # technical analysis helpers
src/main.py                     # Scenario DSL engine
src/list_shares.py              # CLI report
scenario.txt                    # active simulation script
config/model_mapping.yml        # persona → model
```

Full architecture diagram and module LOC table: `docs/generated/stateOfTheUnion.md § 2`.
