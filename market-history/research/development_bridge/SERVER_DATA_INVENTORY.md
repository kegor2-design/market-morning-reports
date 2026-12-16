# MyDream2000 — Server data inventory and research utilization register

Updated 2026-12-16 KST. Owner-directed mandatory prerequisite: inventory all accessible research-relevant SSD/HDD/block-storage mounts, databases, archives, raw files, snapshots, backups, and research artifacts before selecting or acquiring data. Reuse existing assets first. This is a living register, **not a completed physical server audit**. No direct server shell was available in this session.

## Evidence levels

LIVE_METADATA = server-originated result fetched from the private Bridge; independently verify signature/commit where needed. SOURCE_AUDITED = pinned source or repository artifact inspected, not proof of server deployment or data availability. HISTORICAL_REPORT = prior user/project evidence, remeasure. UNKNOWN = not inspected. A reported capacity is not a disk type. No assumption that virtual block storage is physical HDD or SSD. All counts are dated and cannot be added across overlapping datasets.

## 1. Storage and location register

| Asset/location | Evidence | Known data | Unknown / next check |
|---|---|---|---|
| Vultr Ubuntu host mydream2000-vultr, root filesystem | HISTORICAL_REPORT | Ubuntu 24.04, PostgreSQL 16, Python environment | lsblk/findmnt/df, physical or virtual disk type, size, used/free, mounts, PGDATA mapping |
| /mnt/mydream_archive | HISTORICAL_REPORT (September) | 80 GB archive block volume reported | actual mount, type, free space, file/partition date ranges, archive manifests, backup lineage and restore test |
| PostgreSQL trading DB | HISTORICAL_REPORT (September) | ~57 GB; depth_snapshot_history ~32 GB; l1_history ~14 GB | current relation sizes, tablespaces, partitions, retention, archived vs live overlaps, earliest/latest event and ingest times |
| /home/kegor2/MyDream2000 | HISTORICAL_REPORT + SOURCE_AUDITED | production checkout, collection/trading, research/universal_agent live source reported untracked | exact live source hashes, dataset directories; never reset, modify or scan credentials |
| /home/kegor2/MarketMorningPublisher | HISTORICAL_REPORT | MMP reports, macro/index data | actual raw/cache/archive paths, providers, hashes, report/feature timestamps |
| /home/kegor2/MyDream2000_US | HISTORICAL_REPORT | US research/project directory | inventory and coverage unknown |
| /home/kegor2/MyDream2000_codex_sandbox | HISTORICAL_REPORT | research sandbox | inventory, datasets, provenance, current existence |
| Other research worktrees / progress / backup locations | HISTORICAL_REPORT | multiple project checkpoints, test evidence, fixture restorations | actual paths, manifests, duplicates, missing assets |
| Other mounted volumes, tablespaces, backup stores | UNKNOWN | none established | enumerate all mountpoints; classify separately, do not traverse credential/system paths or network mounts blindly |

## 2. Dataset inventory and research application

