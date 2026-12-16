"""Bounded metadata-only storage inventory; stdout JSON, no DB or network access."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat
import subprocess
import time

FORMATS = {'.csv', '.json', '.jsonl', '.parquet', '.sqlite', '.sqlite3', '.db',
           '.gz', '.zip', '.tar', '.zst', '.bak', '.dump', '.sql', '.pkl', '.npy', '.npz'}
SKIP = {'credentials', 'secrets', 'keys', 'private', 'venv', 'stock_env',
        'node_modules', '__pycache__', 'pgdata', 'pg_wal', 'base'}


def now():
    return datetime.now(timezone.utc).isoformat()


def command(argv):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=10, check=True)
        return {'status': 'OK', 'data': json.loads(p.stdout)}
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return {'status': 'UNAVAILABLE', 'error_type': type(e).__name__}


def excluded(name):
    return name.startswith('.') or name.lower() in SKIP


def scan(root, max_entries, max_seconds):
    root = Path(root)
    if not root.is_absolute() or root == Path('/') or root != root.resolve():
        raise ValueError('Use an explicit absolute non-symlink research data root')
    if any(excluded(p) for p in root.parts[1:]):
        raise ValueError('Excluded root')
    device = root.stat().st_dev
    end = time.monotonic() + max_seconds
    counts = Counter()
    logical = Counter()
    allocated = Counter()
    omitted = Counter()
    visited = 0
    pending = [root]
    oldest = newest = None
    limited = False
    while pending and not limited:
        if time.monotonic() >= end or visited >= max_entries:
            limited = True
            break
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    if time.monotonic() >= end or visited >= max_entries:
                        limited = True
                        break
                    visited += 1
                    if excluded(entry.name):
                        omitted['excluded_name'] += 1
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if stat.S_ISLNK(info.st_mode):
                            omitted['symlink'] += 1
                        elif info.st_dev != device or os.path.ismount(entry.path):
                            omitted['other_mount'] += 1
                        elif stat.S_ISDIR(info.st_mode):
                            pending.append(Path(entry.path))
                        elif stat.S_ISREG(info.st_mode):
                            suffix = Path(entry.name).suffix.lower()
                            if suffix not in FORMATS:
                                omitted['other_format'] += 1
                                continue
                            counts[suffix] += 1
                            logical[suffix] += info.st_size
                            allocated[suffix] += getattr(info, 'st_blocks', 0) * 512
                            oldest = info.st_mtime if oldest is None else min(oldest, info.st_mtime)
                            newest = info.st_mtime if newest is None else max(newest, info.st_mtime)
                        else:
                            omitted['nonregular'] += 1
                    except OSError:
                        omitted['metadata_error'] += 1
        except OSError:
            omitted['directory_error'] += 1
    fmt = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat() if t is not None else None
    return {'root': str(root), 'status': 'PARTIAL' if limited or omitted['metadata_error'] or omitted['directory_error'] else 'BOUNDED_SCAN_DONE',
            'entries_seen': visited, 'file_count_by_format': dict(counts),
            'logical_bytes_by_format': dict(logical), 'allocated_bytes_by_format': dict(allocated),
            'oldest_file_mtime': fmt(oldest), 'newest_file_mtime': fmt(newest),
            'omissions': dict(omitted), 'budget_exhausted': limited,
            'event_date_coverage': 'UNVERIFIED', 'pit_status': 'UNVERIFIED'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', action='append', default=[])
    p.add_argument('--max-entries', type=int, default=20000)
    p.add_argument('--max-seconds', type=int, default=15)
    args = p.parse_args()
    if os.geteuid() == 0:
        p.error('Run as an unprivileged research user')
    if not (1 <= args.max_entries <= 100000 and 1 <= args.max_seconds <= 60 and len(args.root) <= 12):
        p.error('Inventory bounds exceeded')
    roots = []
    for root in args.root:
        try:
            roots.append(scan(root, args.max_entries, args.max_seconds))
        except (OSError, ValueError) as e:
            roots.append({'root': root, 'status': 'UNAVAILABLE', 'error_type': type(e).__name__})
    print(json.dumps({'schema': 1, 'collected_at': now(), 'scope': 'METADATA_ONLY',
                      'devices': command(['lsblk', '--json', '--bytes', '-o', 'NAME,TYPE,SIZE,FSTYPE,MOUNTPOINTS,ROTA,MODEL']),
                      'mounts': command(['findmnt', '--json', '-o', 'SOURCE,TARGET,FSTYPE,SIZE,USED,AVAIL']),
                      'roots': roots, 'database_catalog': 'NOT_SCANNED',
                      'physical_disk_type': 'NOT_CERTIFIED', 'full_server_inventory': 'NOT_CERTIFIED'}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
