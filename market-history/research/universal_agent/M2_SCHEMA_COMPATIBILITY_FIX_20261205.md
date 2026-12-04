# M2 Structured Output Schema Compatibility Fix — 2026-12-05

## Verdict

`READY_FOR_SEPARATELY_APPROVED_LIVE_CALL`

This verdict covers schema repair and offline verification only. No Codex model
subprocess was executed, and no live round trip is claimed.

## Reproduced failure and repair

The exhausted Job `kospi_volatility_feedback_m2_live_20261205` retained the
provider error:

`invalid_json_schema`: at
`/properties/proposal/properties/primary_metric`, the schema must specify a
type.

The source schema and the copy actually mounted for that call both had SHA256
`431b740162c4674af477aba4e3b34c0dd5d8088cdeb63899edb9322309fe8c65`.
The failure therefore came from the reviewed schema, not substitution during
execution.

Explicit types were added without changing any field, allowed value, constant,
permission, or decision meaning:

- String enum: `decision`, `action`, `data_requirement`,
  `classification_cutoff_role`, `next_task`
- String const: `primary_metric`, `pit_status`
- Boolean const: `time_ordered_training`,
  `reuse_2019_2025_for_selection_and_validation`, `execution_authorized`

The repaired schema SHA256 is
`9f5883976708c9cc9c1ba62479ba60db0cb678a47ff8e08f57af65ba96711c32`.

## Offline compatibility preflight

The M2 Coordinator now fails before call reservation and before the Codex
runner if any check fails:

1. JSON parsing
2. Draft 2020-12 meta-schema validation
3. Root-object and supported-keyword checks
4. Explicit type checks for every nested property and array item
5. Exact `required == properties` and `additionalProperties: false` for every
   object
6. Enum/const value-to-type agreement and provider depth/size limits
7. A valid representative response
8. Rejection of an invalid `primary_metric`
9. Existing byte-exact copy, execution-manifest binding, and immediate
   pre-execution SHA verification

Audit result: 3 objects, 23 properties, 5 enums with 15 values, 5 constants,
maximum depth 3, no nullable properties, valid probe PASS, invalid probe
REJECTED.

The rules were compared with the OpenAI Structured Outputs documentation on
2026-12-05. The documentation requires all fields to be required,
`additionalProperties: false` on objects, and a supported JSON Schema subset.
This is an offline compatibility claim only. Provider acceptance by the exact
future Codex CLI/model combination remains an online verification item.

## Regression

- Pre-fix regression: failed at `$/properties/decision` because the first enum
  inspected had no explicit type; the historical provider traversal reported
  `proposal.primary_metric`.
- Post-fix M2 focused suite: 21/21 PASS.
- Timeout, checkpoint, duplicate-call, and process recovery focused suite:
  32/32 PASS in 13.441 seconds.
- BASE `1de162b237c847032865d56f032c4bb4c50bfe8f`: 244 test IDs.
- Final tree: 248 test IDs; missing BASE IDs 0; added IDs 4.
- Full final-tree regression: 248/248 PASS in 246.883 seconds; failures 0,
  errors 0, skips 0.
- Python compilation, JSON parsing, shell syntax, and `git diff --check`: PASS.

The existing read-only inputs remain unchanged:

- KOSPI SHA256:
  `b243b958aae4ac360527f8d85e38c2696b8be4379bd77a0833ef977ec2595ae3`
- KOSDAQ SHA256:
  `a3cccdd46ef9b6eb3cb6edf69f753f3b4e888f2b887b7b26f4c2e31126ade9fd`

Both files remain mode `0444`.

## Failed Job preservation

The failed Job was not resumed, reset, or edited. Its budget remains 1/1 used
and zero remaining. Preserved hashes:

- State: `ec71d3c57f5336b73b20a8477b99fcdee3797ca978a776fd6ee5d95ea49ffab1`
- Final report: `db6ebcf5b8b3018757bc473e9e1221659dd8feb53405dbb68095dd6e3fc3378b`
- Historical mounted schema:
  `431b740162c4674af477aba4e3b34c0dd5d8088cdeb63899edb9322309fe8c65`
- Historical M2 evidence:
  `3049fa043c7ebeda7fc5e444e8105dc6e603b52b31ad92c51c031600c80a4304`

The private state directory remains mode `0700`; evidence records remain mode
`0600`.

## Remaining online verification

A future provider-side schema acceptance and complete Coordinator round trip
requires a separately approved new Job and model-call budget. This report does
not authorize that call and does not alter the exhausted Job.
