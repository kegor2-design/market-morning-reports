import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from research_sandbox import execute, load_job, sandbox_argv


class SandboxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.put('strategy.py', b'print(42)')
        self.put('data.csv', b'x\n1\n')
        self.approval = {'job_id': 'fixture', 'approved': True, 'seconds': 5,
                         'code_sha256': hashlib.sha256(b'print(42)').hexdigest(),
                         'data_sha256': hashlib.sha256(b'x\n1\n').hexdigest()}
        self.save()

    def put(self, name, data):
        p = self.root / name
        p.write_bytes(data)
        p.chmod(0o600)

    def save(self):
        self.put('approval.json', json.dumps(self.approval).encode())

    def test_pinned(self):
        self.assertEqual(load_job(self.root)[0], self.approval)

    def test_changed_code(self):
        self.put('strategy.py', b'print(43)')
        with self.assertRaises(ValueError): load_job(self.root)

    def test_changed_data(self):
        self.put('data.csv', b'x\n2\n')
        with self.assertRaises(ValueError): load_job(self.root)

    def test_approval_required(self):
        self.approval['approved'] = False
        self.save()
        with self.assertRaises(ValueError): load_job(self.root)

    def test_extra_field(self):
        self.approval['command'] = 'anything'
        self.save()
        with self.assertRaises(ValueError): load_job(self.root)

    def test_symlink(self):
        (self.root / 'data.csv').unlink()
        (self.root / 'data.csv').symlink_to('/etc/passwd')
        with self.assertRaises(OSError): load_job(self.root)

    def test_unverified_host(self):
        with self.assertRaises(RuntimeError): execute(self.root)

    def test_sandbox_arguments(self):
        a = sandbox_argv(self.root)
        self.assertIn('--unshare-all', a)
        self.assertIn('--clearenv', a)
        self.assertNotIn('--share-net', a)
        self.assertNotIn('/home', a)
        self.assertNotIn('/etc', a)
        self.assertEqual(a[-2:], ['/job/strategy.py', '/job/data.csv'])

    def test_duplicate_json(self):
        self.put('approval.json', b'{"job_id":"a","job_id":"b"}')
        with self.assertRaises(ValueError): load_job(self.root)


if __name__ == '__main__': unittest.main()
