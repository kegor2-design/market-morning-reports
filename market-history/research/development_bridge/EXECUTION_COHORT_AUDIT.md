# Execution cohort evidence: next bounded audit

2026-12-17 KST. This is a research candidate, not a new live Bridge handler. The owner-approved fixed PRICE_DATA_COVERAGE request for the newly completed session has returned and its signed result was checked. See private research evidence for details; do not publish private inventory counts here. Historical universe remains unverified.

## Source audit

Pinned operational source commit 1626920da2e99d8904767baedd48ad97114fef39 (not proof of current deployment):
- scripts/check_hot_archive_table_status.py, blob 67da89d8a0e43c6b950bffbd039ba29eb2527c37. Existing date_distribution and hot_table_summary aggregate unbounded rows (GROUP BY, COUNT DISTINCT, MIN/MAX), including unified archive views. LIMIT after aggregation does not bound input work. Connection defaults to production-named role and env file, not independently enforced read-only. Do not run that script unchanged for live research.
- ops/apply_integrated_best_runtime_indexes_20260615.sql, blob 0423f63983ff63c17c54bdb4464a8948fdbbe254. Defines symbol + quote_time index for one hot depth table; actual installed index and archived indexes not proven. Do not apply the migration.
- ops/apply_paper_branch_contract_schema_20260714.sql, blob 753ea9952bf51b659692cf88308a2788dbac7253. Defines decision_time, signal_id, paper_trade_id, decision_type/status, intended/executable/filled notionals, contract_version and created_at. Source-level candidate fields only. Existing decision ID uniqueness is not intended-order uniqueness. Multiple branch decisions may correspond to one signal or order.

## Next evidence recipe

Added execution_schema_catalog_readonly.sql: fixed PostgreSQL catalog-only candidate, strict trading/backtest_ro/read-only guard, 15s statement and 2s lock timeouts, 64 relations / 200 columns / 64 indexes per relation caps, count fields to reveal truncation. No user-table rows, index definitions containing expressions, SQL dispatch or DDL. Validate on an isolated PostgreSQL 16 environment and host approval before execution; output remains private, externally bounded and reviewed. Not executed here: local environment lacks PostgreSQL, current Bridge cannot run this new recipe.

After actual metadata result:
1. Compare relation presence, types, column count and key/index validity. For timestamp coverage, require actual valid usable index with appropriate leading key (or explicit constrained symbol) and EXPLAIN without ANALYZE. Use fixed small scoped queries only after independent review. Missing index -> defer, never full scan live archive.
2. Validate time semantics: event/quote time vs receive/ingest time, decision/created timestamps and exchange session timezone. Never treat future quote as available at decision. Overlap across archive months, history and live is unverified; never sum rows as unique data.
3. Freeze one small intended-order cohort by immutable order identifier or verified signal/decision mapping, include rejects/no-fill/partial fills. If no reliable mapping, stop the cohort rather than inventing IDs. Use prior execution ledger reference and compare same intended cohort across paper vs realistic fills.
4. Record data lineage, exact bounds, rights, quality flags, original cost assumptions, residual exposure; no historical performance until PIT and execution evidence are independently adequate. Strategy validation count unchanged.

No live schema audit, server deployment, new handler, strategy backtest, DB write, paid model call or production change in this step. Existing two-handler authorization and Phase 5A/5B restrictions remain.
