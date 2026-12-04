# Phase 4 M2.2 final execution preflight — 2026-12-05

## Verdict

`READY_FOR_ONE_APPROVED_CALL`.

This is a readiness result, not an authorization or a successful Codex
collaboration claim. No Codex subprocess or model call was made. The two prior
failed calls and their exhausted 2/2 budget remain unchanged.

## Execution-integrity preflight

The dry preflight used the reviewed M2 contract prompt, installed Codex CLI
0.173.0 binary, and reviewed M2 response schema without starting a subprocess.

- reviewed and staged schema SHA256:
  `431b740162c4674af477aba4e3b34c0dd5d8088cdeb63899edb9322309fe8c65`
- schema byte comparison: equal
- Codex binary SHA256:
  `fd23df981d9e8453e0ce40dd40017ea0d171bc46d78e47dde3ce793ee31d9d63`
- M2 input SHA256:
  `0b380414cc11f5b7d1950af26ad740d47b736ee986a92a273d4b26ff4eb33fba`
- dry command SHA256:
  `bb96abc9c46e3e5d3c3e0470ae4edc16cadaa335960cdc6b92a0647066622283`

The command digest includes its temporary work path and is evidence for this
dry preflight only. A future approved call must record its own command digest.

The launch path now re-hashes the binary, prompt, complete command, and staged
schema immediately before `subprocess.run`. It compares them with the durable
execution manifest and fails closed on any mismatch. A mutation injected after
manifest creation is rejected by the existing M2.1 test. The staged schema is
also mounted separately over `/work/schema.json` with Bubblewrap `--ro-bind`,
preventing the agent sandbox from changing it.

Diagnostic tails, timeout uncertainty, checkpoint reuse, duplicate suppression,
and cross-directory global budget enforcement remain covered by the focused
tests. State serialization is not used for the reviewed schema.

## Historical data fixture recovery

The former ten BASE failures required both index series referenced by the
tracked `naver_source_manifest.json`. Read-only ignored copies were restored
from an existing approved worktree only after matching the manifest:

- KOSPI: 7,730 rows, SHA256
  `b243b958aae4ac360527f8d85e38c2696b8be4379bd77a0833ef977ec2595ae3`
- KOSDAQ: 7,574 rows, SHA256
  `a3cccdd46ef9b6eb3cb6edf69f753f3b4e888f2b887b7b26f4c2e31126ade9fd`

Both files are mode 0444 and remain Git-ignored. No data was generated, fetched,
or written to an operating database. The prior 13-test comparison group now
passes 13/13, resolving all ten previously matching BASE failures.

## Process timing stabilization

The three full-suite failures were not worker timeout defects. Their subprocess
helper inherited the suite's repository-root current directory, so
`python -m universal_agent.research_job` exited before worker readiness because
the package root was not deterministic. Isolated runs happened to use the
correct directory.

The helper now sets the package-root child CWD explicitly. Fixed three-second
sleeps were replaced in the process tests with durable ready/release fixture
checkpoints. Worker identity, SIGKILL, attachment, restart count, artifact
verification, duplicate count, and termination assertions were preserved.

## Regression and safety

- BASE `1de162b237c847032865d56f032c4bb4c50bfe8f`: 244 test IDs.
- final tree: 244 test IDs; missing 0, added 0.
- M2.1/M2/isolated-Codex focus: 26/26 PASS.
- process recovery: 7/7 PASS in isolation and in the full suite.
- former environment-failure comparison: 13/13 PASS.
- full Universal Agent regression: 244/244 PASS in 253.412 seconds; failures 0,
  errors 0, skips 0.
- Python compilation, JSON parsing, and `git diff --check`: PASS.

The six historical request/checkpoint/report hashes exactly match the M2.1
evidence. No production code path, database, service, trading component,
credential, Codex policy, external API, GitHub branch, PR, or deployment was
modified.

## Required future authorization

One new call may be technically attempted only after a separate explicit
approval creates a one-call budget for a new reviewed contract/job. It must not
reset, resume, or overwrite either historical failed job. The future run must
retain the same read-only Bubblewrap boundary, preflight manifest, bounded
timeout, diagnostic capture, and no-duplicate policy.
