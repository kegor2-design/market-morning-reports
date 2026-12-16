"""Candidate fixed handler for the existing authenticated Research Bridge.

No request transport, authorization, credential storage, or publication here.
The trusted dispatcher must authorize the exact handler before invoking it.
"""
import hashlib
import os
from pathlib import Path
import subprocess
from execution_catalog_reference import validate

JOB_TYPE = 'DB_SCHEMA_AUDIT_READONLY'
SQL_BLOB = '466c7a764740f446cbc9b3275406d5b3d88a91c1'


def execute(parameters):
    """One fixed catalog recipe, not a general SQL or command executor."""
    if (not isinstance(parameters, dict) or set(parameters) != {'schemas'}
            or parameters['schemas'] != ['public', 'archive']):
        raise ValueError('only the fixed public/archive recipe is supported')
    if os.geteuid() == 0:
        raise ValueError('unprivileged execution required')
    path = Path(__file__).resolve().with_name('execution_schema_catalog_readonly.sql')
    sql = path.read_bytes()
    blob = hashlib.sha1(b'blob ' + str(len(sql)).encode() + b'\0' + sql).hexdigest()
    if blob != SQL_BLOB:
        raise ValueError('fixed SQL identity mismatch')
    # Explicit local database and role; existing local auth may supply PGPASSWORD/PGPASSFILE.
    # No production-role fallback, service profile, caller-controlled SQL or arguments.
    env = {k: os.environ[k] for k in ('PATH', 'HOME', 'LANG', 'LC_ALL', 'PGPASSWORD', 'PGPASSFILE', 'PGPORT') if k in os.environ}
    port = env.get('PGPORT', '5432')
    if not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError('invalid local PostgreSQL port')
    env['PGOPTIONS'] = '-c default_transaction_read_only=on'
    env['PGCONNECT_TIMEOUT'] = '5'
    try:
        p = subprocess.run(['psql','-X','-w','-q','-A','-t','-h','127.0.0.1','-p',port,
                            '-U','backtest_ro','-d','trading','-v','ON_ERROR_STOP=1'],
                           input=sql, capture_output=True, env=env, timeout=25, check=False)
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError('CATALOG_CONNECTION_OR_TIMEOUT') from None
    if p.returncode:
        raise RuntimeError('CATALOG_QUERY_FAILED')
    result = validate(p.stdout.decode('utf-8', errors='strict'))
    return {'status':'COMPLETED','job_type':JOB_TYPE,'result':result,
            'query_sha256':hashlib.sha256(sql).hexdigest(), 'validated_strategy_count':0}
