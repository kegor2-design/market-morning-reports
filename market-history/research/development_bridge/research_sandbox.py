"""Offline research runner candidate: exact local approval, immutable inputs, no network.
Not a Bridge dispatcher. Linux host isolation must be independently verified before use.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import stat
import subprocess
import tempfile

MAX_INPUT = 64 * 1024 * 1024
MAX_CODE = 256 * 1024
MAX_OUTPUT = 1024 * 1024
HEX = re.compile(r'[0-9a-f]{64}\Z')
JOB = re.compile(r'[a-z0-9][a-z0-9_]{0,63}\Z')
BWRAP = '/usr/bin/bwrap'
PYTHON = '/usr/bin/python3.12'


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('duplicate key')
    return result


def private_dir(path):
    path = Path(path)
    st = path.lstat()
    if (not path.is_absolute() or path != path.resolve() or not stat.S_ISDIR(st.st_mode)
            or st.st_uid != os.getuid() or st.st_mode & 0o077):
        raise ValueError('private owner directory required')
    return path


def read_fixed(directory, name, limit):
    with os.fdopen(os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as f:
        st = os.fstat(f.fileno())
        if (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid()
                or st.st_mode & 0o077 or st.st_size > limit):
            raise ValueError('invalid private file: ' + name)
        data = f.read(limit + 1)
        if len(data) > limit or os.fstat(f.fileno()).st_ctime_ns != st.st_ctime_ns:
            raise ValueError('file changed or too large')
        return data


def load_job(directory):
    directory = private_dir(directory)
    approval = json.loads(read_fixed(directory, 'approval.json', 8192), object_pairs_hook=unique)
    if not isinstance(approval, dict) or set(approval) != {'job_id','code_sha256','data_sha256','seconds','approved'}:
        raise ValueError('invalid approval fields')
    if (approval['approved'] is not True or not isinstance(approval['job_id'], str)
            or not JOB.fullmatch(approval['job_id']) or type(approval['seconds']) is not int
            or not 1 <= approval['seconds'] <= 120):
        raise ValueError('invalid approval values')
    code = read_fixed(directory, 'strategy.py', MAX_CODE)
    data = read_fixed(directory, 'data.csv', MAX_INPUT)
    for key, payload in [('code_sha256', code), ('data_sha256', data)]:
        expected = approval[key]
        if not isinstance(expected, str) or not HEX.fullmatch(expected) or hashlib.sha256(payload).hexdigest() != expected:
            raise ValueError('hash mismatch: ' + key)
    return approval, code, data


def sandbox_argv(stage):
    return [BWRAP, '--unshare-all', '--die-with-parent', '--new-session', '--clearenv',
            '--cap-drop', 'ALL', '--dir', '/usr', '--dir', '/usr/bin',
            '--ro-bind', '/usr/lib', '/usr/lib', '--symlink', 'usr/lib', '/lib',
            '--ro-bind', '/usr/lib64', '/usr/lib64', '--symlink', 'usr/lib64', '/lib64',
            '--ro-bind', PYTHON, PYTHON, '--dev', '/dev', '--tmpfs', '/tmp',
            '--dir', '/job', '--ro-bind', str(stage / 'strategy.py'), '/job/strategy.py',
            '--ro-bind', str(stage / 'data.csv'), '/job/data.csv', '--chdir', '/job',
            '--setenv', 'PATH', '/usr/bin', '--setenv', 'HOME', '/tmp',
            PYTHON, '-I', '-B', '-S', '/job/strategy.py', '/job/data.csv']


def limits(seconds):
    resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_OUTPUT, MAX_OUTPUT))
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def execute(directory, *, host_isolation_verified=False):
    approval, code, data = load_job(directory)
    if not host_isolation_verified or os.geteuid() == 0:
        raise RuntimeError('independently verified unprivileged host isolation required')
    if not all(Path(p).exists() for p in (BWRAP, PYTHON, '/usr/lib64')):
        raise RuntimeError('sandbox prerequisites missing; never run unsandboxed')
    # This API is for a trusted host dispatcher, not exposed to GitHub requests.
    with tempfile.TemporaryDirectory(prefix='md2k-sandbox-') as tmp:
        stage = Path(tmp)
        (stage / 'strategy.py').write_bytes(code)
        (stage / 'data.csv').write_bytes(data)
        with (stage / 'out').open('w+b') as out, (stage / 'err').open('w+b') as err:
            try:
                p = subprocess.run(sandbox_argv(stage), env={'PATH': '/usr/bin:/bin'},
                                   stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                   timeout=approval['seconds'] + 5, check=False,
                                   preexec_fn=lambda: limits(approval['seconds']))
                status = 'COMPLETED' if p.returncode == 0 else 'FAILED'
            except subprocess.TimeoutExpired:
                status = 'TIMEOUT'
            out.seek(0)
            result = out.read(MAX_OUTPUT)
    # Raw stdout stays local; a trusted schema-specific publisher is required.
    return {'job_id': approval['job_id'], 'status': status, 'output_sha256': hashlib.sha256(result).hexdigest(),
            'output': result, 'code_sha256': approval['code_sha256'], 'data_sha256': approval['data_sha256']}
