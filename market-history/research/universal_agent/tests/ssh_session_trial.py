"""Opt-in same-host SSH trial. The restricted test sshd calls this script."""
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from universal_agent.isolated_codex import PRIVATE_ROOT
from universal_agent import kr_analysis_repair, research_runtime

QUEUE = PRIVATE_ROOT / 'ssh_rule_recovery'
GOAL = '한국 증시 급락 전 변동성 격리 복구 연구에서 SSH 중단 후 동일 목표를 재개하라.'
GOAL_ID = 'research_' + hashlib.sha256(GOAL.encode()).hexdigest()[:12]
PROGRAM = QUEUE / 'programs' / GOAL_ID


def worker():
    original_write = kr_analysis_repair.write_state

    def stop_after_validation(path, record):
        original_write(path, record)
        if path.name == 'kr_repair_validated.json':
            # Kill this disposable supervisor after its durable validation receipt.
            os.kill(os.getpid(), signal.SIGKILL)

    kr_analysis_repair.write_state = stop_after_validation
    research_runtime.run(QUEUE, max_jobs=1, max_seconds=240)


def main(action):
    if action == 'worker':
        worker()
    elif action == 'launch':
        if QUEUE.exists():
            raise ValueError('This trial already has a checkpoint')
        research_runtime.submit(GOAL, QUEUE)
        PROGRAM.mkdir(parents=True)
        source = kr_analysis_repair.reviewed_script()
        broken = source.replace('returns[day_index-21:day_index-1]', 'returns[day_index-20:day_index]')
        (PROGRAM / 'kr_analysis_copy.py').write_text('# Preserved local annotation\n' + broken)
        with (QUEUE / 'detached.log').open('xb') as log:
            proc = subprocess.Popen([sys.executable, __file__, 'worker'], start_new_session=True,
                env={'PATH':os.defpath,'PYTHONPATH':str(Path(__file__).resolve().parents[2])},
                stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        print(json.dumps({'detached_pid':proc.pid}), flush=True)
        time.sleep(12)
    elif action == 'resume':
        state_path = PROGRAM / 'state.json'
        before = json.loads(state_path.read_bytes())
        receipt = PROGRAM / 'kr_repair_validated.json'
        receipt_sha = hashlib.sha256(receipt.read_bytes()).hexdigest()
        result = research_runtime.run(QUEUE, max_jobs=1, max_seconds=240)
        after = json.loads(state_path.read_bytes())
        assert result['statuses'][GOAL_ID] == 'COMPLETED_EXPLORATORY'
        for key in ('goal_id','goal_contract_sha256','plan_sha256','goal_deadline_monotonic','goal_boot_id'):
            assert before[key] == after[key]
        assert before['records']['validate_kr_index'] == after['records']['validate_kr_index']
        assert receipt_sha == hashlib.sha256(receipt.read_bytes()).hexdigest()
        assert after['records']['restore_kr_analysis']['attempts'] == 1
        assert json.loads(receipt.read_bytes())['candidate_origin'] == 'RULE_BASED_PATCH'
        assert after['network_requests_reserved'] == after['model_calls'] == 0
        assert (PROGRAM/'kr_analysis_copy.py').read_text().startswith('# Preserved local annotation')
        print(json.dumps({'goal':GOAL_ID,'status':after['status'],'generation':
            research_runtime._load(QUEUE/'state.json')['generation'], 'rules_applied':1,
            'receipt_sha256':receipt_sha, 'elapsed_since_goal_start_s':
            round(after['goal_budget_seconds']-(after['goal_deadline_monotonic']-time.monotonic()),2),
            'selection':[x['selected'] for x in after['selection_history']],
            'supervisor_attempts':research_runtime._load(QUEUE/'state.json')['jobs'][GOAL_ID]['attempt_count']}))
    else:
        raise ValueError('Unknown trial action')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) == 2 else os.environ.get('SSH_ORIGINAL_COMMAND'))
