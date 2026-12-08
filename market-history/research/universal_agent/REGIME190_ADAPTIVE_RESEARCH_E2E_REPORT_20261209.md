# Regime190 Adaptive AI Research E2E Report

## 1. Scope and final status

- Parent Research Job ID: `regime190_adaptive_research_pilot_20261206`
- BASE: `85a162353e36d8d52e3bfd73fce3d764857f88d8`
- Data classification: `EXPLORATORY_NON_PIT`
- Actual Codex calls: 6/6; all six exited 0 and have schema-validated responses and execution manifests.
- `AI_COLLABORATION_VERIFIED`: **true** by host execution audit.
- `AUTONOMOUS_RESEARCH_COMPLETED`: **true** by host execution audit.
- `ADAPTIVE_RESEARCH_VERIFIED`: **true** by host execution audit.
- Overall blanket `INCONCLUSIVE`: **false**. Experiment 1 met its frozen exploratory rule; experiment 2 was inconclusive.
- No PIT promotion, untouched-holdout claim, operational signal claim, trading action, production access, external data collection, push, PR, merge, or deployment occurred.

The final AI Reviewer returned `INVALID` for the combined claim set. It accepted the scientific result split and acknowledged that experiment 2 was executed and recalculated, but its input intentionally lacked host execution manifests and therefore could not substantiate the process claims. The model decision is preserved. Process status is derived separately from host-owned call manifests, response hashes, checkpoints, and independent recalculation, rather than model self-attestation.

### Follow-up: execution evidence recovery (2026-12-09)

The exact Parent Job was found at `.universal_private/regime190_adaptive_research_pilot_20261206` in the BASE worktree. Its six actual call directories contain request, response, schema, and execution manifest files. The exact report and Job ID were also searched across all registered Git worktrees and `/home/kegor2/progress`; no other copy of this Parent Job was found. Nearby Job directories were not used as evidence.

For calls 1–6, recomputed manifest SHA-256 values match the call ledger and request sidecars respectively: `79ea9263f2702fe23157e14e875d0564741afff7b19f46da3825c6a4e52a2805`, `f55e823684147545c8199f437b54b74f7ebafd124ed734a7b76138923f751ad7`, `7b3962b3ffcb07889b4f2431b078077dbc89148c2f441540b1cab8dcb564fd12`, `44d4a1e101e5d35dc3b8d27e29e1d98ecce69ac3c23f4018da18b1dfa2537677`, `590c1c5559888685d2ecab36fed5e7c68b56dbffe9e07afcacf5716b24c56845`, `2698ec532ebbb25e63cff07cf6bfb58890d312d7ffefaf1f77ee390310f19aac`. Requests bind each to the exact Parent Job, call number, role, input hash, response hash, and exit code; the response files validate against their saved schemas. All six roles and outputs correspond to the report ledger.

The precise omission was in the code that assembled call 6's prompt: it passed both compact experiment summaries and claim strings, but not the five preceding calls' host evidence. The recorded final Reviewer input SHA-256 is `8ada4908859a6ee84fd1a2118a7f2cfbd47c9780edf65d1e904516492c6f853d`. The call 6 execution manifest is generated only after that input is sent, so it cannot be evidence in its own prompt; host audit verifies call 6 after completion. The prior `INVALID` response and its bytes remain unchanged.

The future Reviewer contract now supplies calls 1–5 only after deterministic checks of their actual request, manifest, response, schema, ledger identity, role, exit status, and recomputed hashes. Missing files, byte/hash mismatch, a different Job ID, or a different role/call are rejected before Reviewer invocation. Regression tests cover valid evidence, missing evidence, altered manifest bytes, foreign Job identity, and role mismatch. The FINAL_REVIEWER prompt explicitly identifies this evidence field as required for process claims.

## 2. Inputs and frozen design

| Item | Value |
|---|---|
| KOSPI rows | 7,730; 1996-01-03 to 2026-10-20 |
| KOSDAQ rows | 7,574; 1996-07-02 to 2026-10-20 |
| Paired dates | 7,574 |
| KOSPI SHA-256 | `b243b958aae4ac360527f8d85e38c2696b8be4379bd77a0833ef977ec2595ae3` |
| KOSDAQ SHA-256 | `a3cccdd46ef9b6eb3cb6edf69f753f3b4e888f2b887b7b26f4c2e31126ade9fd` |
| Target | KOSPI close(t+5) / close(t) - 1 <= -3% |
| Feature cutoff | close(t-1) |
| Fold 1 | train 2005-2011; validate 2012-2014; five-session target purge |
| Fold 2 | train 2005-2014; validate 2015-2017; five-session target purge |
| Excluded | previously inspected 2019-2025 interval |
| Alert threshold | training-score 0.90 quantile, frozen before results |
| Uncertainty | paired 20-session moving-block bootstrap, 1,000 replicates |

