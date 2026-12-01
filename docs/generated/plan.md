## Plan: Publishable Portfolio Engine

Turn the repository into a shareable, trustworthy portfolio-analysis tool by prioritizing data correctness and reconciliation first, then hardening the architecture and tests, and only then improving the LLM debate layer. The recommended approach is to treat the broker ingestion and valuation pipeline as the product core and treat the persona system as an optional analysis surface built on top of verified data.

**Steps**
1. Phase 1: Define the product boundary and freeze scope for a publishable v0.1. Document that v0.1 is a local-first CLI portfolio ingestion and analysis tool for UK-focused multi-broker portfolios, with the LLM panel explicitly optional and advisory-only. Exclude multi-user/web deployment, live trading, and regulated advice from this milestone.
2. Phase 1: Audit and classify the current data sources and parser support in /home/mmachura/src/my/money/src/data_pipeline/parsers and the portfolio input folders. Identify which brokers and account types are fully supported, partially supported, or blocked by missing exports. This blocks reliable downstream validation.
3. Phase 2: Build a reconciliation-first validation pass around the ETL flow in /home/mmachura/src/my/money/src/data_pipeline/etl.py and /home/mmachura/src/my/money/src/data_pipeline/models.py. Add explicit checks for position totals, cash movement assumptions, duplicate transaction handling, transfer/book-cost continuity, and snapshot-to-ETL agreement where snapshot files exist. This is the highest-priority workstream.
4. Phase 2: Standardize market symbol and price enrichment behavior by extracting the duplicated ticker-resolution logic out of /home/mmachura/src/my/money/src/data_pipeline/enrichment.py and /home/mmachura/src/my/money/src/tools/technical_analysis.py into one reusable resolver with deterministic rules, explicit overrides, and visible failure reporting. This depends on step 3 because reconciliation will expose the highest-value symbol failures.
5. Phase 2: Tighten failure handling and observability. Replace broad exception swallowing across /home/mmachura/src/my/money/src/data_pipeline/enrichment.py, /home/mmachura/src/my/money/src/data_pipeline/etl.py, and /home/mmachura/src/my/money/src/main.py with typed failures, partial-success summaries, and a dry-run or validation mode. Users should be able to see what parsed, what was skipped, and what still needs manual intervention. This can run in parallel with step 4 after the reconciliation checks are designed.
6. Phase 3: Add a test harness focused on the core pipeline. Create parser fixtures from sanitized examples, add unit tests per broker parser, and add an integration test for end-to-end ETL plus reconciliation. Mock external services for yfinance and Ollama. This depends on steps 3 to 5 because the validation rules need to be explicit first.
7. Phase 3: Refactor orchestration boundaries in /home/mmachura/src/my/money/src/main.py by separating ETL/report generation, scenario execution, agent orchestration, and voting logic into smaller modules. Preserve the existing scenario-command pattern, but remove the mutable global context and make the pipeline callable from tests. This can begin once the tests in step 6 identify the stable seams.
8. Phase 4: Rework the publishability surface. Add a safe sample dataset, scrub any sensitive data assumptions, document required local configuration in /home/mmachura/src/my/money/config and /home/mmachura/src/my/money/docs, and clarify that generated recommendations are non-regulated analysis output. This can run partly in parallel with step 7.
9. Phase 4: Only after the data path is trusted, revisit the LLM layer in /home/mmachura/src/my/money/src/agents/prompts.py and /home/mmachura/src/my/money/src/agents/margin_call_larp.py. Strengthen persona specialization, add deterministic evaluation scenarios, and benchmark model choices in /home/mmachura/src/my/money/config/model_mapping.yml against a fixed set of portfolio cases. This depends on steps 3 to 8.
10. Phase 4: Prepare a v0.1 release checklist covering sample data, setup documentation, known limitations, parser coverage, verification commands, and explicit unsupported cases.

**Relevant files**
- /home/mmachura/src/my/money/src/data_pipeline/etl.py — core aggregation flow; should gain reconciliation checkpoints and clearer status reporting
- /home/mmachura/src/my/money/src/data_pipeline/models.py — source of truth for transaction and position semantics; needs clarified field meaning and validation rules
- /home/mmachura/src/my/money/src/data_pipeline/enrichment.py — price/FX enrichment and cache behavior; should stop hiding failures and share symbol-resolution logic
- /home/mmachura/src/my/money/src/data_pipeline/parsers/trading212.py — example parser to use as a template when defining parser test fixtures and edge-case expectations
- /home/mmachura/src/my/money/src/data_pipeline/parsers/ii.py — important for snapshot and reconciliation behavior because II inputs include both transactions and snapshots
- /home/mmachura/src/my/money/src/tools/technical_analysis.py — currently duplicates symbol resolution; should consume the shared resolver
- /home/mmachura/src/my/money/src/main.py — monolithic orchestration entry point; should be decomposed after validation rules are stable
- /home/mmachura/src/my/money/src/agents/prompts.py — persona definitions; revise only after the data layer is trustworthy
- /home/mmachura/src/my/money/src/agents/margin_call_larp.py — model/config orchestration; should gain clearer config validation and better failure modes
- /home/mmachura/src/my/money/config/model_mapping.yml — lock the default model strategy after scenario-based evaluation
- /home/mmachura/src/my/money/docs/user/init.md — likely entry point for setup and usage documentation when preparing the repo for sharing
- /home/mmachura/src/my/money/docs/generated/implementation.md — existing intent document to reconcile against the new prioritized execution plan

**Verification**
1. For each supported broker parser, run fixture-based tests that verify row parsing, currency normalization, action mapping, and duplicate handling.
2. Run an end-to-end ETL validation against a sanitized multi-broker dataset and compare resulting holdings, cost basis, and transfers against known expected outputs.
3. Run enrichment tests with mocked market data to verify symbol resolution, FX fallback behavior, cache usage, and visible error reporting for unmapped tickers.
4. Run a narrow scenario test through the refactored orchestration path without live Ollama access to confirm the CLI can produce non-LLM output cleanly.
5. Run a documented publishability check: clean clone, config setup, sample data execution, and confirmation that no personal data or secrets are required.
6. After the data path is stable, benchmark 2 to 3 candidate LLM models on fixed scenarios and compare recommendation quality, consistency, and runtime before choosing defaults.

**Decisions**
- Primary objective: make the project publishable/open-source, not just personally useful.
- Top priority: data correctness and reconciliation, ahead of prompt quality or richer UX.
- Product shape for v0.1: local CLI plus optional LLM analysis, not a web app or autonomous trading system.
- Recommendation quality work is intentionally deferred until portfolio state and valuation are demonstrably correct.
- Out of scope for this plan: hosted deployment, multi-user accounts, broker API integrations, direct trade execution, and full tax-advice automation.

**Further Considerations**
1. Decide whether v0.1 should include only the brokers with verified reconciliation or should expose partially supported brokers behind an experimental label. Recommendation: ship only verified brokers by default.
2. Decide whether historical tax logic belongs in v0.1 or should remain separate from the core portfolio engine. Recommendation: keep tax-specific analytics separate until the transaction model is fully hardened.
3. Decide whether the persona debate should remain the default UX. Recommendation: make deterministic reports the default and require an explicit flag to enable LLM discussion.
