# Harness agent guide

Harness owns tool implementations and the agent loop. Start in
[the framework](docs/HARNESS_FRAMEWORK.md) or [test playbook](docs/HARNESS_TEST_PLAYBOOK.md).
Search the index with `python tools/agent_index.py find json`.

- Inspect tools/tool_registry.json for standardized surfaces and the relevant
  server in tools/. Use tests/test_local_tool_parity.py for local grant behavior.
- Check schema and dashboard exports with `python tools/mcp_schema_snapshot.py check`
  and `python tools/export_dashboard_tool_catalog.py check`. Review changes before
  using sync. Share tools/dashboard_tool_catalog.json with both consumers.
- Record reusable findings under lessons/ following lessons/README.md.

<!-- fleet-index:start -->
## Find an existing tool first

Paths below start with the owning repository in github.com/bigbertharig.
Check the installed revision and local changes before assuming a checkout matches
the running service. If a sibling is absent, look up the path in its repository.

| Task | Start here |
| --- | --- |
| JSON output validation, supported formats and duplicate keys | `llm-harness/tools/subagent_contract.py` (matches_result_format) |
| Malformed JSON tool-call retry and agent loop | `llm-harness/tools/project_agent.py` |
| JSON generation constraints and strict parsing | `benchmarking/scripts/active/run_local_custom_task.py` (json_grammar, parse_strict_json) |
| Tool definitions, effects and schema snapshots | `llm-harness/tools/tool_registry.json`, `llm-harness/tools/mcp_schemas.json` |
| Public GitHub, rig status and workspace reads | `llm-harness/tools/github_public_mcp.py`, `llm-harness/tools/rig_info_mcp.py`, `llm-harness/tools/workspace_read_mcp.py` |
| Delegation and child result contracts | `llm-harness/tools/gateway_subagent_mcp.py`, `llm-gateway/docs/LOCAL_AGENT_DELEGATION.md` |
| Missing tools, retries or inconsistent answers | `llm-gateway/src/llm_gateway/dashboard/chat.py` (chat_tool_servers), `llm-gateway/src/llm_gateway/dashboard/dashboard_mcp_servers.py`, `llm-gateway/src/llm_gateway/dashboard/tool_runtime.py` |
| Codex sessions and local job callbacks | `llm-gateway/src/llm_gateway/dashboard/codex_bridge.py`, `llm-gateway/src/llm_gateway/dashboard/task_watches.py` |
| Tool awareness, conversation replay and strict scoring | `benchmarking/docker/bench-agent/CONVERSATION.md`, `benchmarking/docker/bench-agent/conversation_bench.py` |
| GPU admission, placement, queues and leases | `llm_orchestration/docs/CONTROL_PLANE.md`, `llm_orchestration/src/rig_control/manager/schedule.py` |
| Lessons and prior results | `benchmarking/scripts/active/collect_lessons.py` (--list), `benchmarking/BENCHMARK_LESSONS_LEARNED.md` |

For a missing capability, check the source schema, imported catalog, effective
grant, selected tools, actual call and result separately. A catalog entry does
not grant access. Preserve raw model output when grading strict JSON.

For work requiring LAN access, use the supplied Gateway run/watch instructions
or the rig's existing job runner. Verify the execution host and active jobs first.
A scheduled ChatGPT review may lack local mounts and SSH. Keep credentials,
private transcripts and receipts out of shared docs and Git.

Edit this section in `llm-harness/AGENTS.md`. From the Harness checkout run
`python tools/agent_index.py check` with sibling repos present. Use `sync` to
refresh only the marked sections and review each diff before committing.
<!-- fleet-index:end -->
