"""Real local MCP discovery and bounded calls without inference or cloud credentials."""
import json
from pathlib import Path
import sys

import pytest

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
from child_public_tools import call_tool, discover_tools, reviewed_definitions
import gateway_subagent as child
import project_agent as agent


def bridge(profile, root, monkeypatch):
    monkeypatch.setenv('RIG_SEARCH_ENV_FILE', str(root / 'unused'))
    directory = root / 'agent'
    directory.mkdir()
    child._child_tools(directory, root, profile, root)
    servers = json.loads((directory / 'mcp.json').read_text())['mcpServers']
    (name, launch), = servers.items()
    server = {'name': name, 'tools': list(launch['toolExposure']),
              'command': [launch['command'], *launch['args']],
              'reviewed_catalog': TOOLS / 'dashboard_tool_catalog.json'}
    server['definitions'] = discover_tools(server)
    return server


@pytest.mark.parametrize('profile', ['workspace_read', 'workspace_git', 'public_research', 'google_workspace'])
def test_local_model_sees_one_canonical_schema_per_granted_tool(profile, tmp_path, monkeypatch):
    server = bridge(profile, tmp_path, monkeypatch)
    snapshot = json.loads(server['reviewed_catalog'].read_text())['servers'][server['name']]
    expected = {row['name']: row['input_schema'] for row in snapshot['tools']
                if row['approval'] == 'automatic'}
    functions = [row['function'] for row in agent._openai_tools(server)]
    assert len(functions) == len(expected)
    assert {f['name']: f['parameters'] for f in functions} == expected
    assert 'mcp__' not in agent._tool_instruction(server, 4)


def test_read_dispatch_and_legacy_names_are_scoped(tmp_path, monkeypatch):
    server = bridge('workspace_read', tmp_path, monkeypatch)
    (tmp_path / 'sample.txt').write_text('local evidence')
    args = {'path': 'sample.txt'}
    def native(name):
        function = {'name': name, 'arguments': json.dumps(args)}
        message = {'tool_calls': [{'id': 'a', 'function': function}]}
        return agent._native_requests({'choices': [{'message': message}]}, server)
    for spelling in ['read_workspace_file', 'mcp__workspace_read__read_workspace_file']:
        assert native(spelling) == [('read_workspace_file', args, 'a')]
    for wrong in ['mcp__other__read_workspace_file', 'write_workspace_file', 'delegate_task']:
        with pytest.raises(agent.AgentLoopError):
            native(wrong)
    result = call_tool(server, 'read_workspace_file', args)
    assert result['structuredContent']['content'] == 'local evidence'
    with pytest.raises(ValueError, match='not allowed'):
        call_tool(server, 'write_workspace_file', args)


def test_reject_schema_change_and_duplicate_before_dispatch(tmp_path, monkeypatch):
    server = bridge('workspace_git', tmp_path, monkeypatch)
    row = server['definitions'][0]
    with pytest.raises(ValueError, match='exactly once'):
        reviewed_definitions(server, [row, row], [row['name']])
    with pytest.raises(ValueError, match='unreviewed'):
        reviewed_definitions(server, [dict(row, inputSchema={'type': 'string'})], [row['name']])
    data = json.loads(server['reviewed_catalog'].read_text())
    for tool in data['servers']['workspace_git']['tools']:
        tool['input_schema_sha256'] = '0' * 64
    server['reviewed_catalog'] = tmp_path / 'stale.json'
    server['reviewed_catalog'].write_text(json.dumps(data))
    with pytest.raises(ValueError, match='unreviewed'):
        call_tool(server, 'get_workspace_git_status', {})
