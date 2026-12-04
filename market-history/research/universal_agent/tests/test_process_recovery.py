"""Real OS process interruption of the research-only Supervisor and Worker."""
import json
import multiprocessing
from datetime import datetime, timedelta, timezone
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from universal_agent.tests import time_audit
from universal_agent.research_job import PRIVATE_ROOT, _worker_identity, supervise


def _run_with_outer_deadline(manifest, job, deadline):
    supervise(manifest, job, outer_deadline_utc=deadline)


class ProcessRecoveryTests(unittest.TestCase):
    def setUp(self):
        PRIVATE_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=PRIVATE_ROOT)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.manifest = self.root / 'manifest.json'
        self.job = self.root / 'job'
        self.manifest.write_text(json.dumps({
            'schema_version': 1, 'job_id': 'kill_recovery_test',
            'goal': 'Verify research process interruption and safe resume',
            'mode': 'synthetic_research',
            'hypothesis': {'direction': 'mean_above', 'threshold': 0},
            'synthetic_values': [-1, 2, 4], 'max_seconds': 20,
            'max_restarts': 1, 'max_model_calls': 0}))

    def gate(self, phase):
        data = json.loads(self.manifest.read_text())
        data[f'fixture_wait_{phase}_output'] = True
        self.manifest.write_text(json.dumps(data))

    def release(self, phase):
        (self.job / f'fixture_{phase}_output.release').touch()

    def start(self):
        return subprocess.Popen([sys.executable, '-m', 'universal_agent.research_job',
            'supervise', '--manifest', str(self.manifest), '--state-dir', str(self.job)],
            cwd=Path(__file__).resolve().parents[2],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=True)

    def active(self, supervisor=None, phase='before'):
        end = time.monotonic() + 19
        while time.monotonic() < end:
            path = self.job / 'job.json'
            ready = self.job / f'fixture_{phase}_output.ready'
            if path.exists() and ready.is_file():
                try:
                    state = json.loads(path.read_text())
                    pid = state.get('worker_pid')
                    if state.get('task_status') == 'RUNNING' and \
                            _worker_identity(pid, self.job.resolve()) is not None:
                        return state
                except (ValueError, OSError):
                    pass
            if supervisor is not None and supervisor.poll() is not None:
                self.fail(f'Research supervisor exited before {phase} readiness: '
                          f'{supervisor.returncode}')
            time.sleep(.01)
        self.fail(f'Research-only worker did not reach {phase} readiness')

    def test_worker_sigkill_recovers_without_duplicate_completion(self):
        self.gate('before')
        supervisor = self.start()
        try:
            state = self.active(supervisor)
            os.kill(state['worker_pid'], signal.SIGKILL)
            self.release('before')
            supervisor.communicate(timeout=15)
            final = json.loads((self.job / 'job.json').read_text())
            self.assertEqual(final['status'], 'VERIFIED_RESEARCH_CONCLUSION')
            self.assertEqual(final['attempts'], 2)
            self.assertGreaterEqual(final['worker_crashes'], 1)
            self.assertEqual(final['duplicate_completion_count'], 0)
        finally:
            if supervisor.poll() is None:
                supervisor.kill()
                supervisor.wait()
            supervisor.communicate()

    def test_normal_completion_time_audit(self):
        start = time_audit.clock()
        deadline = start[0] + timedelta(seconds=10)
        result = supervise(self.manifest, self.job, outer_deadline_utc=deadline)
        self.assertEqual(result['status'], 'VERIFIED_RESEARCH_CONCLUSION')
        time_audit.job('T1', start, deadline, result, 0)

    def test_outer_goal_deadline_stops_owned_child_and_persists_failure(self):
        self.gate('before')
        audit_start = time_audit.clock()
        deadline = audit_start[0] + timedelta(seconds=1)
        result = supervise(self.manifest, self.job, outer_deadline_utc=deadline)
        self.assertEqual(result['status'], 'FAILED_TERMINAL')
        self.assertEqual(result['reason'], 'Wall-time budget exhausted')
        self.assertEqual(result['duplicate_completion_count'], 0)
        self.assertEqual(json.loads((self.job / 'job.json').read_text())['status'],
                         'FAILED_TERMINAL')
        self.assertIsNone(_worker_identity(result['worker_pid'], self.job.resolve()))

        time_audit.job('T2', audit_start, deadline, result, 0)

    def test_stopped_owned_worker_is_killed_after_shutdown_grace(self):
        self.gate('before')
        audit_start = time_audit.clock()
        deadline = audit_start[0] + timedelta(seconds=1)
        supervisor = multiprocessing.get_context('fork').Process(
            target=_run_with_outer_deadline,
            args=(self.manifest, self.job, deadline))
        started = time.monotonic()
        supervisor.start()
        worker_pid = None
        try:
            state = self.active(phase='before')
            worker_pid = state['worker_pid']
            os.kill(worker_pid, signal.SIGSTOP)
            supervisor.join(timeout=7)
            self.assertFalse(supervisor.is_alive())
            final = json.loads((self.job / 'job.json').read_text())
            self.assertEqual(final['status'], 'FAILED_TERMINAL')
            self.assertEqual(final['reason'], 'Wall-time budget exhausted')
            self.assertIsNone(_worker_identity(worker_pid, self.job.resolve()))
            time_audit.job('T6', audit_start, deadline, final, 0)
            self.assertLess(time.monotonic() - started, 6)
            self.assertTrue(any(event.get('event') == 'WORKER_EXITED' and
                event.get('exit_code') == -signal.SIGKILL for event in final['events']))
        finally:
            if supervisor.is_alive():
                supervisor.kill()
                supervisor.join()
            if worker_pid and _worker_identity(worker_pid, self.job.resolve()) is not None:
                os.kill(worker_pid, signal.SIGKILL)

    def test_supervisor_sigkill_restart_preserves_outer_deadline(self):
        self.gate('before')
        audit_start = time_audit.clock()
        deadline = audit_start[0] + timedelta(seconds=2)
        context = multiprocessing.get_context('fork')
        first = context.Process(target=_run_with_outer_deadline,
                                args=(self.manifest, self.job, deadline))
        started = time.monotonic()
        first.start()
        worker_pid = None
        resumed = None
        try:
            worker_pid = self.active(phase='before')['worker_pid']
            os.kill(first.pid, signal.SIGKILL)
            first.join(timeout=3)
            self.assertEqual(first.exitcode, -signal.SIGKILL)
            resumed = context.Process(target=_run_with_outer_deadline,
                                      args=(self.manifest, self.job, deadline))
            resumed.start()
            resumed.join(timeout=6)
            self.assertFalse(resumed.is_alive())
            final = json.loads((self.job / 'job.json').read_text())
            self.assertEqual(final['status'], 'FAILED_TERMINAL')
            self.assertEqual(final['reason'], 'Wall-time budget exhausted')
            self.assertEqual(final['attempts'], 1)
            self.assertEqual(final['duplicate_completion_count'], 0)
            self.assertIsNone(_worker_identity(worker_pid, self.job.resolve()))
            time_audit.job('T5', audit_start, deadline, final, 1)
            self.assertLess(time.monotonic() - started, 6)
        finally:
            if first.is_alive():
                first.kill()
                first.join()
            if resumed is not None and resumed.is_alive():
                resumed.kill()
                resumed.join()
            if worker_pid and _worker_identity(worker_pid, self.job.resolve()) is not None:
                os.kill(worker_pid, signal.SIGKILL)

    def test_worker_killed_after_result_before_final_state(self):
        data = json.loads(self.manifest.read_text())
        data['fixture_wait_after_output'] = True
        self.manifest.write_text(json.dumps(data))
        supervisor = self.start()
        try:
            state = self.active(supervisor, phase='after')
            self.assertTrue((self.job / 'action_result.json').exists())
            self.assertIsNotNone(_worker_identity(state['worker_pid'], self.job.resolve()))
            os.kill(state['worker_pid'], signal.SIGKILL)
            supervisor.communicate(timeout=10)
            final = json.loads((self.job / 'job.json').read_text())
            self.assertEqual(final['status'], 'VERIFIED_RESEARCH_CONCLUSION')
            self.assertEqual(final['attempts'], 1)
            self.assertEqual(final['duplicate_completion_count'], 0)
            self.assertGreaterEqual(final['worker_crashes'], 1)
        finally:
            if supervisor.poll() is None:
                supervisor.kill()
                supervisor.wait()
            supervisor.communicate()

    def test_supervisor_sigkill_attaches_surviving_worker(self):
        self.gate('before')
        supervisor = self.start()
        try:
            state = self.active(supervisor)
            cmd = (Path('/proc') / str(supervisor.pid) / 'cmdline').read_bytes()
            self.assertIn(b'universal_agent.research_job', cmd)
            self.assertIn(os.fsencode(str(self.manifest)), cmd)
            os.kill(supervisor.pid, signal.SIGKILL)
            supervisor.wait(timeout=5)
            resumed = self.start()
            try:
                end = time.monotonic() + 19
                while time.monotonic() < end:
                    checkpoint = json.loads((self.job / 'job.json').read_text())
                    if any(event['event'] == 'SURVIVING_WORKER_ATTACHED'
                           for event in checkpoint['events']):
                        break
                    if resumed.poll() is not None:
                        self.fail('Resumed supervisor exited before worker attachment')
                    time.sleep(.01)
                else:
                    self.fail('Resumed supervisor did not attach surviving worker')
                self.release('before')
                resumed.communicate(timeout=15)
            finally:
                if resumed.poll() is None:
                    resumed.kill()
                    resumed.wait()
                resumed.communicate()
            final = json.loads((self.job / 'job.json').read_text())
            self.assertEqual(final['status'], 'VERIFIED_RESEARCH_CONCLUSION')
            self.assertEqual(final['attempts'], 1)
            self.assertEqual(final['duplicate_completion_count'], 0)
            self.assertTrue(any(event['event'] == 'SURVIVING_WORKER_ATTACHED'
                                for event in final['events']))
            self.assertEqual(final['worker_pid'], state['worker_pid'])
        finally:
            if supervisor.poll() is None:
                supervisor.kill()
                supervisor.wait()
            supervisor.communicate()


if __name__ == '__main__':
    unittest.main()
