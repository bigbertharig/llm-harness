import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from verified_quotes import resolve
from workspace_read_mcp import call


def test_seen_lines_only(tmp_path):
    path = tmp_path / 'policy.md'
    path.write_text("first unseen\nsecond seen\nthird unseen\n")
    name = 'read_workspace_file'
    args = dict(path='policy.md', start_line=2, max_lines=1)
    row = dict(tool=name, arguments=args, evidence=call(tmp_path, name, args))
    assert resolve(tmp_path, [row], 'QUOTE: second seen')[0]['line'] == 2
    with pytest.raises(ValueError):
        resolve(tmp_path, [row], 'QUOTE: first unseen')
    path.write_text('new version')
    with pytest.raises(ValueError, match='changed'):
        resolve(tmp_path, [row], 'QUOTE: second seen')


def test_partial_document_and_ambiguous_match(tmp_path):
    path = tmp_path / 'policy.md'
    path.write_text("first\nsecond seen\nthird seen\n")
    name = 'read_workspace_document_chunk'
    args = dict(path='policy.md', cursor=7, snapshot_sha256=call(
        tmp_path, name, dict(path='policy.md'))['snapshot_sha256'])
    row = dict(tool=name, arguments=args, evidence=call(tmp_path, name, args))
    assert resolve(tmp_path, [row], 'QUOTE: third seen')[0]['line'] == 3
    with pytest.raises(ValueError, match='ambiguous'):
        resolve(tmp_path, [row], 'QUOTE: seen')