The train label endpoint precedes validation start in both folds: 2011-12-29 before 2012-01-01 and 2014-12-30 before 2015-01-01. The independent verifier recomputed 1,477 prediction rows, 57 positive rows, 24 event clusters, prior-close features, labels, fold and pooled metrics, and calculation hashes from the raw input files.

## 3. First hypothesis and independent review

The initial Researcher selected `KOSPI_VOLATILITY_DRAWDOWN`: a logistic model using prior-close `volatility20` and `drawdown60` versus the fold training prior.

The independent Reviewer approved it only as frozen exploratory research and required:

1. explicit prior-close feature and t..t+5 label alignment audit;
2. five-session boundary purge;
3. event-cluster metrics and dependence-aware uncertainty;
4. unchanged features, folds, model, label, threshold and success rule;
5. disclosure of adaptive selection, overlapping labels, non-independent folds, no untouched holdout, and `EXPLORATORY_NON_PIT` status.

The Contract Researcher froze the original candidate and incorporated all requirements. The host then executed exactly that contract.

## 4. Experiment 1 result

`KOSPI_VOLATILITY_DRAWDOWN` met the frozen exploratory success rule.

| Metric | Baseline | Candidate |
|---|---:|---:|
| Pooled Brier | 0.04493543 | 0.03968758 |
| Pooled AUPRC | 0.04120311 | 0.04632132 |
| Alerts | 1,477 | 0 |
| Precision | 0.03859174 | undefined (no alerts) |
| Recall | 1.0 | 0.0 |
| Event clusters captured | 24/24 | 0/24 |

- Fold 1 Brier: 0.05101992 baseline vs 0.04485724 candidate.
- Fold 2 Brier: 0.03882618 baseline vs 0.03449687 candidate.
- Paired Brier improvement: 0.00524785.
- Moving-block 95% interval: [0.00362401, 0.00674668].
- Result: `SUPPORTED_EXPLORATORY`.
- Calculation SHA-256: `3e21e84dfb682eaf8da72e38f42650b1fa166df99f643f7799150eb24c4a8b98`.

This statistical rule success does **not** establish a useful alert. The frozen threshold produced zero candidate alerts and zero captured event clusters. The all-row constant-prior baseline and zero-alert candidate are reported without post-hoc threshold changes. Operational predictive value is not demonstrated.

## 5. Adaptive follow-up selection and review

After receiving experiment 1, the Follow-up Researcher selected the distinct remaining executable candidate, `KOSDAQ_RELATIVE_WEAKNESS_INCREMENTAL`. It proposed adding prior-close KOSDAQ-minus-KOSPI 20-session relative return to the frozen KOSPI volatility20/drawdown60/return20 baseline.

The Follow-up Reviewer separately approved the bounded execution and required preservation of the frozen design, exact reporting of degenerate alert counts, feature/label alignment and purge audits, cluster-level reporting, and disclosure that the second choice was made after experiment 1. `RATE_SPREAD_LAG` remained non-executable because local historical release/vintage evidence was insufficient.

## 6. Experiment 2 result

`KOSDAQ_RELATIVE_WEAKNESS_INCREMENTAL` did not meet the frozen success rule.

| Metric | Baseline | Candidate |
|---|---:|---:|
| Pooled Brier | 0.03988679 | 0.03987358 |
| Pooled AUPRC | 0.04643813 | 0.04364903 |
| Alerts | 0 | 0 |
| Recall | 0.0 | 0.0 |
| Event clusters captured | 0/24 | 0/24 |

- Fold 1 Brier: 0.04523505 baseline vs 0.04519674 candidate.
- Fold 2 Brier: 0.03451677 baseline vs 0.03452876 candidate; candidate worse.
- Paired Brier improvement: 0.00001321.
- Moving-block 95% interval: [-0.00012649, 0.00013829], crossing zero.
- Pooled AUPRC declined.
- Result: `INCONCLUSIVE`.
- Calculation SHA-256: `ab2ed424d1a26a269df85bc5be1456b932e240ff395d8a2eb152789240d6e5e8`.

The independent verifier returned `ok=true` with no errors. There is no incremental support for KOSDAQ relative weakness under this frozen exploratory contract.

## 7. Call ledger

