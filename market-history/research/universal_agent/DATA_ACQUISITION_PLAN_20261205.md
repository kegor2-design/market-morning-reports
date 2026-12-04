# Data Acquisition Plan — 2026-12-05

## Approval gate

No acquisition is authorized by this plan. Before contacting or downloading
from a source, approve the provider, credential/API-key use, fee, internal
research rights, retention/redistribution limits, and independent-holdout
custodian.

## Source selection requirements

Request written confirmation from KRX or a licensed vendor that it can supply
KOSPI daily observations with (a) historical first-publication/availability
timestamps, (b) every correction/revision vintage and effective time, (c) raw
and adjusted value definitions, and (d) rights for internal model research and
sealed evaluation. If none can provide archived vintages, use an approved
prospective daily capture; this cannot retroactively make 1996-2026 history
PIT-verified.

## Capture and custody

Capture after each provider publication. Store raw payload, request metadata,
source identifier, observation timestamp, published-at, retrieved-at UTC,
first-seen-at, revision identifier, supersedes identifier, payload SHA256,
parser/schema version and license class in append-only, access-logged storage.
Retain each snapshot. Do not replace old data with corrections. Reconcile
missing sessions and late revisions while preserving original values and
timestamps.

At daily decision cutoff, construct features only from vintages whose
available-at timestamp is strictly earlier than that cutoff. Save the exact
row-to-vintage join and code/config hashes. Independent custodian seals labels
and future outcomes; model developers receive no labels before the model,
features, comparator, metrics, thresholds, exclusions and rejection rules are
frozen.

## Proposed evaluation

- Proposed forecast-origin window: 2027-01-04–2029-12-31.
- Include a row only if its full five-session label endpoint is no later than
  2029-12-31.
- Primary metric: paired Brier-score improvement over a training-only frozen
  event-rate prior; report block-bootstrap confidence interval.
- Secondary descriptive metrics: calibration by predeclared bins, PR-AUC,
  recall/precision at a predeclared threshold; do not tune cutoff on sealed
  evaluation data.
- Report event count, base rate, coverage, missingness, PIT join violations,
  and uncertainty. Any future-availability join or missing vintage blocks a
  PIT claim.
- Open the sealed evaluation once after protocol and artifact hashes are
  committed; no model or threshold changes afterward.

## Current approved work

Offline inventory, validation of recorded hashes, PIT feasibility assessment,
and protocol drafting are complete. No network fetch, API key, paid data, or
external account was used. Wait for explicit source/license/access approval.
