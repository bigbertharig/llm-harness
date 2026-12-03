#!/usr/bin/env python3
"""Two-process live coding continuation through a forced compaction boundary.

Run seed and continue as separate commands. The served model stays at its real
context; only Harness's local trigger is lowered for this focused mechanism test.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from harness_core.run_api import RunAPI, SCHEMA
from project_agent import run_agent
from ready_roster import fetch_ready_roster
from workspace_coding_mcp import TOOLS

GATEWAY = 'http://127.0.0.1:8080'
ROUTE = 'gpu-rig/gpt-oss-20b'
MODEL = 'gpt-oss:20b'


def configuration(workspace):
    return {'gateway': GATEWAY, 'allow_ready_routes': True,
            'allowed_workspace_roots': [str(workspace)],
            'allowed_profiles': ['workspace_coding'],
            'tool_servers': {'workspace_coding': {
                'name': 'workspace_coding',
                'tools': [row['name'] for row in TOOLS], 'definitions': TOOLS,
                'command': [sys.executable, str(ROOT / 'tools' / 'workspace_coding_mcp.py'),
                            '--root', '{workspace_root}']}}}


def task(request_id, prompt, workspace, parent=None):
    row = {'schema': SCHEMA, 'request_id': request_id,
           'conversation_id': 'live-coding-compaction', 'route': ROUTE,
           'expected_model': MODEL, 'workspace_root': str(workspace),
           'tool_profile': 'workspace_coding', 'context_policy': 'conversation',
           'agent_type': 'coding', 'max_tokens': 768, 'timeout_s': 300,
           'max_tool_calls': 8, 'prompt': prompt}
    if parent:
        row['parent_run_id'] = parent
    return row


def run_phase(out, phase):
    workspace = out / 'workspace'
    state = out / 'state'
    if phase == 'seed':
        out.mkdir(parents=True, exist_ok=True)
        workspace.mkdir(exist_ok=True)
        (workspace / 'task.txt').write_text('Project Atlas\ntarget=blue\n')
        subprocess.run(['git', 'init', '-q', str(workspace)], check=True)
        subprocess.run(['git', '-C', str(workspace), 'add', 'task.txt'], check=True)
        subprocess.run(['git', '-C', str(workspace), '-c', 'user.name=Harness Test',
                        '-c', 'user.email=harness-test@example.invalid',
                        'commit', '-qm', 'Baseline'], check=True)
        api = RunAPI(state, run_agent, configuration(workspace))
        first = api.submit(task('live-read',
            'Read task.txt using the workspace tool. Tell me the current target and retain it for a later edit.',
            workspace))['run_id']
        api.execute(first)
        first_status = api.status(first)
        (out / 'seed_receipt.json').write_text(json.dumps(first_status, indent=2))
        if first_status['state'] != 'succeeded' or not any(
                row.get('tool') == 'read_workspace_file' and not row.get('is_error')
                for row in first_status['receipt'].get('tool_call_summary', [])):
            raise RuntimeError('live seed did not complete a workspace read')
        parent = first
        for index in range(7):
            def filler_engine(**kwargs):
                return {'run': {'phase': 'succeeded'},
                        'answer': ('Routine checkpoint for Project Atlas. '
                                   'The planned target change remains pending. ') * 26}
            api.engine = filler_engine
            parent = api.submit(task(f'filler-{index}',
                ('Routine context only; do not change task.txt. '
                 'Keep the planned target change pending. ') * 17,
                workspace, parent))['run_id']
            api.execute(parent)
            if api.status(parent)['state'] != 'succeeded':
                raise RuntimeError('filler turn failed')
        (out / 'parent_id.txt').write_text(parent)
        print(json.dumps({'phase': 'seed', 'first_run': first, 'parent': parent,
                          'read_tools': len(first_status['receipt'].get('tool_call_summary', []))}))
        return
    parent = (out / 'parent_id.txt').read_text().strip()
    roster = fetch_ready_roster(GATEWAY)
    selected = next(row for row in roster['data'] if row['id'] == ROUTE)
    if selected.get('tokenizer_path') != '/tokenize':
        raise RuntimeError('ready tokenizer unavailable')
    lowered = dict(selected, context_length=4096)
    with patch('project_agent.fetch_ready_roster', return_value={**roster, 'data': [lowered]}):
        api = RunAPI(state, run_agent, configuration(workspace))
        run_id = api.submit(task('live-edit',
            'Continue the earlier coding task. In task.txt change target=blue to target=green. '
            'Use workspace tools to make the edit, then inspect the file or diff and report what actually changed.',
            workspace, parent))['run_id']
        api.execute(run_id)
        status = api.status(run_id)
    (out / 'continuation_receipt.json').write_text(json.dumps(status, indent=2))
    text = (workspace / 'task.txt').read_text()
    receipt = status.get('receipt') or {}
    result = {'phase': 'continue', 'run_id': run_id, 'state': status['state'],
              'compacted': bool(receipt.get('compaction')),
              'tool_calls': [(row.get('tool'), row.get('is_error'))
                             for row in receipt.get('tool_call_summary', [])],
              'target_green': 'target=green' in text,
              'answer': receipt.get('answer', '')[:300],
              'error': receipt.get('error')}
    (out / 'result.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result))
    if (status['state'] != 'succeeded' or not result['compacted'] or
            not result['target_green'] or not any(
                name in ('replace_workspace_text', 'write_workspace_file') and not error
                for name, error in result['tool_calls'])):
        raise RuntimeError('live coding continuation failed its gate')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=('seed', 'continue'))
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    run_phase(args.out.resolve(), args.phase)
