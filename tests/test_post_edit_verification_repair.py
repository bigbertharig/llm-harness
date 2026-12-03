"""A stale pre-edit check must not certify a later write."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from project_agent import run_agent
from workspace_coding_mcp import TOOLS


def _tool(name, arguments, number):
    return {'choices': [{'finish_reason': 'tool_calls', 'message': {
        'content': None, 'tool_calls': [{'id': f'call-{number}', 'function': {
            'name': f'mcp__workspace_coding__{name}',
            'arguments': json.dumps(arguments)}}]}}]}


def _final(text):
    return {'choices': [{'finish_reason': 'stop',
                         'message': {'role': 'assistant', 'content': text}}]}


def _run(monkeypatch, tmp_path, *, completes_repair):
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    content = 'target=blue\n'
    (workspace / 'task.txt').write_text(content)
    check_file = tmp_path / 'checks.json'
    check_file.write_text(json.dumps({'target': [sys.executable, '-c',
        "from pathlib import Path; assert 'target=green' in Path('task.txt').read_text()"]}))
    server = {'name': 'workspace_coding',
              'tools': [row['name'] for row in TOOLS], 'definitions': TOOLS,
              'command': [sys.executable, str(Path(__file__).resolve().parents[1] /
                                          'tools' / 'workspace_coding_mcp.py'),
                          '--root', str(workspace), '--checks', str(check_file)]}
    roster = {'data': [{'id': 'gpu-rig/test', 'model': 'test:1b',
                        'state': 'ready', 'context_length': 8192,
                        'output_limit': 1024}]}
    monkeypatch.setattr('project_agent.fetch_ready_roster', lambda *_: roster)
    sequence = [
        _tool('run_workspace_check', {'name': 'target'}, 1),
        _tool('read_workspace_file', {'path': 'task.txt'}, 2),
        _tool('replace_workspace_text', {'path': 'task.txt',
            'expected_sha256': hashlib.sha256(content.encode()).hexdigest(),
            'old_text': 'target=blue', 'new_text': 'target=green'}, 3),
        _final('The post-edit check passed.'),
        (_tool('run_workspace_check', {'name': 'target'}, 5) if completes_repair
         else _final('The post-edit check passed.')),
    ]
    if completes_repair:
        sequence.append(_final('The post-edit check exited 0.'))
    observed = []
    def complete(*args):
        observed.append(args)
        return sequence.pop(0)
    receipt = run_agent(gateway='http://fake', route='gpu-rig/test',
                        expected_model='test:1b', prompt='Check, edit, recheck.',
                        agent_type='coding', tool_profile='workspace_coding',
                        tool_server=server, workspace_root=workspace,
                        context_policy='conversation', complete=complete,
                        max_tool_calls=8, journal_root=tmp_path / 'journal')
    assert not sequence
    assert (workspace / 'task.txt').read_text() == 'target=green\n'
    assert receipt['verification_repair_attempted'] is True
    assert any('POST-EDIT CHECK REPAIR' in row.get('content', '')
               for row in observed[4][2] if isinstance(row.get('content'), str))
    return receipt


def test_stale_check_gets_one_repair_and_passes(monkeypatch, tmp_path):
    receipt = _run(monkeypatch, tmp_path, completes_repair=True)
    assert receipt['error'] is None
    assert receipt['run']['phase'] == 'succeeded'
    assert receipt['verification']['status'] == 'passed'
    assert [row['exit_code'] for row in receipt['tool_call_summary']
            if row['tool'] == 'run_workspace_check'] == [1, 0]


def test_stale_check_fails_if_model_claims_success_without_recheck(monkeypatch, tmp_path):
    receipt = _run(monkeypatch, tmp_path, completes_repair=False)
    assert receipt['run']['phase'] == 'failed'
    assert 'post-edit verification is stale' in receipt['error']
    assert receipt['verification']['status'] == 'stale_after_write'
