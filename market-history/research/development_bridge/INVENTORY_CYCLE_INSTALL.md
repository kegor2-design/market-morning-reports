# Fixed inventory cycle — owner activation

This is a fixed-purpose data audit, not a remote shell or general development executor. Existing Bridge main and two-handler contract unchanged. The private research/inventory-evidence branch is non-executable; no signed Bridge result is claimed.

Prerequisites: unprivileged kegor2 account, existing owner gh authentication, git, Python 3, psql, approved backtest_ro connection. Verify fixed roots are authorized local data storage (no network mounts). Run after market close. --publish permits sanitized block device, root aggregates, scoped relation and tablespace names and estimates to the private evidence branch; no raw data rows, error logs, mount sources or credentials. Omit --publish for local-only pilot.

```bash
(
  set -euo pipefail
  umask 077
  test "$(id -u)" -ne 0
  BASE="$HOME/.local/share/md2k-inventory-v1"
  install -d -m 700 "$BASE"
  REPO=kegor2-design/market-morning-reports
  for SPEC in \
    storage_inventory.py:453ae0ecfcadf9ca9c44dabdf54579372fc0df6c \
    database_catalog_readonly.sql:c0efc0bb82a4e021ad525da886a13da6e5cf9744 \
    inventory_cycle.py:18215776b6011697fdebdc2d6fdfe58f3942f5ed
  do
    FILE="${SPEC%%:*}"; HASH="${SPEC#*:}"
    TMP="$(mktemp "$BASE/.download.XXXXXXXX")"
    gh api "repos/$REPO/git/blobs/$HASH" --jq .content | base64 -d > "$TMP"
    test "$(git hash-object "$TMP")" = "$HASH"
    if test -e "$BASE/$FILE"; then
      test "$(git hash-object "$BASE/$FILE")" = "$HASH"
      rm "$TMP"
    else
      mv "$TMP" "$BASE/$FILE"
    fi
  done
  for ROOT in /home/kegor2/MyDream2000 /home/kegor2/MarketMorningPublisher /home/kegor2/MyDream2000_US /mnt/mydream_archive
  do
    if test -d "$ROOT"; then
      FS="$(findmnt -n -o FSTYPE -T "$ROOT")"
      case "$FS" in ext4|xfs|btrfs|zfs) ;; *) echo "UNREVIEWED_FS=$FS"; exit 1;; esac
    fi
  done
  flock -n "$BASE/cycle.lock" nice -n 15 python3 -I -B "$BASE/inventory_cycle.py" --publish
)
```

Nonzero return means blocked/partial pilot; inspect private receipt. After verifying first actual summary, approved roots, DB role, publication readback and local cron PATH/auth, add a tagged independent daily cron line (03:30 host KST; check date +%z) using flock and a fixed absolute interpreter/path. Preserve existing cron. Never schedule a remote fetch or auto-update. This scheduling step has not been tested on Vultr. Evidence readback: list contents/inventory-evidence with ref research/inventory-evidence, use exact file SHA, confirm metadata/status. No full inventory or strategy claim from partial results. Further automated research still requires a separately authorized execution integration.

## Host preflight correction — 2026-12-17

Observed owner wrapper exited at `ROOT_MISSING=/home/kegor2/MyDream2000_US`. Missing optional roots are nonfatal: print `ROOT_UNAVAILABLE`, continue; the fixed cycle already records missing roots as unavailable. Never create empty roots to make a check pass. A mismatched/unmounted archive is a safety exception because the scanner would otherwise scan the underlying root filesystem directory. Retain owner-approved archive mount UUID check. For DB, use only the pre-existing trusted `~/mydream2000_backtest_ro.env` and map its local DB_HOST/DB_PORT/DB_NAME/DB_USER/DB_PASSWORD (or DB_PASS/PGPASSWORD) into libpq PGHOST/PGPORT/PGDATABASE/PGPASSWORD. Confirm local host, trading database, backtest_ro role; disable shell xtrace and do not print auth values. The fixed SQL independently asserts current_user and transaction_read_only. No live authentication or publication has yet been demonstrated. If DB authentication fails, do not substitute a stronger role; preserve local receipt and storage summary. The next pilot is one-shot, not cron activation.
