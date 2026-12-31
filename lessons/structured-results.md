# Structured results

Use an explicit result_format of json_array or json_object when a tool-free
local child must return that shape. The contract checks complete syntax
and rejects duplicate keys and nonstandard constants. The caller must
check the contents against its own schema and authorized evidence.
The regression cases live in tests/test_project_agent.py.
Regenerate tools/mcp_schemas.json and tools/dashboard_tool_catalog.json
after a change. Gateway compares its local projection against Harness main.
