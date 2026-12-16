# Fixed catalog pilot — owner-run verification

This is a **one-time**, metadata-only pilot using the existing private evidence channel, not an expansion of the worker capability. It installs exact reviewed source files to a new private local directory, leaves existing Worker/cron/production directories unchanged and uses the already approved local read-only database authentication. Do not use a production account or disclose the env file. No auto-fetch or arbitrary remote execution. Before running, confirm this is the same trusted local backtest_ro env file used for the successful inventory pilot.

```bash
(
set +x
set -euo pipefail
umask 077
test "$(id -u)" -ne 0
BASE="$HOME/.local/share/md2k-catalog-pilot-v1"
REPO="kegor2-design/market-morning-reports"
install -d -m 700 "$BASE"
exec 9>"$BASE/cycle.lock"
flock -n 9
TMP=""
trap 'if test -n "$TMP"; then rm -f -- "$TMP"; fi' EXIT
for SPEC in \
 catalog_pilot.py:f8a093f646bce7d980c50590dd36a43aa96579ae \
 catalog_recipe.py:30ecda96940dfe06b0ea9ac6d0f72e60a33dc7f0 \
 execution_catalog_reference.py:0615b6e5db2c09215f83c00591b2f4e5b6f5b3e5 \
 execution_schema_catalog_readonly.sql:466c7a764740f446cbc9b3275406d5b3d88a91c1
do
    FILE="${SPEC%%:*}"
    HASH="${SPEC#*:}"
    if ! test -e "$BASE/$FILE"; then
        TMP="$(mktemp "$BASE/.download.XXXXXXXX")"
        gh api "repos/$REPO/git/blobs/$HASH" --jq .content | base64 -d > "$TMP"
        test "$(git hash-object "$TMP")" = "$HASH"
        mv -- "$TMP" "$BASE/$FILE"
        TMP=""
    fi
    test "$(git hash-object "$BASE/$FILE")" = "$HASH"
done
test -r "$HOME/mydream2000_backtest_ro.env"
source "$HOME/mydream2000_backtest_ro.env"
test "${DB_USER:-backtest_ro}" = "backtest_ro"
test "${DB_NAME:-trading}" = "trading"
export PGPORT="${DB_PORT:-5432}"
export PGPASSWORD="${DB_PASSWORD:-${DB_PASS:-${PGPASSWORD:-}}}"
nice -n 15 python3 -I -B "$BASE/catalog_pilot.py"
)
```

Expected on success: PRIVATE_RECEIPT and CATALOG_PUBLISHED. The receipt is private; GitHub metadata only is written create-only to execution-catalog-evidence/<job>.json in the existing private research/inventory-evidence branch. It is unsigned; verify repository, actor, commit, blob and exact source pins. Do not print DB env or raw catalog. On CATALOG_BLOCKED, check same job's receipt/publication before retry. No cron auto-activation; no supported Bridge handler added. After success, use actual column/index evidence for safe bounded historical coverage; exact current worker source and independent deployment approval remain necessary to integrate the handler. No strategy claim.
