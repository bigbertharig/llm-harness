"""Continued chats keep file identity and refresh content before model use."""
import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from harness_core.run_api import RunAPI, SCHEMA


def task(request_id, prompt, workspace, parent=None, profile='workspace_read'):
    value = {'schema': SCHEMA, 'request_id': request_id, 'prompt': prompt,
             'conversation_id': 'chat-one', 'workspace_root': str(workspace),
             'tool_profile': profile, 'context_policy': 'conversation'}
    if parent:
        value['parent_run_id'] = parent
    return value


def config(workspace):
    return {'allowed_workspace_roots': [str(workspace)],
            'allowed_profiles': ['workspace_read', 'none'],
            'tool_servers': {'workspace_read': {'name': 'workspace_read',
                                                'tools': ['read_workspace_file']}}}


def test_file_identity_survives_restart_and_content_is_reread(tmp_path):
    workspace = tmp_path / 'workspace'
    (workspace / 'docs').mkdir(parents=True)
    file = workspace / 'docs' / 'spec.md'
    file.write_text('Owner: Mara\n')
    old_hash = hashlib.sha256(file.read_bytes()).hexdigest()
    seen = []
    def engine(**kwargs):
        seen.append(kwargs)
        receipt = {'run': {'phase': 'succeeded'}, 'answer': 'ACK',
                   'tool_call_summary': []}
        if kwargs['prompt'] == 'Read docs/spec.md':
            receipt['compaction'] = {'summary': 'Earlier chat discussed docs/spec.md and owner Mara.',
                                     'retained_turns': []}
            receipt['tool_call_summary'] = [{
                'tool': 'read_workspace_file', 'is_error': False,
                'evidence': {'path': 'docs/spec.md', 'sha256': old_hash,
                             'start_line': 1, 'end_line': 1}}]
        return receipt
    api = RunAPI(tmp_path / 'runs', engine, config(workspace))
    first = api.submit(task('first', 'Read docs/spec.md', workspace))['run_id']
    api.execute(first)
    assert api.status(first)['receipt']['file_references'][0]['sha256'] == old_hash
    file.write_text('Owner: Nila\n')
    api = RunAPI(tmp_path / 'runs', engine, config(workspace))
    second = api.submit(task('second', 'What did that doc say?', workspace, first))['run_id']
    api.execute(second)
    status = api.status(second)
    assert status['state'] == 'succeeded'
    assert seen[-1]['prior_turns'][0]['prompt'] == 'Earlier conversation checkpoint'
    fresh = seen[-1]['evidence_blocks'][0]['content']['fresh_read']
    assert fresh['content'] == 'Owner: Nila\n'
    assert fresh['sha256'] != old_hash
    assert status['receipt']['file_refresh'][0]['previous_sha256'] == old_hash
    assert status['receipt']['file_references'][0]['sha256'] == fresh['sha256']


def test_missing_referenced_file_fails_before_model_call(tmp_path):
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    file = workspace / 'notes.md'
    file.write_text('Earlier notes\n')
    calls = []
    def engine(**kwargs):
        calls.append(kwargs)
        return {'run': {'phase': 'succeeded'}, 'answer': 'ACK',
                'tool_call_summary': ([{'tool': 'read_workspace_file',
                  'is_error': False, 'evidence': {'path': 'notes.md',
                  'sha256': hashlib.sha256(file.read_bytes()).hexdigest()}}]
                  if len(calls) == 1 else [])}
    api = RunAPI(tmp_path / 'runs', engine, config(workspace))
    first = api.submit(task('first', 'Read notes.md', workspace))['run_id']
    api.execute(first)
    file.unlink()
    second = api.submit(task('second', 'Summarize notes.md', workspace, first))['run_id']
    api.execute(second)
    status = api.status(second)
    assert status['state'] == 'failed'
    assert 'must be reread' in status['receipt']['message']
    assert len(calls) == 1


