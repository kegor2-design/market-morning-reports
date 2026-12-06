# EXPERIMENT_EVIDENCE

## Identity

- Job: `kospi_decline_autonomous_research_20261206`
- Contract SHA-256: `e49a0d19d24875ed813a0b9f09d670b2f4417ac8946677e63262b34a4715e2f1`
- Input SHA-256: `b243b958aae4ac360527f8d85e38c2696b8be4379bd77a0833ef977ec2595ae3`
- Data-evidence SHA-256: `8ab2382f39b1f222e791d1f67c8422903f08b5d186cf7d69c2073632686808da`
- Calculation SHA-256: `76a2917f3016f47cafdd71bf1efa8c8b87428adf79d17c949a4117cdc5dea795`
- Result and deterministic recomputation SHA-256:
  `aa2d3b9bffdc7f4b5279a4853d39ee2ad5696f37ee05b15d307f52f4d1c598e8`
- Private final-report SHA-256:
  `a0d5a7e0d4ec5da3ba7068647d881701a584b404385c8f35cacca0b2c19948db`
- Final state SHA-256:
  `ab211b2e9736bca823d1897ce346fb48ec06f0a4922867812dcb87d145d9d84a`

The private final report contains all 1,473 prediction records, per-fold model
scores, training-only thresholds, features and labels. It is reproducible from
the committed contract and code plus the approved read-only snapshot.

## Split and leakage evidence

| Fold | Train n | Last train origin | Last train label endpoint | Validation start | Validation n | Events |
|---:|---:|---|---|---|---:|---:|
| 2013 | 681 | 2012-12-20 | 2012-12-28 | 2013-01-02 | 247 | 14 |
| 2014 | 928 | 2013-12-20 | 2013-12-30 | 2014-01-02 | 245 | 5 |
| 2015 | 1,173 | 2014-12-22 | 2014-12-30 | 2015-01-02 | 248 | 16 |
| 2016 | 1,421 | 2015-12-22 | 2015-12-30 | 2016-01-04 | 246 | 8 |
| 2017 | 1,667 | 2016-12-22 | 2016-12-29 | 2017-01-02 | 243 | 1 |
| 2018 | 1,910 | 2017-12-20 | 2017-12-28 | 2018-01-02 | 244 | 29 |

The independent verifier re-read 3,939 selected rows and checked every validation
origin, five-session endpoint, label and five-feature vector. It separately
recomputed Brier, AUPRC, AUROC and both confusion matrices for all five models.
Result: `ok=true`, errors `[]`, prediction rows `1,473`, events `73`.

## Protocol

- Features: 20-session volatility, 5- and 20-session prior returns, 60-session
  drawdown and 20-session downside RMS; all end at `t-1`.
- Models: fold prior, original volatility bins, unweighted logistic,
  class-balanced logistic and balanced-logistic temporal-OOF Platt calibration.
- Alert rules: fixed `0.5` and the fold-specific 0.90 quantile of training-only
  temporal-OOF scores.
- Uncertainty: paired moving-block bootstrap of Brier-loss differences, 20-session
  blocks, 1,000 deterministic replicates.
- No network, operating DB, trading, production write, PIT promotion or
  2019–2025 tuning occurred.

## Failure history retained

- Legacy and unweighted point improvements had confidence intervals crossing
  zero.
- Class weighting worsened Brier by 0.135874 and generated 277 false positives
  at the budget threshold.
- Temporal Platt calibration improved absolute calibration error but reversed
  the useful rank point estimate; AUPRC was 0.03786.
- A first synthetic regression fixture produced too few temporal calibration
  events and correctly failed closed. The fixture frequency was repaired; no
  research result, threshold or source data changed.
- A preliminary private checkpoint was superseded solely to add observation-level
  independent verification. It is retained as
  `.universal_private/kospi_decline_autonomous_research_20261206_pre_independent_verifier`.

## Regression and duplicate-suppression evidence

- Candidate regression: Universal Agent 267/267 and Regime190 60/60, with no
  failures or skips (327/327 total).
- Base ID set: 264 Universal Agent tests. Candidate ID set: 267. Missing base
  IDs: zero. Added IDs: the zero-alert diagnostic, purged walk-forward
  independent recomputation, and prediction-tampering rejection tests.
- Exact-base isolated replay: Universal Agent 264/264 and Regime190 60/60 after
  restoring hash-identical copies of the approved untracked research inputs
  (324/324 total).
- Repeated terminal resume preserved state SHA-256
  `ab211b2e9736bca823d1897ce346fb48ec06f0a4922867812dcb87d145d9d84a`
  and final-report SHA-256
  `a0d5a7e0d4ec5da3ba7068647d881701a584b404385c8f35cacca0b2c19948db`;
  model calls and repair jobs remained zero.