| Dataset ID | Contents and evidence | Research application | Required validation / status |
|---|---|---|---|
| KR-PRICE-DAILY | domestic_daily_price; server result Dec 7–11: 798 rows, 189 symbols; Dec 14–15: 285 rows, 148 symbols; adjusted KIS, 0 missing OHLCV/available_at in each reported slice | daily momentum, mean reversion, volatility, liquidity screening | historical membership, source rights, vintage and adjustment factors unverified; no whole-market claim |
| KR-FLOW-CREDIT-SHORT | domestic_investor_daily, domestic_credit_daily, domestic_short_sale_daily; source schema audited | foreign/institution accumulation, crowding, risk filters | actual coverage, timestamps, version preservation unknown; no zero fill |
| KR-HIST-CONTEXT | symbol_historical_context_mart, source audited and reported in Bridge result | price/flow features, relative strength and regime conditioning | derived feature not tradable universe; builder price-only availability defect; version-aware six-feature reference tested but not integrated |
| KR-TICK-BOOK | second_data, five_sec_data, orderbook_l1/depth_snapshot and history tables (historical names) | intraday momentum, queue/partial fills, spread, execution realism | event/receipt timestamps, coverage by symbol/day, archive restore, quote depth consistency |
| KR-RANK-SIGNAL-TRADE | ranking_rest_*, trade_signal, paper_trade, signal_feature_live, ai_candidate_outcome | intended-order cohorts, selection bias audit, old strategy failure reconstruction | original experiment ID, fill/cost assumptions, no-fill inclusion, exact cohort, overlap/cash accounting |
| KR-BREADTH-REGIME | market_breadth_*, market_regime, sector/market supplemental snapshots | breadth, risk-on/off, sector leadership, crash/recovery | complete historical dates, release time, symbol denominator, no forward labels |
| KR-INDEX | prior Oct 21 manifests: Naver KOSPI 7,730 rows 1996-01-03..2026-10-20, KOSDAQ 7,574 rows 1996-07-02..2026-10-20; Yahoo separate overlapping series; Oct research v3 KRX-verified 4,133/index 2010-01-04..2026-10-20 per report | market regime and long-horizon stress cases; benchmark | files must be located, hash-checked, official comparison and vintage/rights reviewed; next-session timing only where evidenced |
| GLOBAL-MACRO | FRED/ALFRED, ECOS, US index, futures, rates, FX, oil, SOX; economic_indicator_vintage schema audited; Regime190 Oct 31 register 190 indicators | market regime, external shock, foreign flow conditioning | distinguish vintage from current series, exact publication/revision, entitlement, missing periods |
| CHART-PRIMITIVES | server asset result 25 primitive IDs, including VWAP_RECLAIM, TREND_CONTINUATION, RELATIVE_STRENGTH_LEADERSHIP, BREAKOUT, VOLUME_EXPANSION | preregister candidate hypotheses and compare existing strategies before new development | code inventory not strategy count; actual data and causal tests required |
| BACKUP-RAW-VINTAGE | raw_json in current price/flow tables, possible snapshots/backups/archive files | reconstruct point-in-time observations and historical universe | availability unknown; current raw_json may overwrite; inventory before new data purchase |
| HIST-UNIVERSE | listing/delisting/halt, market move, historical instrument type and corporate actions | remove survivorship and asset classification leakage | no proven complete history; KRX authorization/rights gate remains |
| STRATEGY-EVIDENCE | prior backtests, receipts, logs, SQLite checkpoints, CSV/JSON reports | deduplicate strategy IDs/versions, explain failure, reserve independent future period | locate original files and hashes; old reported returns not official without provenance |

## 3. Existing evidence sources (pinned GitHub, not fresh host scans)

- Private Bridge results/p0_asset_inventory_20261213.json blob 6dbf3db999f5002af1dafa9a16dcfca012a11b97: 25 primitives, validated_strategy_count 0.
- Private Bridge results/p0_price_coverage_20261213_01.json blob 7ffa80d3f754f3b439fd53e529ab6994f52922fe: 798 rows, backtest_ro, transaction_read_only on, writes 0.
- Private Bridge results/p0_price_coverage_20261216_01.json blob 0ec6428744da40b30cc256509200171152a1744f: 285 rows, same read-only guards. Prior signed verification recorded in PROJECT_STATE.
- audits/2026-10-21/dataset_inventory.csv blob 0f4ac45b54cbe72aebcfd056f0be62e8766a25f1.
- market-history/research/daily-index-validation-20261021/daily_index_data_inventory.csv blob b84a05d5d9d388e140308cd75035fb1d6448c7d6.
- market-history/research/krx-crash-warning-v3/data_inventory.csv blob b8d4f67a172fa000d9d48b7110a7d5d0e3154510.
- market-history/research/regime190/indicator_pit_evidence_inventory_20261031.csv blob b05518d68fd580270710986b8c583817cb8a724f: 190 indicator records, do not infer current eligibility.
- PIT_AND_EXECUTION_AUDIT_20261216.md: pinned source audit for overwritten vintages, full-period selection, partial-liquidation bug.
- Server Issue #2 status comment 7668628364 at 14:50:16 KST: three completed jobs, Coordinator BLOCKED_MISSING_EXACT_APPROVAL_SCOPE. This is not a physical inventory.

## 4. Required host audit sequence (pending execution, not authorization to install or dispatch)

