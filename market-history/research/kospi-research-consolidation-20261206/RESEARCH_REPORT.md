# RESEARCH_REPORT — KOSPI research consolidation

## Consolidated verdict

`CURRENT_RESEARCH_CONCLUSION: INCONCLUSIVE`

`NEXT_INDEPENDENT_EXPERIMENT: PROTOCOL_READY / EXECUTION_NOT_READY`

The three studies are internally reconcilable once their populations are kept
separate. They use the same hashed snapshot and the same endpoint label—close
`t` to close `t+5` return at or below -3%—but they do not evaluate the same
years. No exploratory result is promoted to independent predictive evidence.

## Population and design comparison

| Item | M1.1 initial study | Probability/rank follow-up | Alert Utility |
|---|---|---|---|
| Role | Frozen two-bin volatility study | Purged expanding walk-forward comparison | Utility analysis of sealed follow-up predictions |
| Source rows admitted by contract | 2010-01-04–2025-12-30, 3,939 | 2010-01-04–2025-12-30, 3,939 | Same source and parent predictions |
| Training | 2,194 origins; endpoints through 2018-12-28 | Expanding training before each 2013–2018 fold, with five-session purge | None; no refit |
| Evaluation origins | 2019-01-02–2025-12-22 | Six folds, 2013-01-02–2018-12-28 | Same 2013–2018 1,473 predictions |
| Valid observations | 1,714 | 1,473 | 1,473 |
| Positive labels | 184 | 73 | 73 |
| Event rate | 10.7351% | 4.9559% | 4.9559% |
| Five-session event clusters | 55, independently reconstructed here | 28 | 28 |
| Overlap treatment | Label-level metrics; corrected 20-session block bootstrap | Five-session purge plus 20-session block bootstrap | Five-session event clustering plus 20-session block bootstrap |
| Score | Two probabilities from lagged volatility bins | Fold prior, legacy bins, three logistic variants | Sealed unweighted-logistic score |
| Alert rule | Fixed probability cutoff 0.5 | Fixed 0.5 and training-only 10% budget thresholds | Retrospective top 5%/10%; contract-triggered five-session cooldown |
| Status | Stored initial artifact said SUPPORTED; corrected uncertainty result is INCONCLUSIVE | INCONCLUSIVE | INCONCLUSIVE |

The `184/1,714` rate and `73/1,473` rate differ because 2019–2025 and
2013–2018 experienced different event frequencies and contain seven versus six
evaluation years. The feature/label timing is the same. The later 60-session
feature warm-up occurs before the first 2013 fold and does not turn these into
comparable samples. Metrics from the two populations must not be subtracted or
ranked as if they were one holdout.

## M1.1 artifact reconciliation

The immutable initial M1.1 report is bound to Git
`1edc3656b7149385cc67227b70d6a40fe978ea54`, contract
`e4ec89e3752d0021a6dd59b976e286f2073edf7089d1feb49ac7bc8b3a3786b6`,
and Coordinator hash
`58f3ae11f8b7c280b84716b7d0e81461a3e21597ea0ab535475c933035773c89`.
It recorded a positive Brier point improvement and `SUPPORTED`, without the
later block-bootstrap fields in that stored result.

The subsequently revised tracked contract and calculation independently
reproduce the same 1,714 observations, 184 events, 698 high-volatility regimes
and zero alerts, but add the required dependence-aware uncertainty rule. The
Brier improvement is 0.0008146 with a 20-session 95% interval of
`[-0.0012909, 0.0033623]`. The interval crosses zero, so the consolidated and
current conclusion is `INCONCLUSIVE`. The initial artifact remains unchanged as
historical evidence; it is not treated as the final efficacy verdict.

## Final performance assessment

- Zero alerts at 0.5 occurred because the frozen M1.1 probabilities were only
  0.04959 and 0.11366. The 698 high-volatility rows were an input bin, not alerts.
- On the distinct 2013–2018 sample, unweighted logistic AUPRC was 0.05940 versus
  the 0.04956 event-rate baseline. AUROC was 0.50613.
- Its Brier score was 0.04734 versus 0.04710 for a constant validation event-rate
  probability and 0.04813 for the fold-prior baseline. The choice of baseline
  matters and neither comparison establishes stable forecast value.
- Top-5% precision was 8.11% and top-10% precision was 7.43%, versus 4.96%
  overall. Their precision-minus-rate block intervals both included zero.
- The 73 overlapping labels represented 28 clusters. Top-decile 11 positive
  labels represented only four clusters, so seven positives were duplicates.
- Five-session cooldown reduced alerts from 148 to 37 and duplicates from seven
  to zero, but reduced captured clusters from four to three.
- Per-year performance was unstable, including zero top-decile hits in 2014 and
  2016 and only one total event in 2017.

These facts show weak point separation but insufficient independent, stable and
PIT-qualified evidence of useful decline-alert performance.
