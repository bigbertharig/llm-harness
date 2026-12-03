#!/usr/bin/env python3
"""Kill a live Harness caller during a delayed job and resume its RunAPI run."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from harness_core.journal import EventJournal
from harness_core.run_api import RunAPI, SCHEMA
from project_agent import (WORKSPACE_JOB_TOOL_DEFINITION, run_agent,
                           resume_delayed_job)
from ready_roster import fetch_ready_roster


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--route', required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('output directory already exists')
    roster = fetch_ready_roster('http://127.0.0.1:8080')
    ready = next((row for row in roster['data'] if row['id'] == args.route), None)
    if ready is None:
        raise RuntimeError('route is not externally ready')
    out = args.out.resolve()
    out.mkdir(parents=True)
    workspace = out / 'workspace'
    workspace.mkdir()
    state = out / 'state'
    fixture = ROOT / 'tools/fixtures/delayed_job.py'
    server = {'name': 'workspace_coding', 'tools': ['run_workspace_job'],
              'definitions': [WORKSPACE_JOB_TOOL_DEFINITION], 'command': ['unused']}
    config = {'gateway': 'http://127.0.0.1:8080', 'route': args.route,
              'expected_model': ready['model'],
              'allowed_profiles': ['none', 'workspace_coding'],
              'allowed_workspace_roots': [str(workspace)],
              'tool_servers': {'workspace_coding': server},
              'delayed_jobs': {'trial': {'argv': [sys.executable, str(fixture),
                  '--steps', '30', '--delay-ms', '100', '--marker', 'LIVE_RESTART_ATLAS_83'],
                  'timeout_s': 8}}}
    config_file = out / 'config.json'
    config_file.write_text(json.dumps(config, indent=2) + '\n')
    api = RunAPI(state, run_agent, config, recovery_engine=resume_delayed_job)
    task = {'schema': SCHEMA, 'request_id': 'live-restart-1',
            'prompt': 'Call run_workspace_job with name trial once. Wait for completion, '
                      'then report the actual status, exit code, and final marker.',
            'agent_type': 'coding', 'tool_profile': 'workspace_coding',
            'workspace_root': str(workspace), 'context_policy': 'conversation',
            'timeout_s': 90}
    run_id = api.submit(task)['run_id']
    child_file = out / 'caller.py'
    child_file.write_text('''import json,sys
from pathlib import Path
from harness_core.run_api import RunAPI
from project_agent import run_agent
config=json.loads(Path(sys.argv[2]).read_text())
RunAPI(Path(sys.argv[1]),run_agent,config).execute(sys.argv[3])
''')
    env = dict(os.environ)
    env['PYTHONPATH'] = str(ROOT / 'tools')
    caller = subprocess.Popen([sys.executable, str(child_file), str(state),
                               str(config_file), run_id], env=env,
                              stdout=(out / 'caller.stdout').open('wb'),
                              stderr=(out / 'caller.stderr').open('wb'))
    journal = EventJournal(state / 'journals', run_id)
    try:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if journal.path.exists():
                events, _ = journal.read()
                if any(e['type'] == 'job.started' for e in events):
                    break
            if caller.poll() is not None:
                raise RuntimeError('caller exited before job.started')
            time.sleep(.05)
        else:
            raise TimeoutError('job did not start')
        caller.kill()
        caller.wait(timeout=3)
        resumed = RunAPI(state, run_agent, config,
                         recovery_engine=resume_delayed_job)
        before = resumed.status(run_id)['state']
        resumed.resume(run_id)
        while time.monotonic() < deadline:
            status = resumed.status(run_id)
            if status['state'] in ('succeeded', 'failed', 'reconciliation_required'):
                break
            time.sleep(.1)
        else:
            raise TimeoutError('recovered run did not finish')
        events, _ = journal.read()
        kinds = [e['type'] for e in events]
        answer = (status.get('receipt') or {}).get('answer') or ''
        summary = {'route': args.route, 'model': ready['model'],
                   'run_id': run_id, 'state_before_resume': before,
                   'state_after_resume': status['state'],
                   'job_started': kinds.count('job.started'),
                   'job_succeeded': kinds.count('job.succeeded'),
                   'tool_deliveries': kinds.count('tool.result_delivered'),
                   'run_succeeded': kinds.count('run.succeeded'),
                   'answer_excerpt': answer[:500],
                   'pass': status['state'] == 'succeeded'
                           and 'LIVE_RESTART_ATLAS_83' in answer
                           and kinds.count('job.started') == 1
                           and kinds.count('tool.result_delivered') == 1}
        (out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
        print(json.dumps(summary))
        return 0 if summary['pass'] else 1
    finally:
        if caller.poll() is None:
            caller.kill()
            caller.wait(timeout=3)

if __name__ == '__main__':
    raise SystemExit(main())