1. Identify host identity and timestamp, run read-only lsblk (NAME,TYPE,SIZE,FSTYPE,MOUNTPOINTS,ROTA,MODEL), findmnt (SOURCE,TARGET,FSTYPE), df -hT; map each relevant filesystem/volume. ROTA is a guest-visible hint, not definitive physical device classification. Exclude pseudo filesystems, credentials, private keys, environment/config secrets, unrelated user files and unapproved network mounts. Record exclusions/permission failures.
2. On each approved data root, bounded low-I/O metadata-only traversal, no symlink following, no archive extraction, no content export, no deletion. Record path/relative dataset ID, file format, count, logical and allocated size, first/latest observed file timestamps, partition/date naming, owner access class, source manifest. Enumerate backup/archives with safe format-specific metadata. Hash small manifests and selected files only within explicit I/O budget; full hashing not required during market hours. Distinguish file mtime from actual event/availability timestamps. Keep sensitive raw path lists on host, publish sanitized aggregate to private research evidence only.
3. Use existing backtest_ro read-only transactions, lock timeout 2s and statement timeout 30s; inspect pg_catalog, information_schema, table/partition sizes, tablespaces and relation estimates; bounded indexed date/coverage checks; never unrestricted count/sort of large live tables. Do not claim a complete result for inaccessible schemas. No operational writes or schema changes.
4. Map archive/backup manifests and immutable source versions to datasets and storage locations. Compare hash/coverage and overlaps; recover missing fixture to isolated location only after provenance and restore scope verified. No restoring into production.
5. Validate source rights, historical universe and event/receipt/release/revision/decision timestamps. For each dataset record VERIFIED, PARTIAL, BLOCKED, MISSING, or NOT_APPLICABLE, with evidence date and exact gap. Presence does not imply PIT validity.
6. Select research based on data actually verified: causal index regime diagnostics; tick/book execution diagnostic; price/flow strategies only after required PIT evidence. Reuse same intended-order cohorts and preregister cost, MDD, holdout, capacity criteria; block unsafe backtests rather than silently using current symbols or future revisions.

## 5. Maintenance contract

Update this MD whenever dataset, storage placement, collection schedule, retention, source, rights, or research usage changes. Maintain separate machine-readable per-asset catalog after host metadata is obtained. Each record needs stable dataset ID, mount/device class, logical path/table, provider, format, frequency, universe, coverage start/end, counts/size and units, event/availability/collection/revision evidence, primary key, source/version hash, duplicate/quality flags, rights, retention/restore policy, dependent strategies, last verification, access status and next remediation. No repeated full-disk scans when a fresh manifest exists; prefer incremental checks. Track all unscanned mounts, partial results and errors explicitly. Before new acquisition or study, consult this file plus latest evidence, and append findings to PROJECT_STATE.md. Keep existing read-only Bridge two-handler restriction; no arbitrary SQL or command dispatch. A separate authenticated isolated execution channel or owner-run bounded inventory is needed for actual host measurements. Never invent capacity or invent data.

Current: PHYSICAL_INVENTORY_PENDING, DATABASE_CATALOG_PARTIAL, HISTORICAL_PIT_UNVERIFIED, Phase 5B PROHIBITED. New strategy validations 0; no cost, MDD or return measurement. No live server scan, production DB change, trading, deployment or paid calls in this work.

## 6. First-pass inventory tool (2026-12-16)

`storage_inventory.py` is a bounded metadata-only offline helper, with four fixture tests in `test_storage_inventory.py` passing locally on Python 3.13.5. It emits JSON on stdout: device/mount commands, counts/bytes by known data extension and explicit approved root, omissions and file modification range. No raw file contents, database connection or network. It is **not a full inventory**, does not certify physical media, and cannot provide market-date coverage. Review mount metadata on host before sharing; scan only authorized local data roots, repeat for additional discovered roots after review. Command limits are cooperative; unusual filesystems may require external timeout and exclusion. Real host run and database audit pending. Source blob 453ae0ecfcadf9ca9c44dabdf54579372fc0df6c.

## Host preflight evidence — 2026-12-17 01:14 KST

User terminal: `ROOT_MISSING=/home/kegor2/MyDream2000_US`. Update this root to PATH_MISSING_AT_PREFLIGHT (not data loss; possible relocated files). The wrapper stopped before scan and DB query. Archive mount identity and env-file readability checks passed in the supplied command sequence, but no fresh capacity/coverage evidence or DB authentication result exists. Missing optional roots must be recorded and must not block other safe roots; archive wrong/unmounted must not be scanned as an ordinary root directory. Resolve US dataset location after independent domestic/DB inventory. Evidence branch unchanged at 96bc954212b66f2785c47f5eaf3787f61634ede8.

## Current host evidence — 2026-12-17 KST

First host metadata and scoped read-only database catalog succeeded. For actual measured results, use the private Bridge research/inventory-evidence branch SERVER_DATA_INVENTORY.md. This public file is historical/design context only. The archive scan is partial; US root unavailable; recurring collection not yet verified. Do not duplicate private server detail here.
