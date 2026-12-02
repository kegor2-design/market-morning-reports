# Autonomous Research Coordinator M1

M1 adds one bounded research-job path around the existing atomic checkpoint and
lock implementation. A JSON contract seals the goal, hypothesis, source path and
SHA256, PIT rule, chronological windows, verdict criteria, budgets, permissions,
and outputs. The state path follows:

`CREATED -> PLANNING -> DATA_CHECK -> RESEARCH -> VALIDATION -> REPORT -> COMPLETED`

Failures are classified as `DATA_MISSING`, `CODE_ERROR`, `TEST_ERROR`, `TIMEOUT`,
or `ENVIRONMENT_ERROR`, with at most two attempts. Missing PIT evidence is
terminal `BLOCKED_DATA` and is reported externally as `BLOCKED_ACTION_REQUIRED`.
That path writes a hash-bound `blocked_report.json`; a terminal resume performs
no work and does not rewrite the checkpoint.

Codex is an optional, one-call planning reviewer through the existing isolated
caller. Its structured output is recorded but cannot authorize a source, PIT,
calculation, validation, or completion. The deterministic Coordinator owns those
gates. Execution integrity (hashes and independent recomputation) is distinct
from the semantic validity of the fixed assertion, which remains a review claim.
When `planner_mode` is `codex`, the state directory must be under the existing
repository-root `.universal_private` isolation root; an unavailable secure caller
is an environment failure and is never bypassed.

The checked-in KOSPI contract deliberately records `PIT_UNVERIFIED`. The local
snapshot has a reviewed SHA256 but was collected in 2026 as a historical series;
first-publication timestamps and revision vintages are unavailable. M1 therefore
checks the real file and blocks before calculation instead of presenting an
exploratory result as PIT-valid research.

M1.1 adds a separate `EXPLORATORY_NON_PIT` contract without changing that strict
contract. It may calculate only after preserving the non-PIT grade, a one-session
lag, fixed chronological splits, input/evidence hashes, independent recomputation,
and an explicit historical-revision warning. Its completion outcome is
`COMPLETED_EXPLORATORY_NON_PIT`, never `COMPLETED_VERIFIED`.

Run on this host:

```text
PYTHONPATH=market-history/research /home/kegor2/stock_env/bin/python -B -m universal_agent.m1_coordinator start \
  --contract market-history/research/universal_agent/m1_kospi.contract.json \
  --state-dir /home/kegor2/progress/autonomous-research-m1/kospi-short-decline
```

Use `resume`, `status`, or `result` with the same arguments. Resume reuses a
terminal checkpoint without rerunning work. No network, database, service,
order, deployment, or production write action is registered in this module.
