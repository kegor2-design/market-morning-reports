"""One-shot, owner-installed fixed catalog audit; no request polling or remote code.
Publishes metadata only to the existing private evidence branch. Not a Bridge
handler, signed receipt, or recurring schedule. Keep all inputs local and pinned.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from datetime import datetime, timezone
import uuid

REPO = 'kegor2-design/mydream2000-research-bridge'
REPO_ID = 1494708193
OWNER_ID = 260202940
BRANCH = 'research/inventory-evidence'
PINS = {'catalog_recipe.py': '30ecda96940dfe06b0ea9ac6d0f72e60a33dc7f0',
        'execution_catalog_reference.py': '0615b6e5db2c09215f83c00591b2f4e5b6f5b3e5',
        'execution_schema_catalog_readonly.sql': '466c7a764740f446cbc9b3275406d5b3d88a91c1'}
MAX_BYTES = 262144


def blob(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()


def verify_local(base):
    meta = base.lstat()
    if not stat.S_ISDIR(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_mode & 0o077:
        raise ValueError('private owner directory required')
    for name, expected in PINS.items():
        p = base / name
        m = p.lstat()
        if (not stat.S_ISREG(m.st_mode) or m.st_uid != os.getuid() or m.st_nlink != 1
                or m.st_mode & 0o077 or blob(p.read_bytes()) != expected):
            raise ValueError('local pin or file permission mismatch')


def encode(result, job):
    # Only the fixed validated catalog is accepted; never send stderr or environment.
    if (result.get('status') != 'COMPLETED' or result.get('job_type') != 'DB_SCHEMA_AUDIT_READONLY'
            or result.get('validated_strategy_count') != 0
            or result.get('result', {}).get('classification') != 'METADATA_ONLY_NOT_EXECUTION_PROOF'):
        raise ValueError('invalid fixed catalog result')
    envelope = {'schema': 1, 'kind': 'NON_EXECUTABLE_CATALOG_EVIDENCE', 'job_id': job,
                'collected_at': datetime.now(timezone.utc).isoformat(), 'source_blobs': PINS,
                'result': result, 'pit_status': 'UNVERIFIED', 'signature_status': 'NOT_SIGNED'}
    data = json.dumps(envelope, sort_keys=True, separators=(',', ':')).encode()
    if len(data) > MAX_BYTES:
        raise ValueError('catalog exceeds publication budget')
    return data


def gh(args, *, payload=None):
    # Child gh requires its existing auth configuration, not database credentials.
    env = {k: v for k, v in os.environ.items() if k in ('PATH','HOME','LANG','LC_ALL','GH_CONFIG_DIR','GH_TOKEN','GITHUB_TOKEN')}
    try:
        p = subprocess.run(['gh','api',*args], input=payload, capture_output=True,
                           timeout=25, check=False, env=env)
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError('GITHUB_CONNECTION_OR_TIMEOUT') from None
    if p.returncode:
        raise RuntimeError('GITHUB_FAILED_OR_OUTCOME_UNKNOWN')
    return p.stdout


def publish(data, job):
    meta = json.loads(gh(['repos/' + REPO]))
    if meta.get('id') != REPO_ID or meta.get('private') is not True:
        raise ValueError('private repository identity mismatch')
    if gh(['user','--jq','.id']).strip() != str(OWNER_ID).encode():
        raise ValueError('owner identity mismatch')
    payload = json.dumps({'message':'Record fixed execution catalog ' + job, 'branch': BRANCH,
                          'content':base64.b64encode(data).decode()}).encode()
    gh(['--method','PUT','repos/' + REPO + '/contents/execution-catalog-evidence/' + job + '.json',
        '--input','-'], payload=payload)


def main():
    if os.geteuid() == 0:
        raise ValueError('unprivileged user required')
    os.umask(0o077)
    base = Path(__file__).absolute().parent
    verify_local(base)
    sys.path.insert(0, str(base))
    from catalog_recipe import execute
    job = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '_' + uuid.uuid4().hex[:8]
    receipt = base / 'receipts' / job
    receipt.mkdir(mode=0o700, parents=True, exist_ok=False)
    print('PRIVATE_RECEIPT=' + str(receipt), flush=True)
    data = encode(execute({'schemas':['public','archive']}), job)
    (receipt / 'summary.json').write_bytes(data)
    publish(data, job)
    print('CATALOG_PUBLISHED=' + job, flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Do not print database errors, credentials or raw catalog on failure.
        print('CATALOG_BLOCKED=' + type(exc).__name__, file=sys.stderr)
        sys.exit(1)