def test_ambiguous_document_reference_needs_a_name(tmp_path):
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    (workspace / 'one.md').write_text('One\n')
    (workspace / 'two.md').write_text('Two\n')
    calls = []
    def engine(**kwargs):
        calls.append(kwargs)
        return {'run': {'phase': 'succeeded'}, 'answer': 'ACK',
                'tool_call_summary': [{'tool': 'read_workspace_file',
                  'is_error': False, 'evidence': {'path': name}}
                  for name in ('one.md', 'two.md')]}
    api = RunAPI(tmp_path / 'runs', engine, config(workspace))
    first = api.submit(task('first', 'Read both files', workspace))['run_id']
    api.execute(first)
    second = api.submit(task('second', 'What did that doc say?', workspace, first))['run_id']
    api.execute(second)
    assert api.status(second)['state'] == 'failed'
    assert 'ambiguous' in api.status(second)['receipt']['message']
    assert len(calls) == 1


def test_file_roles_survive_three_empty_compaction_summaries(tmp_path):
    workspace = tmp_path / 'workspace'
    docs = workspace / 'docs'
    docs.mkdir(parents=True)
    (docs / 'alpha.md').write_text('Owner: Mara\n')
    (docs / 'beta.md').write_text('Deployment procedure\n')
    seen = []

    def engine(**kwargs):
        seen.append(kwargs)
        if kwargs['prompt'].startswith('Read docs/alpha.md'):
            reads = []
            for name in ('alpha.md', 'beta.md'):
                file = docs / name
                reads.append({'tool': 'read_workspace_file', 'is_error': False,
                              'evidence': {'path': 'docs/' + name,
                                           'sha256': hashlib.sha256(file.read_bytes()).hexdigest()}})
            return {'run': {'phase': 'succeeded'}, 'answer': 'ACK',
                    'tool_call_summary': reads}
        receipt = {'run': {'phase': 'succeeded'}, 'answer': 'ACK',
                   'tool_call_summary': []}
        if kwargs['prompt'].startswith('Cycle'):
            receipt['compaction'] = {'summary': 'ACK', 'retained_turns': []}
        return receipt

    root = tmp_path / 'runs'
    parent = None
    prompts = ['Read docs/alpha.md and docs/beta.md. Alpha is the owner source; beta is deployment.',
               'Cycle one', 'Cycle two', 'Cycle three',
               'Which previously read document holds the owner?']
    for number, prompt in enumerate(prompts):
        api = RunAPI(root, engine, config(workspace))
        run = api.submit(task('turn-' + str(number), prompt, workspace, parent))['run_id']
        api.execute(run)
        status = api.status(run)
        assert status['state'] == 'succeeded'
        parent = run
    blocks = seen[-1]['evidence_blocks']
    index = next(block['content'] for block in blocks
                 if block['origin'] == 'harness-file-reference-index')
    assert index['kind'] == 'file_reference_index'
    assert {entry['path'] for entry in index['entries']} == {
        'docs/alpha.md', 'docs/beta.md'}
    assert all('Alpha is the owner source' in entry['user_reference']
               for entry in index['entries'])
    assert all('Owner: Mara' not in str(entry) for entry in index['entries'])


def test_file_index_is_not_surfaced_without_workspace_read_grant(tmp_path):
    workspace = tmp_path / 'workspace'
    workspace.mkdir()
    file = workspace / 'notes.md'
    file.write_text('Owner: Mara\n')
    seen = []

    def engine(**kwargs):
        seen.append(kwargs)
        return {'run': {'phase': 'succeeded'}, 'answer': 'ACK',
                'tool_call_summary': (
                    [{'tool': 'read_workspace_file', 'is_error': False,
                      'evidence': {'path': 'notes.md',
                                   'sha256': hashlib.sha256(file.read_bytes()).hexdigest()}}]
                    if len(seen) == 1 else [])}

    api = RunAPI(tmp_path / 'runs', engine, config(workspace))
    first = api.submit(task('first', 'Read notes.md', workspace))['run_id']
    api.execute(first)
    second = api.submit(task('second', 'Continue the conversation', workspace,
                             first, profile='none'))['run_id']
    api.execute(second)
    assert api.status(second)['state'] == 'succeeded'
    assert not seen[-1].get('evidence_blocks')
