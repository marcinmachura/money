# Agent Context — "Margin Call" Portfolio Engine

> Read this file fully before making any changes to this repository.

## Quick Links — Read These First

| File | Purpose |
|------|---------|
| [`docs/generated/stateOfTheUnion.md`](docs/generated/stateOfTheUnion.md) | Full project state, architecture diagram, lessons learned, roadmap |
| [`docs/generated/plan.md`](docs/generated/plan.md) | Prioritised execution plan toward publishable v0.1 |
| [`docs/generated/implementation_plan.md`](docs/generated/implementation_plan.md) | Detailed implementation steps |
| [`docs/llm/CODING_STYLE.md`](docs/llm/CODING_STYLE.md) | **Mandatory** coding standards — Python, Pydantic v2, strict typing |
| [`docs/user/TODO.txt`](docs/user/TODO.txt) | Human backlog (current tasks) |

## Project in One Paragraph

This is **"Margin Call"** — a local-first CLI portfolio management system for a UK multi-broker portfolio.
It has two layers: (1) a **Data Pipeline** (ETL across Freetrade, Trading 212, II, XTB, Fidelity) that computes
holdings, P/L, and book cost in GBP; and (2) a **Board Room Simulator** where LLM personas (Peter Sullivan,
Jared Cohen, Sam Rogers, John Tuld) debate the portfolio state and vote on recommendations.

## Mandatory Rules (summary — full details in `docs/llm/CODING_STYLE.md`)

- **Python only** — no Node.js / JavaScript.
- **Pydantic v2** for all data models; full type annotations everywhere.
- **Pyright strict** mode — no `Any`, no type-guessing.
- **Conda environment**: activate `money` (defined in `money.yml`, Python 3.13). New deps must be added to `money.yml`.
- **KISS**: lean procedural code first; no Airflow/dbt/Dagster/heavy orchestration.
- **No databases** — state is computed in-memory from flat CSV / `.dat` files in `portfolio/`.
- **Separation of concerns**: financial logic (pure functions) must never be entangled with LLM/prompt code.
- **Doc language**: `.md` files in Polish; code, variable names, and inline comments in English.

## Current Priorities (from `docs/generated/stateOfTheUnion.md`)

1. 🔴 **Data correctness & reconciliation** — cross-validate II snapshots vs ETL-computed positions.
2. 🔴 **Agent objective** — agents currently lack a measurable goal; add `~OBJECTIVE()~` DSL command.
3. 🟡 **New personas** — Sara Robertson (fundamentals), Eric Dale (risk/VaR) — only after goals are defined.
4. 🟢 **Publishability** — sanitised demo data, secret audit, `.gitignore` for `portfolio/` and `cache.json`.

## Key Entry Points

```
src/main.py              # Scenario DSL engine (GET_SHARES, GROUPCHAT, VOTE, …)
src/list_shares.py       # CLI portfolio report
src/data_pipeline/etl.py # ETL orchestrator
scenario.txt             # Active simulation script
config/model_mapping.yml # Persona → LLM model mapping
```

## Environment

```bash
conda activate money
python src/list_shares.py --cache cache.json   # quick portfolio check
python src/main.py                             # run full board room scenario
```
