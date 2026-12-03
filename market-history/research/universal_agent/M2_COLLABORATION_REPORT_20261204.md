# Phase 4 M2 collaboration report — 2026-12-04

## Outcome

`FAILED`. Two real, read-only, Bubblewrap-confined Codex CLI calls created real
session IDs, but both returned exit code 1 and an empty structured-response file.
The global demonstration budget is exhausted. No model response was accepted,
no follow-up contract was approved, and neither `M2_COLLABORATION_VERIFIED` nor
`M2_REPLAN_VERIFIED` is claimed.

The M1.1 result remains `COMPLETED_EXPLORATORY_NON_PIT` / `INCONCLUSIVE`: 1,714
validation observations, 184 decline events, 698 high-volatility regimes, zero
alerts at cutoff 0.5, Brier improvement 0.0008146457272691782, and a primary 95%
interval of [-0.0012908834242334644, 0.003362310331878842]. It is not a validated
investment strategy and PIT remains unverified.

## Implementation and safety boundary

`m2_collaboration.py` reuses `engine.locked_state`, atomic `write_state`, and the
existing `isolated_codex.call_structured` boundary. It reserves budget before a
call, hashes the prompt/schema/response, records a supplied session ID, refuses
uncertain replay, allows at most one `REVISE` round, and distinguishes injected
test responses from `REAL_CODEX_CLI` calls. The schema prevents model-granted
execution, PIT promotion, simultaneous 2019-2025 selection/independent
validation, non-chronological training, arbitrary tools, and arbitrary actions.

The deterministic next-contract builder would require new sealed independent
data and preserve `PIT_UNVERIFIED`; it was not reached because there was no valid
model response. Existing M1/M1.1 code and evidence were not modified.

## Actual calls and checkpoints

The machine-readable evidence is `m2_actual_call_evidence.json`. Calls used the
same prompt SHA256 `0b380414cc11f5b7d1950af26ad740d47b736ee986a92a273d4b26ff4eb33fba`
and schema SHA256 `431b740162c4674af477aba4e3b34c0dd5d8088cdeb63899edb9322309fe8c65`.

1. Session `01a23c86-e4d6-7f22-9f2d-f0f86c3b68dc`, exit 1, response bytes 0.
   Private state SHA256: `9234dcd66dae23bbe727984b2f97379502a87ee8e53658266aa58fcc4cb5a0f4`.
2. Session `01a23c87-e98e-7e92-b574-4cb63c386387`, exit 1, response bytes 0.
   Private state SHA256: `948def0c2101125387d7a9bdaa85e2daf05aa73bac7c9660ed2376699929af65`.

Both empty response files have SHA256
`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.
The two immutable request reservations and terminal checkpoints suppress an
automatic duplicate. The first attempt lacked a retained diagnostic; the second
copied session/exit fields into the parent checkpoint, but a redaction-order bug
kept the beginning rather than the end of the bounded diagnostic and therefore
lost the actionable CLI error. That bug is now fixed and covered by a unit test;
the historical raw output cannot be reconstructed. No authentication material
is present in tracked evidence.

Post-failure `codex doctor --json` checks on CLI 0.173.0 passed authentication,
configuration loading, provider HTTP reachability, and Responses WebSocket
handshake. Running the same redacted doctor inside the exact Bubblewrap mounts
also passed auth, config, HTTP, and WebSocket checks. The two ephemeral sessions
were absent from the local state/log/history databases as expected, so their
discarded process output could not be recovered. The precise exit-1 cause
therefore remains unverified rather than being attributed to auth or network.

## Tests

Test IDs were collected from the current loaders before relying on historical
counts.

- Universal Agent BASE: 227 collected/executed, 10 failures, 0 errors, 0 skips.
- Universal Agent final HEAD: 235 collected/executed, 10 failures, 0 errors,
  0 skips.
- Final ID delta: 8 new M2 tests, 0 missing BASE tests. All 8 M2 tests pass.
- Focused final M2 + M1 + isolated-Codex regression: 26 passed.
- Regime190 BASE and HEAD: 55 IDs collected in both; unittest reports 50 run,
  3 failures and 8 errors in both because one failing `setUpClass` prevents five
  test methods from running.
- Focused M2 + M1 + isolated-Codex regression: 25 passed.
- Python compilation and `git diff --check`: passed.

The unchanged failures require the absent
`market-history/research/daily-index-validation-20261021/naver_kospi_daily.csv`
(and related reviewed index snapshot). No research SQLite file exists in this
worktree, so there was no SQLite integrity/schema/version check to perform.

## Remaining action

Do not make another model call under this demonstration budget. Diagnose the
Codex CLI exit path without a model call, then create a separately reviewed and
budgeted experiment. If a valid proposal is later accepted, obtain a new sealed
post-2025 holdout or observation-level PIT vintages before independent
evaluation. The inspected 2019-2025 interval cannot be reused to claim
independent validation.

User additional prompts: 0. Platform permission approvals for the two isolated
real calls: 2. Production access, PostgreSQL access, trading access, GitHub push,
PR, merge, and new paid API credentials: 0.
