# Existing GitHub–Vultr research connection: next execution gate

Decision (2026-12-16 KST): retain the existing Plus + GitHub + Vultr workflow. No plan upgrade, paid API calls, SSH key sharing, new exposed endpoint, arbitrary command queue, production edits or authority expansion. Current live Bridge v1 still recognizes only CHART_RESEARCH_INVENTORY and PRICE_DATA_COVERAGE. Do not register new request types until a separately approved and tested handler is actually installed.

## First host measurement — one-time owner-run fallback

The current conversation has no authenticated Vultr shell. The operator may run the following pinned metadata-only helper on the existing unprivileged Vultr account. This is not an automatic dispatch. The helper itself was recorded as 4/4 local fixture tests at bc61f51a; host run remains unverified. Requires existing gh CLI authentication, git, Python 3 and GNU timeout. No credentials are printed or requested. Run after market-sensitive work, review roots as local research storage first; skip unavailable/unapproved mounts. Full output remains in a private directory, not published automatically.

```bash
(
  set -euo pipefail
  umask 077
  test "$(id -u)" -ne 0
  work="$(mktemp -d "$HOME/md2k-inventory.XXXXXXXX")"
  repo=kegor2-design/market-morning-reports
  pin=bc61f51ac557b469d017f8d6edcf7366a7a333d1
  path=market-history/research/development_bridge/storage_inventory.py
  gh api "repos/$repo/contents/$path?ref=$pin" --jq .content | base64 -d > "$work/storage_inventory.py"
  test "$(git hash-object "$work/storage_inventory.py")" = 453ae0ecfcadf9ca9c44dabdf54579372fc0df6c
  timeout 180s nice -n 15 python3 -I -B "$work/storage_inventory.py" \
    --root /home/kegor2/MyDream2000 \
    --root /home/kegor2/MarketMorningPublisher \
    --root /home/kegor2/MyDream2000_US \
    --root /mnt/mydream_archive \
    --max-entries 20000 --max-seconds 15 > "$work/inventory.json"
  python3 -m json.tool "$work/inventory.json" >/dev/null
  sha256sum "$work/inventory.json"
  printf 'PRIVATE_INVENTORY=%s\n' "$work/inventory.json"
)
```

Only share a reviewed, sanitized summary of devices/mounts/roots, omissions and counts/bytes; do not publish sensitive mount sources or paths. This first-pass scan is explicitly partial and extension-based. Identify missing mounts from metadata and scan further authorized roots separately. No automatic assumption that SSD/HDD guest metadata is physical media. Never scan unrestricted /, system or credential roots.

## DB catalog — separate fixed read-only task

`database_catalog_readonly.sql` in this directory is a candidate for PostgreSQL 16. Use only the existing approved backtest_ro connection, e.g. an already configured libpq service, not a new credential in chat. The fixed script begins read-only transaction, asserts exact role/read-only setting, bounds lock and query times, lists non-system schema counts and up to 5000 relation metadata rows in public/archive/eie, tablespaces and SELECT availability; estimates are not actual size/row counts. Compare scope count against cap. No live data rows queried. Static review only; local PostgreSQL and host access unavailable, so integration and SQL execution are NOT TESTED. Never send as arbitrary SQL to the current Bridge. If executed by owner, keep output private pending review. Additional schema scopes need explicit review; do not infer absence from exclusions.

## Automation completion gates

1. Obtain actual source snapshot and SHA of live Research Bridge/worker/handler code (non-secret files only), plus current source/schema/dispatch mapping. If not available, continue local independent work without inventing its interface.
2. Design isolated, fixed-purpose storage/catalog handlers with allowlisted roots, read-only role, bounded I/O, sanitized metadata, stable versioned result format, replay denial, and explicit owner authorization. No remote shell or arbitrary path/query parameters.
3. Validate code and fixtures in isolated branch and host sandbox; only then revise capability protocol through approved deployment path. Existing two-handler worker is unchanged until this point.
4. Execute one authenticated, bounded request and independently verify signed result, exact code hashes and coverage. Update SERVER_DATA_INVENTORY.md and PROJECT_STATE.md using actual evidence; distinguish unscanned/failed mounts and incomplete historical coverage.
5. Maintain incremental inventory and data-driven strategy queue. PIT and historical-universe gates remain, no official strategy results from metadata or synthetic tests.

This runbook is preparation, not evidence of host scan, database query, new handler installation or unattended execution. Phase 5A PIT_UNVERIFIED / Phase 5B PROHIBITED.
