#!/usr/bin/env python3
"""Exercise the model-facing, operator-allowlisted delayed job path."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from project_agent import WORKSPACE_JOB_TOOL_DEFINITION, run_agent
from harness_core.recorder import RunRecorder
from ready_roster import fetch_ready_roster


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--route', required=True)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--provider-url')
    parser.add_argument('--model')
    parser.add_argument('--context', type=int)
    args = parser.parse_args()
    if args.out.exists():
        parser.error('output directory already exists')
    provider = None
    if args.provider_url:
        if not args.model or not args.context:
            parser.error('direct provider requires model and context')
        ready = {'model': args.model, 'context_length': args.context}
        provider = {'schema': 'harness-direct-provider/1', 'route': args.route,
                    'model': args.model, 'context_length': args.context,
                    'output_limit': 768}
    else:
        roster = fetch_ready_roster('http://127.0.0.1:8080')
        ready = next((row for row in roster['data'] if row['id'] == args.route), None)
        if ready is None:
            raise RuntimeError('route not externally ready')
    args.out.mkdir(parents=True)
    summary = {'route': args.route, 'model': ready['model'],
               'context_length': ready['context_length'], 'cases': {}}
    server = {'name': 'workspace_coding', 'tools': ['run_workspace_job'],
              'definitions': [WORKSPACE_JOB_TOOL_DEFINITION], 'command': ['unused']}
    fixture = ROOT / 'tools/fixtures/delayed_job.py'
    for case, extra, expected in [
            ('success', ['--steps', '3', '--delay-ms', '250',
                         '--marker', 'DELAYED_ATLAS_52'], 'succeeded'),
            ('nonzero', ['--steps', '2', '--delay-ms', '250',
                         '--exit-code', '7'], 'failed')]:
        folder = args.out / case
        workspace = folder / 'workspace'
        workspace.mkdir(parents=True)
        prompt = ('Call run_workspace_job with name=trial exactly once. Wait for its '
                  'terminal result. Report the actual status and exit code. '
                  'If it succeeds, report the final marker from its output; if it '
                  'fails, report the failure without claiming success.')
        receipt = run_agent(
            gateway=args.provider_url or 'http://127.0.0.1:8080',
            route=args.route, expected_model=ready['model'], provider=provider,
            prompt=prompt, agent_type='coding', tool_profile='workspace_coding',
            tool_server=server, workspace_root=workspace,
            context_policy='conversation', max_tokens=768, max_tool_calls=3,
            timeout_s=180, journal_root=folder / 'journal',
            run_id=f'{args.out.name}-{case}', delayed_jobs={
                'trial': {'argv': [sys.executable, str(fixture), *extra],
                          'timeout_s': 15}})
        (folder / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
        recorded = RunRecorder.resume(folder / 'journal', receipt['run']['run_id'])
        calls = [row for row in receipt['tool_call_summary']
                 if row['tool'] == 'run_workspace_job']
        event_types = [event['type'] for event in recorded.events]
        answer = receipt.get('answer') or ''
        passed = (len(calls) == 1 and calls[0].get('job_status') == expected
                  and event_types.count('job.started') == 1
                  and event_types.count('tool.result_delivered') == 1
                  and (('DELAYED_ATLAS_52' in answer) if case == 'success'
                       else ('7' in answer and 'failed' in answer.lower()
                             and 'job succeeded' not in answer.lower())))
        summary['cases'][case] = {
            'pass': passed, 'run_phase': receipt['run']['phase'],
            'job_status': calls[0].get('job_status') if calls else None,
            'job_exit_code': calls[0].get('exit_code') if calls else None,
            'job_started_events': event_types.count('job.started'),
            'delivery_events': event_types.count('tool.result_delivered'),
            'answer_excerpt': answer[:350], 'error': receipt.get('error')}
        (args.out / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
        print(json.dumps({'case': case, **summary['cases'][case]}), flush=True)
    return 0 if all(row['pass'] for row in summary['cases'].values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
