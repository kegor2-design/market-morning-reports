# Research evidence: PIT collection and execution accounting

2026-12-16 KST. Status: source-audited, synthetic counterexample verified, real strategy evaluation BLOCKED. No operational changes. Reference production commit 1626920da2e99d8904767baedd48ad97114fef39, not independently verified as deployed.

## A. PIT data collection audit

Source ops/kis_historical_backfill.py blob 0d0d61b04417dd5c85dbfe8eb18d3ac3394b74bf:
- Lines 120–122, 228–230, 268–302: availability is assigned by _available_at(d), not observed per-version publication. collected_at records current collection. Backfilled values cannot be certified from those timestamps alone.
- Lines 170–172: price request is explicitly adjusted. Lines 307–364: price, investor, credit and short rows overwrite values, availability, collection time and raw_json on (market_date,symbol) conflict. Current raw_json does not prove prior versions were retained elsewhere.
- Lines 407–443: candidate scope is resolved across the requested range from ranking_rest, trade_signal and paper_trade; ALL reads current symbol_master. Neither alone establishes the point-in-time tradable universe. Full-range candidate resolution may condition earlier dates on later membership.
- Next: independently obtain original version archives, release records, adjustment factors, historical listing/delisting/halt history and exchange sessions; verify rights. If absent, retrospective PIT certification remains blocked; start a separately approved prospective append-only research dataset rather than relabeling current rows. No DB schema modification now.

## B. Partial liquidation accounting defect

Source scripts/collect_realistic_execution_shadow.py blob 58cf106140c8876c65d99db1db4710d24e7edcb2:
- Lines 253–332: fill simulator returns quantity and VWAP; FILLED is a threshold classification, not necessarily full liquidation.
- Lines 418–433: exit uses entry quantity, but gross/net return is computed from entry and exit VWAP whenever both exist. PnL delta multiplies by entire entry filled value even when exit only covers part of it. Lines 492–498 aggregate non-null returns independently of residual quantities.
- Lines 203–247: depth lookup prefers forward quotes and falls back to previous snapshots. Replay must retain receipt timestamps, signed age and quote match type; a forward quote can model post-submission execution but cannot be used to select the entry. A previous quote is not evidence of a subsequent fill.

Synthetic counterexample (local Python decimal calculation, not market data or a backtest): entry 100 shares at KRW 10,000, exit 60 shares at KRW 10,100, mark remaining 40 at KRW 9,800. Source default buy/sell fee each 0.000140527, sell tax 0.0015 (historical code assumptions, not a current tax claim). Legacy price-only return +0.820254073%; quantity-aware marked inventory return -0.3134686362%, excluding future liquidation cost. Assert legacy > 0, inventory-aware < 0, remaining shares = 40: PASS. Total nominal fee/tax rate 17.81054 bps. No inference about actual historical trade results.

## C. Frozen diagnostic evaluation contract (research proposal, not a new strategy)

ID MD2K-EXEC-ACCOUNTING-001 v1; status HOLD_FOR_VERIFIED_DATA. Reuse same paper-trade IDs and exact underlying source window from the prior realistic execution experiment; original receipt/window, samples and counts not recovered here. No new strategy ID counted as validated.
1. Preserve all intended orders, no-fill, partial-fill, rejected, open residual and completed states. Require positive integer executed shares, actual timestamped fills, unique event IDs, nonnegative remaining inventory, fees/tax by execution date, explicit terminal mark/liquidation policy. No phantom sale of residual shares.
2. Compare same intended order cohort with staged execution models: recorded paper baseline; delay/quote match; spread/depth and partial quantities; explicit costs; residual inventory valuation; portfolio/cash/overlap limits. No changing entry rules across comparisons. Attribution order is fixed; interactions separately reported.
3. Report P&L in KRW, capital-normalized return, daily equity MDD, number of intended and filled orders, fill/partial/no-fill ratios, residual value and duration, data coverage and exclusions, market regime splits. Null mark or unverifiable event = blocked, never zero.
4. Preregister costs and sizes before evaluation; use historical schedule and actual brokerage assumptions, sensitivity at 1x/1.5x/2x transaction-cost stress, and no reuse of previously opened holdout as independent future validation. Proposed stress multipliers are diagnostic choices, not optimized parameters.
5. Require independently verified PIT, comparable cohorts and historical receipts before executing market-data backtests. Separate future fixed-forward period; freeze candidate and parameters before its first session. No deployment or trading. Formal performance unmeasured, Phase 5A PIT_UNVERIFIED, Phase 5B PROHIBITED.

Next independent work: implement quantity-aware execution-accounting reference and fixture regressions, then audit original June evidence against this contract. Continue work queue without waiting for a routine user response; blocked live data does not block offline diagnostics.
