# Phase 4 M2 Live Collaboration Verification — 2026-12-05

## Verdict

`M2_COLLABORATION_VERIFIED: false`

The separately approved Job performed exactly one real Codex CLI call. The
provider rejected the response schema before generation, so no structured
response or model-derived Coordinator decision was available. The call was not
retried.

## Job and budget

- Job ID: `kospi_volatility_feedback_m2_live_20261205`
- Git HEAD at execution: `c6c27c722081beaa754e2313975581a6cc4a1fca`
- Real Codex calls: `1`
- Reserved calls: `1`
- Remaining calls: `0`
- Exit code: `1`
- Timeout: `false`
- Session ID: `01a241ba-cd27-7841-8b92-1a7e3b723017`
- Coordinator result: `FAILED / UNVERIFIED`
- Coordinator next action: `REVIEW_UNCERTAIN_OR_INVALID_CALL`

## Evidence hashes

- Contract: `5508512f6c530fbf4b625b48aed3c49ef1afc873ce3cf3853feecb5bb89ff5fe`
- Coordinator: `0dec1f5c232bcc4dc23b99d433fc50d148ae4dc3bb9668a3012b8e3340edbab4`
- Codex binary: `fd23df981d9e8453e0ce40dd40017ea0d171bc46d78e47dde3ce793ee31d9d63`
- Input: `14717afb180bb696b5421336c0bcb68d6ad1cbe21856cb3fa357550d563564c0`
- Executed schema: `431b740162c4674af477aba4e3b34c0dd5d8088cdeb63899edb9322309fe8c65`
- Command: `870f694dc8dce66ee55b12bbaabbe5bdad9c4d2a812e3683385a6eafcdbd963f`
- Execution manifest: `5fdc92e42a9a85cd2848cfd09b1e95a53d8f617a73aad7a3c781a6a048447447`
- Request record: `cab63776c4ea1883d3f24c416cb5c14493601321c37928fad1246e2b42002fa4`
- Response (empty file): `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`
- Final report: `db6ebcf5b8b3018757bc473e9e1221659dd8feb53405dbb68095dd6e3fc3378b`
- Final checkpoint: `ec71d3c57f5336b73b20a8477b99fcdee3797ca978a776fd6ee5d95ea49ffab1`

Private evidence root:
`.universal_private/m2-live-collaboration-20261205`

## Exact failure

Codex CLI 0.173.0 reached the provider, but the provider returned HTTP 400 with
`invalid_json_schema`: at
`/properties/proposal/properties/primary_metric`, the response schema must
specify a `type`. The schema used a `const` constraint without an explicit
type. The preserved diagnostic is complete (`stderr_chars: 2798`, not
truncated), and the output file is zero bytes.

## Preservation and next required action

The historical failed Job remains at two calls used and zero remaining; its
tracked evidence was not modified. The new Job has an independent checkpoint
and a one-call exhausted budget. Before any separately approved future call,
all `const`-only response-schema properties must be made provider-compatible by
adding their explicit JSON types, then schema contract tests and the M2.2
preflight must be rerun. This report does not authorize another model call.
