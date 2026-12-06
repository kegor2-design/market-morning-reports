# EXPERIMENT_EVIDENCE

## Identity

- Job: `kospi_decline_alert_utility_20261206`
- Base code: `0f16d70308ac2065bf8840ead992a47e264d2a47`
- New contract SHA-256:
  `99eacaf7bb7db26600048b11eb17fb21a0c52762e32b11bd90a5cab3cb43c7a2`
- Parent Job: `kospi_decline_autonomous_research_20261206`
- Parent report SHA-256:
  `a0d5a7e0d4ec5da3ba7068647d881701a584b404385c8f35cacca0b2c19948db`
- Parent contract SHA-256:
  `e49a0d19d24875ed813a0b9f09d670b2f4417ac8946677e63262b34a4715e2f1`
- Input SHA-256:
  `b243b958aae4ac360527f8d85e38c2696b8be4379bd77a0833ef977ec2595ae3`
- Result/recomputed SHA-256:
  `9580cda42d53acc7a8ac83a6b81f4056167279f1b4a9c1b2624455468b13263d`
- Independent calculation SHA-256:
  `0e3a69a7111bfdd00d8b4d2efbb890843e87de31843c8160c10cc63d197e3332`
- Private final-report SHA-256:
  `dcac6ab9f63b6747895ea52c8b9d94110eb5a767b9446e5eb9835e00441ffd7a`
- Final state SHA-256:
  `5dc43e798a73c65a5d791512a7c25c986625dd16f6acacb77422dfe838a732c8`

## Independent verification

The verifier independently re-read the parent report and source rows, checked
all 1,473 dates, origin indexes, five-session endpoints and labels, reconstructed
28 overlapping event clusters, ranked both top-tail sets, recomputed confusion
counts and moving-block intervals, and repeated the cooldown selection rule.
Result: `ok=true`, errors `[]`.

The parent deterministic result and new result both passed canonical SHA-256
checks. A test that altered reported positive-label counts was rejected, and a
test with a changed parent report hash failed closed.

## Key arithmetic

| Measure | Value |
|---|---:|
| Population | 1,473 |
| Positive labels | 73 |
| Event rate | 4.9559% |
| Independent event clusters | 28 |
| Top-5% precision / lift | 8.1081% / 1.636x |
| Top-10% precision / lift | 7.4324% / 1.500x |
| Top-5% rate difference 95% block CI | -5.6348pp to +16.3340pp |
| Top-10% rate difference 95% block CI | -3.4876pp to +10.3415pp |
| Parent primary AUPRC / baseline | 0.05940 / 0.04956 |
| Parent primary Brier / constant-rate Brier | 0.04734 / 0.04710 |

The constant-rate Brier score is slightly better than the primary model's Brier
score, while the parent's fold-prior Brier is worse. Neither comparison changes
the inconclusive utility verdict.

## Regression and idempotency

- Focused utility, parent research and Coordinator tests: 22/22 PASS.
- HEAD Universal Agent regression: 271/271 PASS.
- HEAD Regime190 regression: 60/60 PASS.
- Total HEAD regression: 331/331 PASS, no failures or skips.
- Exact base `0f16d70` evidence: 327/327 PASS.
- Existing test files changed: zero; four new utility tests added.
- Terminal resume left state and final-report SHA-256 unchanged.
- Duplicate model calls, repair jobs and research executions: zero.
