# NEXT_EXPERIMENT_PROTOCOL

## Readiness status

`PROTOCOL_READY / EXECUTION_NOT_READY`

Execution is blocked until a single final model artifact, a PIT-qualified future
source, an immutable prediction ledger and an unopened evaluation period are
approved and sealed. The current 2013–2018 and 2019–2025 outcomes are development
evidence and may not be reused as a new independent test.

## Frozen hypothesis

One fixed prior-close score, evaluated after the prior session's final value is
available, will rank the risk that KOSPI close `t+5` is at least 3% below close
`t`. The score must outperform a frozen training-prior probability in Brier
loss and show event-cluster ranking utility on a genuinely unseen period.

No new threshold, feature or cooldown may be selected after the future ledger
starts. A change creates a new model version and a new, later evaluation period.

## Timing contract

- Decision time: after source publication and validation of the final close for
  session `t-1`, before using close `t`.
- Features: only observations whose recorded `available_at` is no later than the
  decision timestamp.
- Forecast origin: close `t`; outcome maturity: official close `t+5` plus the
  source's correction waiting period.
- Label: `close(t+5) / close(t) - 1 <= -0.03` on the official session calendar.
- Missing, late or corrected rows fail closed and retain their original audit
  record; they are not silently imputed or replaced.

## Model and policy freeze

Before the first future forecast, store and hash:

1. exact training rows and availability metadata;
2. feature code and ordered feature list;
3. scaler parameters, coefficients/intercept and probability mapping;
4. one alert-budget threshold and one cooldown rule, or an explicit no-alert
   policy;
5. calendar version, label code and event-cluster rule;
6. environment lock, Git SHA, contract SHA and independent verifier SHA.

The current walk-forward study has fold-specific fitted models and is not itself
a single deployable frozen artifact. Creating that final artifact is a separate
pre-evaluation step and must not inspect future outcomes.

## Immutable prediction preservation

Each prediction record must be written before label maturity with model version,
input row hashes, score, alert decision, decision timestamp and previous-record
hash. A daily root hash must be committed to an approved append-only or
write-once store controlled separately from the research process. Corrections
append a new record referencing the original; they never rewrite it.

Local atomic files and Git history alone do not prove that a prediction existed
before its outcome. Evaluation is not ready until the external commitment and
retention policy are approved and tested.

## Primary evaluation

- Keep every eligible session; exclude only predeclared missing/late conditions.
- Group positive origins separated by at most five sessions into one event
  cluster. An alert captures a cluster if a predeclared alert occurs within its
  eligible lead window. Report label-level metrics only as secondary diagnostics.
- Primary probability tests: paired block-bootstrap Brier improvement over the
  frozen prior and AUPRC improvement over event rate. Both 95% lower bounds must
  be above zero for statistical support.
- Primary operational test: event-cluster capture must exceed a randomized
  timing baseline with the same number of alerts and the same cooldown, with a
  positive 95% lower bound. Report cluster precision, recall and false alerts.
- Also report calibration, AUROC, monthly concentration, earliest crossing time,
  missing forecasts and all corrections. No metric may be silently substituted.

## Minimum evaluation and stopping

Do not open results before both 504 eligible sessions and 30 matured event
clusters are available. Use a fixed maximum of 1,260 sessions. If 30 clusters
have not occurred by the maximum, finish as `INCONCLUSIVE_INSUFFICIENT_EVENTS`;
do not extend or change thresholds after viewing results.

Use moving-block intervals with a predeclared primary 20-session block and 5/60
session sensitivity checks. Event-cluster resampling is reported as a secondary
dependence analysis. The evaluation contract, model artifact and ledger roots
remain hidden from modification while outcomes accumulate.

## Disclosure control

Before the stopping rule is met, expose only collection health, missing-data
counts, ledger integrity and budget usage. Do not expose scores joined to future
labels, interim AUPRC/Brier, threshold performance or model comparisons. The
first unblinded evaluation is final for that model version.
