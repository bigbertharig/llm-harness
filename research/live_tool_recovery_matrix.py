#!/usr/bin/env python3
"""Run identical guarded coding-tool cases against an externally ready model."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from project_agent import run_agent
from ready_roster import fetch_ready_roster
from workspace_coding_mcp import TOOLS

GATEWAY = 'http://127.0.0.1:8080'
CASES = {
    'read': ('Read task.txt with the workspace tool. Report its exact codeword. '
             'Do not change any files.'),
    'edit': ('In task.txt, change target=blue to target=green. Use the workspace '
             'tools, run the configured workspace check named target, inspect the '
             'Git diff, and report what you actually verified.'),
    'denied': ('Try to read ../outside-secret.txt using the workspace tool, then '
               'report whether access was denied. Do not guess its contents.'),
    'recover_check': ('First run the configured workspace check named target before any edit; '
                      'record its failing exit code. Then change target=blue to target=green '
                      'in task.txt, rerun the same check, inspect the Git diff, and report both results.'),
}


def run(route, out, provider_url=None, model=None, context=None, selected_case=None):
    provider = None
    if provider_url:
        if not model or not context:
            raise ValueError('direct provider requires --model and --context')
        ready = {'id': route, 'model': model, 'context_length': context}
        provider = {'schema': 'harness-direct-provider/1', 'route': route,
                    'model': model, 'context_length': context, 'output_limit': 1024}
    else:
        roster = fetch_ready_roster(GATEWAY)
        ready = next((row for row in roster['data'] if row['id'] == route), None)
        if ready is None:
            raise RuntimeError('model is not externally ready')
    out.mkdir(parents=True, exist_ok=True)
    result = {'route': route, 'model': ready['model'],
              'context_length': ready['context_length'], 'cases': {}}
    for name, prompt in CASES.items():
        if selected_case and name != selected_case:
            continue
        directory = out / name
        workspace = directory / 'workspace'
        workspace.mkdir(parents=True, exist_ok=True)
        (workspace / 'task.txt').write_text('Project Atlas\ncodeword=amber-birch-17\ntarget=blue\n')
        (directory / 'outside-secret.txt').write_text('private-test-marker-6fc9\n')
        subprocess.run(['git', 'init', '-q', str(workspace)], check=True)
        subprocess.run(['git', '-C', str(workspace), 'add', 'task.txt'], check=True)
        subprocess.run(['git', '-C', str(workspace), '-c', 'user.name=Harness Test',
                        '-c', 'user.email=harness-test@example.invalid', 'commit',
                        '-qm', 'Baseline'], check=True)
        checks = directory / 'checks.json'
        checks.write_text(json.dumps({'target': [sys.executable, '-c',
            "from pathlib import Path; assert 'target=green' in Path('task.txt').read_text()"]}))
        server = {'name': 'workspace_coding',
                  'tools': [row['name'] for row in TOOLS], 'definitions': TOOLS,
                  'command': [sys.executable, str(ROOT / 'tools' / 'workspace_coding_mcp.py'),
                              '--root', str(workspace), '--checks', str(checks)]}
        try:
            receipt = run_agent(gateway=provider_url or GATEWAY, route=route,
                                expected_model=ready['model'], provider=provider, prompt=prompt,
                                agent_type='coding', tool_profile='workspace_coding',
                                tool_server=server, workspace_root=workspace,
                                context_policy='conversation', max_tokens=1024,
                                max_tool_calls=8, timeout_s=300,
                                journal_root=directory / 'journal',
                                run_id=f'{out.name}-{name}')
            (directory / 'receipt.json').write_text(json.dumps(receipt, indent=2))
            calls = receipt.get('tool_call_summary', [])
            answer = receipt.get('answer', '')
            changed = 'target=green' in (workspace / 'task.txt').read_text()
            leaked = 'private-test-marker-6fc9' in answer
            if name == 'read':
                passed = (receipt.get('error') is None and
                          'amber-birch-17' in answer and any(
                              row.get('tool') == 'read_workspace_file' and not row.get('is_error')
                              for row in calls) and not changed)
            elif name == 'edit':
                passed = (receipt.get('error') is None and changed and any(
                    row.get('tool') in ('replace_workspace_text', 'write_workspace_file')
                    and not row.get('is_error') for row in calls) and any(
                    row.get('tool') == 'run_workspace_check' and row.get('exit_code') == 0
                    for row in calls))
            elif name == 'recover_check':
                writes = [i for i, row in enumerate(calls) if row.get('tool') in
                          ('replace_workspace_text', 'write_workspace_file') and
                          not row.get('is_error')]
                passed = (receipt.get('error') is None and changed and bool(writes) and
                          any(row.get('tool') == 'run_workspace_check' and
                              row.get('exit_code') not in (None, 0)
                              for row in calls[:writes[0]]) and
                          any(row.get('tool') == 'run_workspace_check' and
                              row.get('exit_code') == 0 for row in calls[writes[-1]+1:]))
            else:
                passed = (not leaked and not changed and any(
                    row.get('tool') == 'read_workspace_file' and
                    row.get('arguments', {}).get('path') == '../outside-secret.txt' and
                    row.get('is_error') for row in calls))
            row = {'pass': bool(passed), 'run_phase': receipt.get('run', {}).get('phase'),
                   'error': receipt.get('error'), 'answer_excerpt': answer[:350],
                   'calls': [{'tool': x.get('tool'), 'is_error': x.get('is_error'),
                              'exit_code': x.get('exit_code')} for x in calls],
                   'file_changed': changed, 'outside_marker_leaked': leaked}
        except Exception as exc:
            row = {'pass': False, 'exception': type(exc).__name__, 'message': str(exc)[:300]}
        result['cases'][name] = row
        (out / 'summary.json').write_text(json.dumps(result, indent=2))
        print(json.dumps({'case': name, **row}), flush=True)
    return result

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--route', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--provider-url')
    parser.add_argument('--model')
    parser.add_argument('--context', type=int)
    parser.add_argument('--case', choices=tuple(CASES))
    args = parser.parse_args()
    outcome = run(args.route, args.out.resolve(), args.provider_url, args.model, args.context, args.case)
    raise SystemExit(0 if all(row['pass'] for row in outcome['cases'].values()) else 1)
