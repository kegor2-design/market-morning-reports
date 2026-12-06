# RESEARCH_REPORT — KOSPI decline autonomous research

## Verdict

`AUTONOMOUS_RESEARCH_COMPLETED` / `INCONCLUSIVE` / `EXPLORATORY_NON_PIT`

The zero-alert result was caused directly by a cutoff mismatch: the frozen M1.1
model can emit only `0.0495878` or `0.1136637`, so neither score can reach the
fixed `0.5` cutoff. The 698 high-volatility observations are the upper input bin,
not 698 predicted alerts. There was no later filter that removed alerts.

The approved data contains weak point-estimate separation, but this study did
not establish a stable improvement. In 2013–2018 purged walk-forward predictions
(1,473 observations, 73 events), the best unweighted compact model improved
Brier score by `0.0007852` versus the fold training-prior baseline and raised
AUPRC from `0.04884` to `0.05940`; its 20-session paired block-bootstrap 95%
interval was `[-0.0003538, 0.0018597]`. It includes zero. The preselected
class-balanced-plus-Platt model also failed the fixed success rule.

## Research question and hypotheses

- H1 — cutoff mismatch: supported as a diagnosis, not as proof of predictive
  improvement. Training-only score thresholds produce alerts, while `0.5` does
  not.
- H2 — rank/calibration: unsupported under the fixed success rule. Some raw
  scores have weak point rank value, but probability and rank improvements are
  unstable; calibration cannot create missing discrimination.

No additional hypothesis was opened. The unweighted and class-balanced variants
were predeclared class-imbalance diagnostics, and all failures were retained.

## Data and evaluation limits

The input is the read-only 7,730-row NAVER KOSPI snapshot collected on
2026-10-21, SHA-256
`b243b958aae4ac360527f8d85e38c2696b8be4379bd77a0833ef977ec2595ae3`.
Observation-level first-publication time and vintage history are unavailable,
so `PIT_VERIFIED` is not claimed.

Model selection used no 2019–2025 outcome. Six expanding outer folds validate
2013 through 2018. Features end at close `t-1`; the label is close `t` through
close `t+5 <= -3%`. Each fold excludes training origins whose label endpoint
could reach the validation boundary. Scaling, fitting, Platt calibration and
the 10% alert-budget threshold use training-only data. The existing 2019–2025
interval is diagnostic reproduction only.

## Experiment results

| Model | Brier | AUPRC | AUROC | Brier improvement vs prior (95% block CI) | Budget alerts / TP / precision / recall |
|---|---:|---:|---:|---:|---:|
| Fold training prior | 0.048130 | 0.04884 | 0.43289 | baseline | 0 / 0 / n.a. / 0% |
| Legacy volatility | 0.047373 | 0.05876 | 0.49723 | 0.000757 `[-0.000305, 0.001730]` | 88 / 9 / 10.23% / 12.33% |
| Logistic unweighted | 0.047344 | 0.05940 | 0.50613 | 0.000785 `[-0.000354, 0.001860]` | 66 / 6 / 9.09% / 8.22% |
| Logistic balanced | 0.184004 | 0.06860 | 0.54057 | -0.135874 `[-0.157942, -0.116743]` | 291 / 14 / 4.81% / 19.18% |
| Logistic + temporal Platt | 0.047911 | 0.03786 | 0.37095 | 0.000219 `[-0.001529, 0.001662]` | 54 / 3 / 5.56% / 4.11% |

The event rate was 4.96%. Class weighting increased apparent rank point metrics
but grossly inflated mean probability to 40.83% and harmed Brier score. Temporal
Platt calibration reduced ECE to 0.00749 but did not preserve out-of-fold rank;
its AUPRC fell below baseline. The unweighted model had the best point Brier and
ECE 0.00512, yet its uncertainty interval crossed zero.

## Existing-model diagnosis

The exact M1.1 population was reproduced: 1,714 observations, 184 events and 698
high-volatility regimes. The high bin contained 86 events (12.32%) versus 98 in
the low bin (9.65%), yielding AUROC 0.53370 and AUPRC 0.11476. Thus the model had
coarse, modest rank separation, not no separation. Its mean forecast was 7.57%
against an observed 10.74%, with 10-bin ECE 0.03167. The validation event rate
had shifted above the 6.28% training prior. These facts separate the causes:

- model: only two score levels and weak discrimination;
- threshold: `0.5` exceeds the maximum `0.1136637` score;
- postprocessing: no extra suppressing filter was found;
- data: event-rate shift and non-PIT snapshot uncertainty remain.

The reproduced Brier score is `0.0969934069`, exactly matching M1.1. This
confirms baseline and validation-code consistency; it does not make 2019–2025 a
new holdout.

## Final conclusion

Lowering the cutoff can create usable-sized alert sets, and the legacy signal's
budget precision was above the internal event rate. However, neither the legacy
model nor the compact alternatives showed uncertainty-bounded Brier improvement,
and the added calibration experiment failed to retain rank separation. Therefore
`EXPLORATORY_IMPROVEMENT_SUPPORTED` is not declared. The result is a completed,
negative-to-uncertain exploratory study rather than a software failure.
