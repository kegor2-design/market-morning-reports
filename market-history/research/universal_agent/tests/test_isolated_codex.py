import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from universal_agent import isolated_codex


class IsolatedCodexTests(unittest.TestCase):
    def test_call_reservation_is_exclusive_and_private(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'ai_request.json'
            isolated_codex._reserve_request(path, {'status': 'RUNNING'})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                isolated_codex._reserve_request(path, {'status': 'RUNNING'})

    def test_model_decision_cannot_override_data_or_research_policy(self):
        decision = {'action': 'RESEARCH_COMPLETED', 'automatic': False}
        with self.assertRaisesRegex(ValueError, 'rejects completion'):
            isolated_codex.validate_decision_policy(decision, {})
        decision = {'action': 'PIT_VALIDATION_REQUIRED', 'automatic': True}
        with self.assertRaisesRegex(ValueError, 'cannot be authorized'):
            isolated_codex.validate_decision_policy(decision, {})
        decision = {'action': 'CODE_REPAIR_REQUIRED', 'automatic': False}
        with self.assertRaisesRegex(ValueError, 'not a code fault'):
            isolated_codex.validate_decision_policy(
                decision, {'hypothesis_assessment': {'status': 'REJECTED_EXPLORATORY'}})

    def test_global_model_budget_is_bounded_across_stages(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp)
            for name in ('ai_request.json', 'plan_request.json', 'plan_repair_request.json',
                         'code_initial_request.json', 'code_repair_request.json'):
                (state / name).write_text('{}')
            isolated_codex._check_total_call_budget(state)
            (state / 'decision_request.json').write_text('{}')
            with self.assertRaisesRegex(ValueError, 'budget exhausted'):
                isolated_codex._check_total_call_budget(state)

    def test_model_error_categories(self):
        cases = [('HTTP 403 forbidden', 'AUTH_ERROR'),
                 ('HTTP 429 rate limit', 'API_RATE_LIMIT'),
                 ('could not resolve host', 'DNS_ERROR'),
                 ('connection refused', 'NETWORK_ERROR')]
        for message, expected in cases:
            with self.subTest(message=message):
                self.assertEqual(isolated_codex.classify_model_failure(message), expected)
        self.assertEqual(isolated_codex.classify_model_failure('deadline', timed_out=True), 'TIMEOUT')
        self.assertEqual(isolated_codex.classify_model_failure('bad JSON', invalid_response=True),
                         'MODEL_OUTPUT_VALIDATION_FAILED')

    def test_agent43_code_call_reuses_verified_artifact(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / 'private/run'
            state.mkdir(parents=True)
            fake = Path(temp) / 'codex'
            brief = {'task_id': 'FORECAST-CRASH20',
                     'staged': {'target': 'crash', 'horizon': 20},
                     'input_hypothesis': {'hypothesis': 'Lagged risk factors predict crash'}}
            code = ('import csv\n'
                    'with open("data.csv", newline="") as stream:\n'
                    '    rows = list(csv.DictReader(stream))\n'
                    'with open("predictions.csv", "w") as stream:\n'
                    '    stream.write("date,probability\\n")\n')
            artifact = {'hypothesis_id': 'H-TEST',
                        'hypothesis': 'Lagged risk factors predict a 20-session market crash',
                        'supporting_evidence': ['historical snapshots'],
                        'expected_effect': 'lower Brier score',
                        'required_data': ['data.csv'],
                        'experiment_design': 'Two chronological validation folds',
                        'validation_method': 'Compare sealed labels',
                        'failure_criteria': 'No improvement over baseline',
                        'estimated_cost': 'one bounded experiment', 'code': code}
            calls = []
            def invoke(prompt, schema, output_name, work_dir, **_):
                calls.append(prompt)
                (state / output_name).write_text(json.dumps(artifact))
                return SimpleNamespace(returncode=0, stderr='model: fixture-model\n', stdout='')
            with (patch.object(isolated_codex, '_inputs', return_value=(state, fake, fake, fake, fake)),
                  patch.object(isolated_codex, 'probe_secure_runner',
                               return_value={'status': 'SECURE_RUNNER_VERIFIED'}),
                  patch.object(isolated_codex, 'call_structured', side_effect=invoke)):
                first = isolated_codex.generate_agent43_code(brief, state)
                second = isolated_codex.generate_agent43_code(brief, state)
            self.assertEqual(first['status'], 'REAL_CODE_GENERATION_VERIFIED')
            self.assertEqual(second['response_sha256'], first['response_sha256'])
            self.assertEqual(len(calls), 1)
            self.assertIn('Implement the supplied AI hypothesis', calls[0])

    def test_one_call_is_recovered_without_duplicate(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / 'private/run'
            state.mkdir(parents=True)
            value = {'hypothesis': 'KOSDAQ weakness precedes broad market crashes',
                     'economic_reason': 'Risk appetite weakens first in smaller shares',
                     'required_data': ['KOSPI closes', 'KOSDAQ closes'],
                     'target': '20-session crash', 'horizon_sessions': 20,
                     'validation_method': 'Chronological folds with point-in-time checks',
                     'rejection_condition': 'No lift over unconditional rate',
                     'metrics': ['Precision', 'Recall']}
            calls = []
            def invoke(command, **_):
                calls.append(command)
                (state / 'ai_response.json').write_text(json.dumps(value))
                return SimpleNamespace(returncode=0, stderr='model: fixture-model\n', stdout='')
            fake = Path(temp) / 'codex'
            fake.write_bytes(b'fixed codex executable fixture')
            with (patch.object(isolated_codex, '_inputs', return_value=(state, fake, fake, fake, fake)),
                  patch.object(isolated_codex, 'probe_secure_runner',
                               return_value={'status': 'SECURE_RUNNER_VERIFIED'}),
                  patch.object(isolated_codex.shutil, 'which', return_value='/usr/bin/bwrap'),
                  patch.object(isolated_codex.subprocess, 'run', side_effect=invoke)):
                first = isolated_codex.generate('Study crash risk', state)
                second = isolated_codex.generate('Study crash risk', state)
            self.assertEqual(first['status'], 'REAL_AI_VERIFIED')
            self.assertEqual(first['model'], 'fixture-model')
            self.assertTrue(second['recovered_existing_output'])
            self.assertEqual(len(calls), 1)
            self.assertIn('--sandbox', calls[0])
            self.assertIn('read-only', calls[0])
            self.assertIn('--ro-bind', calls[0])
            manifest_path = state / 'execution_manifest.json'
            manifest = json.loads(manifest_path.read_text())
            self.assertEqual(manifest['executed_schema_sha256'], hashlib.sha256(
                isolated_codex.SCHEMA.read_bytes()).hexdigest())
            self.assertEqual(manifest['input_sha256'], hashlib.sha256(
                isolated_codex.prompt_for('Study crash risk').encode()).hexdigest())
            self.assertEqual(manifest['codex_binary_sha256'], hashlib.sha256(
                fake.read_bytes()).hexdigest())
            self.assertEqual(manifest['stdin_mode'], 'EMPTY')

    def test_uncertain_prior_call_is_not_repeated(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / 'private/run'
            state.mkdir(parents=True)
            goal = 'Study crash risk'
            prompt = isolated_codex.prompt_for(goal)
            request = {'prompt_sha256': isolated_codex.hashlib.sha256(prompt.encode()).hexdigest(),
                       'schema_sha256': isolated_codex.hashlib.sha256(
                           isolated_codex.SCHEMA.read_bytes()).hexdigest(),
                       'called_at_utc': '2026-11-07T00:00:00+00:00'}
            (state / 'ai_request.json').write_text(json.dumps(request))
            fake = Path(temp) / 'codex'
            with patch.object(isolated_codex, '_inputs', return_value=(state, fake, fake, fake, fake)):
                result = isolated_codex.generate(goal, state)
            self.assertEqual(result['status'], 'ENVIRONMENT_BLOCKED')
            self.assertEqual(result['codex_calls'], 1)

    def test_invalid_saved_ai_response_fails_closed_without_new_call(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / 'private/run'
            state.mkdir(parents=True)
            goal = 'Study crash risk'
            (state / 'ai_request.json').write_text(json.dumps({
                'prompt_sha256': isolated_codex.hashlib.sha256(
                    isolated_codex.prompt_for(goal).encode()).hexdigest(),
                'schema_sha256': isolated_codex.hashlib.sha256(
                    isolated_codex.SCHEMA.read_bytes()).hexdigest(),
                'status': 'VERIFIED', 'called_at_utc': '2026-11-08T00:00:00+00:00'}))
            (state / 'ai_response.json').write_text('{broken json')
            fake = Path(temp) / 'codex'
            with patch.object(isolated_codex, '_inputs', return_value=(state, fake, fake, fake, fake)):
                result = isolated_codex.generate(goal, state)
            self.assertEqual(result['error_type'], 'MODEL_OUTPUT_VALIDATION_FAILED')
            self.assertEqual(result['codex_calls'], 1)

    def test_failed_isolation_does_not_consume_ai_call(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / 'private/run'
            state.mkdir(parents=True)
            fake = Path(temp) / 'codex'
            with (patch.object(isolated_codex, '_inputs', return_value=(state, fake, fake, fake, fake)),
                  patch.object(isolated_codex, 'probe_secure_runner',
                               return_value={'status': 'SECURE_RUNNER_UNAVAILABLE',
                                             'reason': 'namespace denied'}),
                  patch.object(isolated_codex.subprocess, 'run') as invoke):
                result = isolated_codex.generate('Study crash risk', state)
            self.assertEqual(result['status'], 'SECURE_RUNNER_UNAVAILABLE')
            self.assertEqual(result['codex_calls'], 0)
            self.assertFalse((state / 'ai_request.json').exists())
            invoke.assert_not_called()


if __name__ == '__main__':
    unittest.main()
