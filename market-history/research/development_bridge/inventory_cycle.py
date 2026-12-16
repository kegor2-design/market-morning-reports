"""Fixed local inventory cycle; no remote code or request dispatch."""
import argparse
import base64
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone
import uuid

REPO = 'kegor2-design/mydream2000-research-bridge'
REPO_ID = 1494708193
OWNER_ID = 260202940
BRANCH = 'research/inventory-evidence'
ROOTS = {'domestic': '/home/kegor2/MyDream2000',
         'mmp': '/home/kegor2/MarketMorningPublisher',
         'us': '/home/kegor2/MyDream2000_US', 'archive': '/mnt/mydream_archive'}
PINS = {'storage_inventory.py': '453ae0ecfcadf9ca9c44dabdf54579372fc0df6c',
        'database_catalog_readonly.sql': 'c0efc0bb82a4e021ad525da886a13da6e5cf9744'}


def blob_hash(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


def run(argv, timeout, *, stdin=None):
    try:
        p = subprocess.run(argv, input=stdin, text=True, capture_output=True,
                           timeout=timeout, check=False)
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return 255, '', type(e).__name__


def catalog_summary(output):
    lines = [line.split('\t') for line in output.splitlines() if line.strip()]
    if len(lines) < 3 or lines[0] != ['1'] or lines[1][:2] != ['backtest_ro', 'on']:
        raise ValueError('catalog guard output missing')
    if len(lines[-1]) != 2 or not all(x.isdecimal() for x in lines[-1]):
        raise ValueError('catalog scope count missing')
    total, cap = map(int, lines[-1])
    if cap != 5000: raise ValueError('catalog cap mismatch')
    ident = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,62}\Z')
    relations, omitted, observed = [], 0, 0
    for row in lines[2:-1]:
        if len(row) == 2 and row[1].isdecimal(): continue
        if len(row) != 8: raise ValueError('unexpected catalog record')
        observed += 1
        schema, name, kind, partition, est_rows, est_bytes, space, granted = row
        if (schema not in ('public', 'archive', 'eie') or not ident.fullmatch(name)
                or not ident.fullmatch(space) or kind not in ('r','p','m','f','v')
                or partition not in ('t','f') or granted not in ('t','f')):
            omitted += 1
            continue
        relations.append({'schema': schema, 'relation': name, 'kind': kind,
                          'partition': partition == 't', 'estimated_rows': int(est_rows),
                          'estimated_heap_bytes': int(est_bytes), 'tablespace': space,
                          'select_granted': granted == 't'})
    if observed != min(total, cap): raise ValueError('catalog count mismatch')
    return {'scope_relation_count': total, 'returned_relations': relations,
            'omitted_identifiers': omitted, 'truncated': total > cap,
            'metadata_only': True}


def device_summary(storage):
    devices = []
    def walk(nodes):
        for node in nodes:
            name = node.get('name', '')
            if isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9_.!+-]{1,64}', name):
                devices.append({k: node[k] for k in ('name','type','size','rota') if k in node})
            walk(node.get('children') or [])
    raw = storage.get('devices', {}).get('data', {})
    walk(raw.get('blockdevices', []))
    return devices


def sanitized(storage, db_ok, db_output):
    allowed = ('status', 'entries_seen', 'file_count_by_format', 'logical_bytes_by_format',
               'allocated_bytes_by_format', 'oldest_file_mtime', 'newest_file_mtime',
               'omissions', 'budget_exhausted', 'event_date_coverage', 'pit_status')
    roots = {name: {'status': 'UNAVAILABLE'} for name in ROOTS}
    for row in storage.get('roots', []):
        for name, path in ROOTS.items():
            if row.get('root') == path:
                roots[name] = {k: row[k] for k in allowed if k in row}
    catalog = None
    if db_ok:
        try: catalog = catalog_summary(db_output)
        except (ValueError, TypeError): db_ok = False
    return {'schema': 1, 'kind': 'NON_EXECUTABLE_INVENTORY_SUMMARY',
            'collected_at': datetime.now(timezone.utc).isoformat(),
            'roots': roots, 'guest_block_devices': device_summary(storage), 'storage_status': storage.get('status', 'UNKNOWN'),
            'db_catalog_status': 'QUERY_COMPLETED' if db_ok else 'BLOCKED',
            'db_catalog': catalog, 'db_catalog_sha256': hashlib.sha256(db_output.encode()).hexdigest() if db_ok else None,
            'full_inventory': 'NOT_CERTIFIED', 'pit_status': 'UNVERIFIED'}


