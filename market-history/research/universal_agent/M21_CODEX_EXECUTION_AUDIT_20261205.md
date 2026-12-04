# Phase 4 M2.1 Codex execution failure audit — 2026-12-05

## Result

`ROOT_CAUSE_PARTIALLY_IDENTIFIED`.

No new Codex model call was made. The existing two-call budget remains exhausted
at 2/2, both historical calls remain failed, and neither historical request nor
checkpoint was reset. M2 collaboration is still unverified.

## Confirmed execution-path defect

Both historical calls recorded the reviewed schema SHA256 as
`431b740162c4674af477aba4e3b34c0dd5d8088cdeb63899edb9322309fe8c65`, but the
files actually mounted as `/work/schema.json` have different SHA256 values:

- attempt 1: `690a99d7e1d5eb9433fff667a97929f86a7922bc408fef53876d859342de16a8`
- attempt 2: `7c4df9f59e9cfe96182b2d9cc57af7b597e648445ee54e9d87d5132f71805730`

The difference is deterministic: `call_structured` used the generic
`write_state` helper to serialize the output schema. That helper adds an
`updated_at_utc` field. It therefore changed both the reviewed schema and its
hash immediately before execution. The two mounted schemas differ from each
other because the injected timestamps differ. This is a confirmed integrity
and execution-path defect.

Both calls returned exit code 1 and produced empty response files. The original
actionable stderr tail was not preserved, so the evidence cannot prove that the
mutated schema was the only cause of exit 1. Authentication and provider
connectivity had passed host and identical-Bubblewrap doctor checks after the
failures. The precise historical backend rejection remains unknown.

## Limited corrections

- Copy the reviewed JSON schema byte-for-byte with an atomic, durable write and
  verify its digest after replacement.
- Persist a pre-execution manifest binding the Codex binary, executed schema,
  prompt, command, timeout, working directory, stdin, capture mode, and sandbox.
- Preserve independently redacted stdout and stderr tails with original lengths
  and truncation flags.
- Treat timeouts as uncertain and suppress automatic replay.
- Count durable M2 reservations across state directories under a global lock so
  a new directory cannot reset the exhausted two-call budget.

The command contract remains Bubblewrap-confined, read-only, ephemeral, and
uses supported Codex CLI 0.173.0 options. No production, database, trading,
credential, service, or security-policy change was made.

## Verification

- BASE `ea6c0220ceccdc5cee8b8f3ef9b83f7b51be360a`: 235 test IDs.
- Audited tree: 244 test IDs, 9 added M2.1 tests, 0 missing BASE tests.
- Focused M2.1/M2/isolated-Codex tests: 26/26 PASS.
- Process-recovery isolation rerun: 7/7 PASS.
- Full Universal Agent run: 244 executed, 13 failures. Ten match BASE exactly;
  three process-start timing failures appeared only under the loaded full run
  and passed in isolation.
- BASE and audited-tree comparison suite: 13 executed in each, with the same 10
  failures and the same assertions. All are downstream of the absent reviewed
  `daily-index-validation-20261021/naver_kospi_daily.csv` snapshot: seven
  single-case failures plus two parameterized interruption cases in
  `test_kr_analysis_repair`, and `test_whole_goal_deadline.test_normal`.

The new fixed-runner tests cover valid structured output, exit 1 with empty
output, exit 1 diagnostics, malformed and partial JSON, timeout, interruption
resume, exhausted budget, checkpoint reuse, exact schema copy, and command
construction. Fixed-runner results are not counted as real Codex success.

## Re-execution readiness

The corrected path is regression-tested but an actual Codex retry is not
currently authorized. The minimum useful new experiment budget is one call,
under a separately reviewed contract/job. Before approval, require a clean
committed tree, byte-exact schema preflight, unchanged or revalidated CLI
options, enabled execution-manifest and diagnostic capture, a bounded timeout,
and explicit preservation of the two historical failed jobs. Do not resume or
overwrite either uncertain historical call.
