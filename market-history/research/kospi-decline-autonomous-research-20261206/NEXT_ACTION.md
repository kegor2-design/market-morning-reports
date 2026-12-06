# NEXT_ACTION

## Established here

- M1.1 emitted zero alerts because `max(probability)=0.1136637 < 0.5`, not
  because the 698 high-volatility regimes were filtered away.
- The old signal has modest coarse rank separation, but neither it nor the
  compact model has uncertainty-bounded internal Brier improvement.
- Class weighting raises scores and false alarms without calibration; temporal
  calibration cannot repair unstable rank discrimination.

## Unsupported

- A lower cutoff alone does not establish predictive value.
- The compact prior-close feature set is not supported as a stable improvement.
- No independent future performance, strict PIT validity or trading value has
  been demonstrated.

## Worth testing next, only after prerequisites

1. Obtain observation-level KRX or equivalent vintages with first-publication
   time and revision history, then freeze the exact feature/estimator contract.
2. Reserve a genuinely unused future interval or separately sourced index series;
   do not reuse 2019–2025 as an independent holdout.
3. Predeclare one follow-up hypothesis motivated by the observed regime
   instability, such as a fixed term-structure or breadth feature with verified
   availability. Require source-level PIT evidence before joining it.
4. Set a minimum event count per fold and report both event-cluster and
   session-block uncertainty. The 2017 fold had only one event.

Until those conditions are met, the correct next status is completed exploratory
research with `INCONCLUSIVE`, not `BLOCKED_ACTION_REQUIRED`: no additional action
is required to finish this approved study, but stronger claims require new data.