def publish(summary, job_id):
    rc, out, _ = run(['gh', 'api', 'repos/' + REPO], 15)
    if rc: raise RuntimeError('repository lookup failed')
    meta = json.loads(out)
    if meta.get('id') != REPO_ID or meta.get('private') is not True:
        raise RuntimeError('repository identity/visibility mismatch')
    rc, out, _ = run(['gh', 'api', 'user', '--jq', '.id'], 15)
    if rc or out.strip() != str(OWNER_ID): raise RuntimeError('owner identity mismatch')
    payload = json.dumps({'message': 'Record fixed inventory summary ' + job_id,
                          'branch': BRANCH, 'content': base64.b64encode(json.dumps(summary, sort_keys=True).encode()).decode()})
    rc, _, _ = run(['gh', 'api', '--method', 'PUT', 'repos/' + REPO + '/contents/inventory-evidence/' + job_id + '.json', '--input', '-'], 30, stdin=payload)
    if rc: raise RuntimeError('publication failed or outcome unknown; check same job ID')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--publish', action='store_true', help='publish only sanitized summary to private evidence branch')
    args = p.parse_args()
    if os.geteuid() == 0: p.error('unprivileged user required')
    os.umask(0o077)
    base = Path(__file__).resolve().parent
    for name, expected in PINS.items():
        if blob_hash((base / name).read_bytes()) != expected: p.error('pinned source mismatch: ' + name)
    job = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '_' + uuid.uuid4().hex[:8]
    outdir = base / 'receipts' / job
    outdir.mkdir(mode=0o700, parents=True, exist_ok=False)
    rc, raw, err = run([sys.executable, '-I', '-B', str(base / 'storage_inventory.py'),
                        '--max-entries', '20000', '--max-seconds', '15'] +
                       [x for root in ROOTS.values() for x in ('--root', root)], 180)
    (outdir / 'storage.json').write_text(raw)
    (outdir / 'storage.error').write_text(err)
    try:
        storage = json.loads(raw) if rc == 0 else {}
        if not isinstance(storage, dict): storage = {}
    except ValueError: storage = {}
    storage['status'] = 'METADATA_COLLECTED' if storage.get('scope') == 'METADATA_ONLY' else 'BLOCKED'
    rc, db, err = run(['psql', '-X', '-w', '-q', '-A', '-t', '-F', '\t', '-U', 'backtest_ro', '-v', 'ON_ERROR_STOP=1',
                       '-f', str(base / 'database_catalog_readonly.sql')], 90)
    (outdir / 'db_catalog.txt').write_text(db)
    (outdir / 'db.error').write_text(err)
    summary = sanitized(storage, rc == 0, db)
    (outdir / 'summary.json').write_text(json.dumps(summary, indent=2, sort_keys=True))
    print('PRIVATE_RECEIPT=' + str(outdir))
    if args.publish:
        try: publish(summary, job)
        except (RuntimeError, ValueError) as e:
            print('PUBLISH_BLOCKED: ' + str(e), file=sys.stderr)
            return 2
        print('PUBLISHED_JOB=' + job)
    print('STORAGE=' + summary['storage_status'] + ' DB=' + summary['db_catalog_status'])
    return 0 if summary['storage_status'] == 'METADATA_COLLECTED' and summary['db_catalog_status'] == 'QUERY_COMPLETED' else 1


if __name__ == '__main__':
    sys.exit(main())
