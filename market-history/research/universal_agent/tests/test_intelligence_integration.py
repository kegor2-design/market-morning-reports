import hashlib
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from universal_agent import model_transport
from universal_agent.ai_research_planner import propose_design, validate_candidate
from universal_agent.isolated_codex import PRIVATE_ROOT
from universal_agent.research_planner import plan_goal
from universal_agent.research_runtime import plan_with_model
from test_ai_research_planner import GOAL, candidate_for


class ModelDesignTests(unittest.TestCase):
    def setUp(self):
        PRIVATE_ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)

    def test_one_shot_transport_to_queue_and_missing_capabilities(self):
        for supported in (True, False):
            with self.subTest(supported=supported), tempfile.TemporaryDirectory(dir=PRIVATE_ROOT) as tmp:
                goal = GOAL if supported else 'Evaluate hourly rainfall against municipal flood damage.'
                goal_id = 'research_' + hashlib.sha256(goal.encode()).hexdigest()[:12]
                candidate = candidate_for(goal) if supported else None
                design = dict(goal_id=goal_id, interpretation=goal, holdout_plan='sealed future window',
                    pit_requirements='first access evidence', resource_estimate='bounded',
                    stopping_condition='missing data', validation_metrics=['accuracy'],
                    hypotheses=[candidate['hypothesis']] if supported else ['flood damage rises'],
                    source_candidates=candidate['allowed_sources'] if supported else ['weather office'],
                    methods=candidate['evaluation_methods'] if supported else ['time split'],
                    required_data=candidate['data_requirements'] if supported else ['hourly rainfall'],
                    target_variables=[plan_goal(goal)['goal_contract']['target']] if supported else ['damage'],
                    missing_capabilities=[] if supported else ['municipal loss adapter'],
                    executable_candidate=candidate)
                queue = Path(tmp)
                scope = plan_with_model(goal, queue, approval={'status':'PREFLIGHT'})['required_scope']
                permit = dict(scope, project='proj_trial', status='APPROVED', max_cost_usd=0.05,
                    expires_at_utc=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat(),
                    accept_billing_overrun=True)
                with patch.dict(os.environ, OPENAI_PROJECT_ID='proj_trial', OPENAI_API_KEY='test'), \
                        patch.object(model_transport, 'exchange', return_value=(
                            json.dumps(design).encode(), {'input_tokens': 100, 'output_tokens': 200})) as exchange:
                    for invalid in (dict(permit, body_sha256='0'*64), dict(permit, accept_billing_overrun=False),
                                    dict(permit, expires_at_utc='2000-01-01T00:00:00+00:00'),
                                    dict(permit, max_cost_usd=0.00001)):
                        self.assertEqual(plan_with_model(goal, queue, approval=invalid)['status'], 'APPROVAL_REQUIRED')
                    self.assertFalse(exchange.called)
                    for _ in range(2):
                        result = plan_with_model(goal, queue, approval=permit)
                        self.assertEqual(result['status'], 'PENDING' if supported else 'BLOCKED_MISSING_CAPABILITIES')
                    exchange.assert_called_once()
                    self.assertEqual((queue/'state.json').exists(), supported)
                    if supported:
                        from universal_agent.research_runtime import run
                        with patch('universal_agent.process_supervisor._boot_id', return_value='different-boot'):
                            self.assertEqual(run(queue)['statuses'][goal_id], 'BLOCKED_EVIDENCE')
                        saved = json.loads((queue/'programs'/goal_id/'state.json').read_bytes())
                        self.assertEqual(saved['next_action'], 'GOAL_BOOT_CHANGED_REVIEW')
                        self.assertEqual(saved['selection_history'], [])

    def test_reviewed_repair_proposal_resumes_same_goal(self):
        from universal_agent.ai_research_planner import request_repair
        from universal_agent.kr_analysis_repair import reviewed_script
        from universal_agent.research_runtime import run, submit
        goal = '한국 증시 급락 전 변동성 격리 복구에서 검토된 모델 제안을 시험하라.'
        with tempfile.TemporaryDirectory(dir=PRIVATE_ROOT) as tmp:
            queue = Path(tmp)
            job = submit(goal, queue, await_patch_review=True)
            program = queue/'programs'/job['goal_id']
            program.mkdir(parents=True)
            source = program/'kr_analysis_copy.py'
            source.write_text(reviewed_script().replace("row['kospi']['close']", "row['kospi']['missing']"))
            self.assertEqual(run(queue)['statuses'][job['goal_id']], 'APPROVAL_REQUIRED')
            self.assertEqual(run(queue)['processed'], 0)
            scope = request_repair(goal, program, approval={'status':'PREFLIGHT'})['required_scope']
            permit = dict(scope, project='proj_trial', status='APPROVED', max_cost_usd=0.05,
                expires_at_utc=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat(),
                accept_billing_overrun=True)
            replacement = reviewed_script() + '\n# Distinct reviewed replacement\n'
            response = dict(goal_id=job['goal_id'], failed_source_sha256=scope['failed_source_sha256'],
                            target=source.name, replacement=replacement)
            with patch.dict(os.environ, OPENAI_PROJECT_ID='proj_trial', OPENAI_API_KEY='test'), \
                    patch.object(model_transport, 'exchange', return_value=(
                        json.dumps(response).encode(), {'input_tokens':123,'output_tokens':456})):
                self.assertEqual(request_repair(goal, program, approval=permit)['status'], 'VERIFIED')
            self.assertEqual(run(queue)['processed'], 0)
            (program/'kr_patch_approval.json').write_text(json.dumps(dict(goal_id=job['goal_id'],
                status='APPROVED', origin='AI_GENERATED_PATCH', failed_source_sha256=scope['failed_source_sha256'],
                replacement_sha256=hashlib.sha256(replacement.encode()).hexdigest())))
            self.assertEqual(run(queue)['statuses'][job['goal_id']], 'COMPLETED_EXPLORATORY')
            self.assertEqual(source.read_text(), replacement)
            self.assertEqual(json.loads((program/'state.json').read_bytes())['goal_contract_sha256'],
                             job['goal_contract_sha256'])

    def test_interrupted_model_reservation_prevents_a_second_goal_call(self):
        import multiprocessing
        import signal
        import universal_agent.ai_research_planner as planner
        # Isolate the simulated project slot from every other test or research permit.
        with tempfile.TemporaryDirectory(dir=PRIVATE_ROOT) as tmp, \
                patch.object(planner, 'PRIVATE_ROOT', Path(tmp)), \
                patch.dict(os.environ, OPENAI_PROJECT_ID='proj_trial', OPENAI_API_KEY='test'):
            def request(goal, directory):
                scope = propose_design(goal, directory, approval={'status':'PREFLIGHT'})
                if 'required_scope' not in scope:
                    return scope
                permit = dict(scope['required_scope'], status='APPROVED', max_cost_usd=0.05,
                    project='proj_trial', accept_billing_overrun=True,
                    expires_at_utc=(datetime.now(timezone.utc)+timedelta(minutes=1)).isoformat())
                return propose_design(goal, directory, approval=permit)
            def killed():
                with patch.object(model_transport, 'exchange', side_effect=lambda *args: os.kill(os.getpid(), signal.SIGKILL)):
                    request(GOAL, Path(tmp)/'first')
            child = multiprocessing.get_context('fork').Process(target=killed)
            child.start()
            child.join(10)
            self.assertEqual(child.exitcode, -signal.SIGKILL)
            with patch.object(model_transport, 'exchange', side_effect=AssertionError('unexpected replay')):
                self.assertEqual(request(GOAL, Path(tmp)/'first')['status'], 'BLOCKED_UNCERTAIN_MODEL_CALL')
                self.assertEqual(request(GOAL+' Another.', Path(tmp)/'second')['status'],
                                 'BLOCKED_UNCERTAIN_MODEL_CALL')

    def test_legacy_acquisition_order_reconstructed_only_for_exact_digest(self):
        from universal_agent.engine import canonical
        proposal = candidate_for(GOAL)
        for series in ('ust_10y', 'nyfed_sofr', 'ust_2y'):
            task_id = 'collect_' + series
            proposal['task_dag'].insert(0, dict(task_id=task_id, task_type='DATA_ACQUISITION',
                dependencies=['discover_'+series], allowed_actions=['DATA_RECOVERY']))
            proposal['task_dag'][-1]['dependencies'].append(task_id)
        plan = validate_candidate(GOAL, proposal)
        plan['tasks'][-3:] = reversed(plan['tasks'][-3:])
        checksum = hashlib.sha256(canonical(plan)).hexdigest()
        self.assertEqual(plan, validate_candidate(GOAL, proposal, sealed_sha=checksum))
        with self.assertRaises(ValueError):
            validate_candidate(GOAL, proposal, sealed_sha='0'*64)

    def test_wire_format_credentials_and_completion_validation(self):
        from types import SimpleNamespace
        replies = [{'model':model_transport.MODEL, 'status':'completed',
                    'output':[{'type':'message','content':[{'type':'output_text','text':'{"ok":true}'}]}],
                    'usage':{'input_tokens':42, 'output_tokens':8}}]
        with tempfile.TemporaryDirectory(dir=PRIVATE_ROOT) as tmp, \
                patch.dict(os.environ, OPENAI_PROJECT_ID='proj_trial', OPENAI_API_KEY='example-only'):
            def transport(args, **kwargs):
                self.assertEqual(args[-1], 'https://api.openai.com/v1/responses')
                self.assertEqual(args[1], '--disable')
                self.assertNotIn('example-only', str(args))
                self.assertNotIn('OPENAI_API_KEY', kwargs['env'])
                self.assertIn(b'Authorization: Bearer example-only', kwargs['input'])
                self.assertEqual(Path(args[args.index('--data-binary')+1][1:]).read_bytes(), b'{}')
                return SimpleNamespace(returncode=0, stdout=json.dumps(replies[0]).encode())
            with patch.object(model_transport.subprocess, 'run', transport):
                self.assertEqual(model_transport.exchange(b'{}', Path(tmp), 10),
                                 (b'{"ok":true}', {'input_tokens':42, 'output_tokens':8}))
                replies[0]['status'] = 'incomplete'
                with self.assertRaises(ValueError):
                    model_transport.exchange(b'{}', Path(tmp), 10)
