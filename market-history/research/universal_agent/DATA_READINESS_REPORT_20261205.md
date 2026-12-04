# Phase 4 Data Readiness Report — 2026-12-05

## Finding

Status: `EVIDENCE_ACTION_REQUIRED`. Existing local data support exploratory
work and audit, but do not supply historical point-in-time vintages or a sealed
independent KOSPI evaluation sample. No existing research is promoted to
`PIT_VERIFIED`.

## Data inventory summary

| Dataset / record | Period and source | Collection time / history | Use and license evidence | PIT level |
|---|---|---|---|---|
| NAVER KOSPI daily XML/CSV | 1996-01-03–2026-10-20; NAVER chart endpoint | Retrieved 2026-10-21 05:00:09 UTC; one snapshot, no dated revisions | M1.1 input; NAVER redistribution/internal research terms not documented in reviewed manifest | `PIT_UNVERIFIED`; no first-publication or revision history |
| NAVER KOSDAQ daily XML/CSV | 1996-07-02–2026-10-20; NAVER chart endpoint | Retrieved 2026-10-21 05:00:10 UTC; one snapshot | Held as validation fixture; license terms not documented in manifest | `PIT_UNVERIFIED` |
| Yahoo KOSPI daily | 1996-12-11–2026-10-20; Yahoo chart API | Retrieved 2026-10-21 04:49:45 UTC; current history snapshot | Cross-check only; 12 mismatches against NAVER within overlap; official verification false; redistribution rights not evidenced | `PIT_UNVERIFIED` |
| Yahoo KOSDAQ daily | 2000-10-16–2026-10-20; Yahoo chart API | Retrieved 2026-10-21 04:49:46 UTC; current history snapshot | Cross-check; not independent PIT evidence; license terms unverified | `PIT_UNVERIFIED` |
| M1.1 KOSPI study | Signals 2010-01-04–2025-12-31; single NAVER snapshot | Input gathered 2026-10-21; training through 2018-12-31; validation 2019-01-01–2025-12-31 | Deterministic, 0 model calls, no network; exploratory only; licensed official vintage absent | `PIT_UNVERIFIED` |
| Regime190 indicator evidence inventory | 190 indicators, audit dated 2026-10-30/31 | Per-source retrieval/vintage frequently absent or unparsed | 71 PIT_BLOCKED, 21 CALCULATION_PENDING, 98 SOURCE_MISSING; 0 verified, 0 eligible; license often marked “check provider terms” | No indicator has passed PIT gate |
| Regime190 KRX crash warning external | KRX sessions through 2026-10; US rates from Fed H.15/current official download | Historical release alignment partly recorded; no first-vintage archive | README marks exploratory; Cboe license needed for non-personal use; ALFRED needs separate key; licensed indices not ingested | Publication-time candidate only; vintage unverified |
| M2 v2 response/checkpoint | Research commentary on M1.1 result | Codex response 2026-12-04; response SHA `f7da62db54f64893ed82ef4be360fde378b4a1884556f65c1a2e9dc6f6bcbcc3` | Existing verified structured response; not a data source and cannot certify PIT | `UNVERIFIED`; no PIT promotion |

MMP paths found under other local worktrees are copies of research artifacts,
not independent source vintages. No row-level provenance demonstrated that
would turn a copy into a separate observation history. No operating database
was queried.

## Holdout separation

The M1.1 contract uses training through 2018-12-31 and validation from
2019-01-01 through 2025-12-31. That interval is already consumed for model
evaluation and M2 discussion; it cannot be called independent or reused for
selection. Data through 2026-10-20 are also present in the same snapshot and
must be considered inspected if they were surfaced in any downstream analysis.

Proposed future evaluation window: observations with forecast origins from
2027-01-04 through 2029-12-31, with full five-session outcomes ending by
2029-12-31. Keep this window sealed from model, feature, threshold, and
calibration selection. Start only after a licensed PIT source is approved and
prospectively archived. Dates are a proposal, not an authorization or claim
that data are available.

## PIT feasibility

The reviewed KOSPI evidence says KRX authenticated daily data are available
from 2010-01-04, and Public Data Portal coverage from 2020-01-01 with next
business-day updates. Neither reviewed route documents historical observation
first-publication timestamps and revisions. Current official-value agreement
cannot reconstruct what was available on a past decision date. Therefore these
routes may support future prospective capture, but historical PIT sufficiency
requires a vendor/authority confirmation that licensed vintage history exists.

## Minimum prospective capture design

For every observation and every capture, preserve immutable raw responses plus
SHA256, source/dataset identifier, observation date, provider publication time,
first-seen time, retrieval time (UTC), effective/as-of time, revision sequence,
supersedes link, units/adjustment basis, schema version, parser version, and
license/retention classification. Store append-only snapshots, never overwrite
prior vintages. Record request parameters and provider notices. Daily capture
must happen after stated publication availability; audit late revisions and
missing observations. A PIT verifier must join each feature to the latest
vintage available strictly before the decision timestamp and retain the join
trace. Separately escrow the sealed future labels and access log.

## Actions and approvals

Already completed: local manifest and evidence inspection, hash checks against
the recorded files, holdout identification, and a documented prospective
collection plan.

Requires user approval before execution: selecting a vendor/authority, API key
or authenticated access, paid license/subscription, retention/redistribution
rights, and acquisition of independent sealed evaluation data. Until then,
continue only offline exploratory analysis and deterministic audits on already
approved files.

## Artifact index

- `PIT_EVIDENCE_MATRIX_20261205.csv`
- `HOLDOUT_USAGE_MATRIX_20261205.csv`
- `DATA_ACQUISITION_PLAN_20261205.md`
- `NEXT_ACTION_20261205.md`

No code, model-call, operating database, trading, or external API actions were
performed. Existing M1.1, M2, continuation evidence and tests were preserved.