| # | Role | Exit | Response SHA-256 | Manifest SHA-256 |
|---:|---|---:|---|---|
| 1 | INITIAL_RESEARCHER | 0 | `aba8dfe4ef7336adb5fb79effeb3e70b4b2ad0ccce4f7e0b73cf3cffccd89f7e` | `79ea9263f2702fe23157e14e875d0564741afff7b19f46da3825c6a4e52a2805` |
| 2 | INITIAL_REVIEWER | 0 | `3e242390bcb87ffac9f4ed6314ee60583798b8b7f81d58778a4edc175ce28e36` | `f55e823684147545c8199f437b54b74f7ebafd124ed734a7b76138923f751ad7` |
| 3 | CONTRACT_RESEARCHER | 0 | `b5a128ee55b7649719edb61ab57fbf346cb34c864d01c07e3b4da6adcd8b044e` | `7b3962b3ffcb07889b4f2431b078077dbc89148c2f441540b1cab8dcb564fd12` |
| 4 | FOLLOWUP_RESEARCHER | 0 | `e44a86b930ec5e26fba756c50279b7211adedfc8ad87958b31de92952c7824aa` | `44d4a1e101e5d35dc3b8d27e29e1d98ecce69ac3c23f4018da18b1dfa2537677` |
| 5 | FOLLOWUP_REVIEWER | 0 | `f50963130696e6722027eff29d16e3ae276c835c87468088b4d7b19f55a591ab` | `590c1c5559888685d2ecab36fed5e7c68b56dbffe9e07afcacf5716b24c56845` |
| 6 | FINAL_REVIEWER | 0 | `be19274ca76b8a9de8723067c342f91fcd23dc41523da8408c877a26cdce65ec` | `2698ec532ebbb25e63cff07cf6bfb58890d312d7ffefaf1f77ee390310f19aac` |

There were no automatic retries. Call 4 was initially reserved and rejected by host validation before any schema, execution manifest, response, or Codex process existed because row-level predictions made the prompt exceed 20,000 characters. The same reservation number was reused only after proving that no external side effect had begun. Six actual model processes ran, not seven.

## 8. Code errors repaired during execution

1. Row-level prediction records were incorrectly included in follow-up model context. They remain in the evidence checkpoint but model context now uses bounded aggregate metrics.
2. The resume path had a local-import error before experiment 2 verification. Calls 4 and 5 were preserved and never replayed; only deterministic calculation resumed.
3. Resume logic could repeat already verified role calls. Each role now reuses its saved decision and only a demonstrably prelaunch reservation can be resumed.
4. Workflow outcomes incorrectly depended on Final Reviewer self-attestation even though it did not receive process manifests. Host execution evidence now determines workflow outcomes while preserving the Reviewer decision.
5. The final checkpoint hash was computed before the state writer changed `updated_at_utc`. The timestamp is now frozen before hashing. Stored and independently recomputed state SHA-256 match.

No scientific threshold, test expectation, frozen contract, input data, or prior completed Job was weakened or reset.

## 9. Verification and invariants

- Targeted adaptive suite: 6/6 PASS.
- Universal Agent: 277/277 PASS.
- Regime190: 60/60 PASS.
- Total HEAD: 337/337 PASS.
- BASE: 331/331 PASS from the preserved baseline evidence.
- Existing test IDs removed or renamed: 0. The evidence contract regression adds one test method covering five required evidence cases.
- Python compileall: PASS.
- JSON schema and probe validation: PASS; valid probe accepted, invalid probe rejected.
- `git diff --check`: PASS.
- Input hashes after execution match the approved hashes.
- Existing `m2-live-v2-20261205` fixture was restored into this worktree from five mutually matching preserved copies; source files were not modified.
- New Job state only: `.universal_private/regime190_adaptive_research_pilot_20261206`.
- State payload SHA-256: `b88b6322e73d14aee31d8d4a8cd77aa3da2bfa1e0766e0ee46173979e736407f`; independently recomputed value matches.
- User instructions needed after task reissuance: 0.

## 10. Final conclusion

The adaptive workflow itself is verified: a real Researcher selected experiment 1, a separately contextualized Reviewer changed its contract requirements, the experiment ran and was independently recalculated, a Researcher used that result to choose a distinct experiment 2, another Reviewer approved the frozen follow-up, and experiment 2 ran and was independently recalculated.

Scientifically, only the first frozen rule is supported at an exploratory non-PIT level, and even that model generated zero alerts. The second hypothesis is inconclusive. Neither result is PIT-verified, untouched-holdout evidence, an operational warning system, an investment strategy, or evidence of trading performance.

The final local commit SHA and clean-worktree status are reported in the handoff after the self-referential report file is committed.
