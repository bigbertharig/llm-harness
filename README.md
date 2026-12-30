# llm-harness

Harness owns the agent loop and model-facing tooling: shared tools, prompts, context, compaction, sessions, delegation, execution limits and recovery. Its MCP tools, bounded project-agent loop, public in-process embedding interface, direct-provider execution and run API are active. External harnesses may reuse model and MCP interfaces; Gateway-managed substitution requires a specific tested adapter. Gateway owns conversations and account connections; Orchestration owns physical admission and runtime lifecycle.

## Product boundary

Harness owns bounded agent execution, model-facing tools, context management, delegation
and execution journals/receipts. Its caller supplies the objective, configured provider
and effective grants. Tool wrappers call the owning service for account, conversation or
hardware operations and do not edit that service's private state.

## Read this repo

- [Own Harness direction](docs/OWN_HARNESS_DIRECTION.md): how tested external behavior becomes shared project code.
- [Harness integration boundaries](docs/ENGINE_ADAPTERS.md): how our owned engine connects to
  providers, MCP tools, and Gateway, and how another harness can reuse selected interfaces.
- [Harness framework](docs/HARNESS_FRAMEWORK.md): the active deterministic layers and implementation status.
- [Read-only investigations](docs/READ_ONLY_INVESTIGATIONS.md) covers paged research, final answer validation and blind verification.
- [Harness upgrade roadmap](docs/HARNESS_UPGRADE_ROADMAP.md): proposed tool, guardrail,
  artifact, durable-job, and Analyzer upgrades before the later Gateway work-graph project.
- [Harness test playbook](docs/HARNESS_TEST_PLAYBOOK.md): how candidate harnesses are compared.
- [Live stress matrix](docs/LIVE_STRESS_MATRIX.md): multi-model compaction, child churn, and tool tests.
- [Shared tool families](docs/TOOL_FAMILIES.md): tool ownership, model-neutral adapters, and Chat/Coding grants.
- [Tool execution variants](docs/TOOL_EXECUTION_VARIANTS.md): one logical tool with validated
  single-CPU, CPU-swarm, LLM, or GPU-script implementations and a repository-authoritative source.
- [Search and research tool direction](docs/SEARCH_RESEARCH_TOOL_DIRECTION.md): migration of
  topic, people, contact, and event research arms into shared tools and workflow recipes.
- [Harness mode contract](docs/research/harness_mode_contract_2026-10-26.md): candidate boundaries and trial modes.
- [Future durable sessions](docs/REMOTE_SESSIONS_DESIGN.md): proposed session and remote-attachment contract; the deployed phone UI belongs to Gateway.
- [External sources](EXTERNAL_REPOS.md) and [upstream revisions](UPSTREAM.md): provenance of referenced harnesses.

## Local setup

Use this repository's environment rather than another project's interpreter:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python tools/run_test_suite.py --list
.venv/bin/python tools/run_test_suite.py agent_runtime local_tools
```

The default test configuration excludes ignored receipts and archived candidate results, and includes the current `rig_search` package contracts.
Named suites in `tests/suites.json` provide smaller change-scoped runs; the full command remains the release check.

## Moving tools to another computer

Install Harness on the machine where the tools should run. For window tools,
choose the computer with the interactive desktop. Opening a remote Gateway
in a browser leaves the tools on their original host.

1. Record the installed revision and which Gateway uses the connection.
2. Recreate the environment on the new host. Keep local credentials and
   window handles out of Git. Follow [window setup](docs/WINDOW_TOOLS.md)
   to grant a fresh, limited scope on that desktop.
3. Verify tool discovery from the intended client, then test a read-only
   action on a disposable window. Revoke the old grant after the new
   connection works. A successful model response alone cannot verify tools.

## Deployment boundary

Gateway and Harness may share a controller host or run as separately installed
services. `tools/project_agent.py` is the project-owned bounded turn/tool loop
used by delegated local children. It consumes prepared model routes, advertises
reviewed MCP schemas, enforces tool and turn budgets, records receipts, and
does not own admission or accelerator placement. Gateway owns dashboard
conversations and authenticated ingress. Orchestration enforces hardware rules
on each runtime host and runs admitted model services. The six external harness
adapters and their old comparison runners live only in the deletion-safe
`research/external_harnesses/` archive; they are not imported by the runtime
or default tests. Gateway-owned saved conversations support client recovery. A
separate durable Harness session service is a deferred design; see
[future durable sessions](docs/REMOTE_SESSIONS_DESIGN.md).

## Gateway interface for trials

The Gateway offers an OpenAI-compatible loopback API to the trial runners. The model examples and observations below are dated; inspect the current ready roster and Benchmarking registry before using a route:

| Endpoint | Use for the harness |
|---|---|
| `GET /v1/models` | the offered profiles as `gpu-rig/<id>`, each with `context_length` |
| `GET /v1/rig/ready-roster` | currently ready offered routes, served identity and actual context; the harness preflight source |
| `POST /v1/chat/completions`, `/v1/completions` | the model calls; a cold profile is loaded by the manager and the request is held until it is ready |
| `POST /tokenize`, `/detokenize` | exact counts where the ready route advertises a tokenizer path; Strata currently does not |
| `GET /v1/rig/status` | per-profile state |
| `/v1/manager/...` | leases, claims, model loads (llm-gateway `docs/MANAGER.md`) |

- Context overflow comes back as OpenAI's `context_length_exceeded`, so the harness can react to it.
- Offered profiles: llm-gateway `tools/generate_profiles.py` (`OFFER`) writes `remote_profiles.json`
  from the benchmarking registry; recorded trial offers included `chat-27b` (qwen3.6:27b, 65k), `gpt-oss-20b`, `coder-30b`,
  `devstral-24b`, `nex-split`, `coder-7b`. Tool calling: gpt-oss-20b passed all six native tool-call
  probes; coder-7b writes calls as text; nex-split misses `attempt_completion`.
- The core inference API listens on loopback. The separate phone dashboard is a Gateway service, not a harness trial endpoint.
- `python tools/ready_roster.py --gateway http://127.0.0.1:8080` fetches the versioned roster
  without sending an LLM request. Set `LLM_GATEWAY_API_KEY` if gateway authentication is enabled.
  An empty `data` array means no offered model is currently ready. The client does not select or
  load a model. Candidate adapters must send `X-Require-Ready: true` on completions and tokenizer
  calls; a cold or disappeared route then returns HTTP 409 instead of starting a load.
- `python tools/live_preflight.py --route gpu-rig/chat-27b --model qwen3.6:27b --out results/preflight.json`
  checks one externally prepared route through tokenization and chat, checks that a cold published
  route is refused, and verifies the rig's loaded profile did not change. The receipt stays local
  under `results/`; the test does not load or unload a model.
- Model choice belongs to benchmarking roles (llm-gateway `tools/role_model.py` resolves a role to a
  model). Do not hard-code model names here.

## Reading order

1. `docs/HARNESS_TEST_PLAYBOOK.md`: candidate onboarding, fixed-model comparison gates, and receipt shape.
   The first rough Codex result and DeepSeek setup check are in `docs/research/first_candidate_trial_2026-10-28.md`.
   Frozen short-chat and local MCP tool-use pilots are in `docs/research/short_control_trial_2026-11-02.md`
   and `docs/research/tool_use_trial_2026-11-02.md`. The six-server follow-up is
   `docs/research/mcp_matrix_trial_2026-11-02.md`; the current six-harness lane register is
   `docs/research/harness_suite_coverage_2026-11-02.md`.
2. `docs/research/harness_mode_contract_2026-10-26.md`: current design direction: the gateway and rig
   prepare model resources; the harness manages agent work within that fixed envelope.
   See [Strata integration](docs/research/strata_harness_integration_2026-11-03.md)
   for optional tokenization and update boundaries.
3. `docs/research/harness_candidate_survey_2026-10-26.md`: a preliminary shortlist and the comparison
   needed before treating any candidate as the best fit for the rig.
4. `docs/research/harness_comparison_test_design_2026-10-26.md`: a fixed-model conversation and
   compaction comparison protocol; design only, with no model integration yet.
5. `docs/research/async_tool_completion_contract_2026-10-27.md`: script output, durable completion
   events, and agent wake-up without repeated model polling.
6. `docs/research/harness_research_summary_2026-09-30.md`: the earlier recommendation (DeepSeek Harness fork
   and own as the backbone, Codex as cloud escalation and remote-attach reference, an MCP escape
   hatch), lessons, next steps.
7. `docs/research/deepseek_harness_research_2026-08-14.md`: what DeepSeek Harness does and what stays
   in our own code; its compaction section is the reference for long chats.
8. `docs/lessons_bench_checkpoint.md`: what the bench-checkpoint runs showed about context size,
   compaction, prompt caching, retries and exploration, as harness requirements.

The research names some files that have changed since: `model_task_library.json`,
`model_access.json` and `agents/model_assignments.json` were deleted on 2026-10-15 (the registry and
roles replaced them). Historical host assignments describe those experiments.
Use the current deployment instructions when choosing where to run tools.

## Earlier harness research backlog

The following list records the original DeepSeek Harness exploration. It is historical research. Current development adapts validated features from all six candidates into the project-owned Harness; a DeepSeek fork is not the integration plan.

1. **Fork and prune DeepSeek Harness** (research summary section 6): remove telemetry, confirm the
   build, add a `rig` profile with the gateway route and one chat preset.
2. **Chat first:** one model, one long conversation. llama-server reuses the cached prompt prefix,
   so only new tokens are processed; compaction rewrites the history and costs a full re-read. Compact
   rarely and in big chunks (DeepSeek defaults: threshold 0.8, retain 0.16). Measure prompt tok/s per
   profile first (llm-gateway `tools/model_check.py`). Returning to an old chat cheaply needs the
   host prompt cache for conversations (llm-gateway `docs/DESIGN_NOTES.md`, "on, bounded (build
   later)").
3. **Sessions:** append-only session log (`session-persistence-jsonl`) for resume and fork. A chat UI
   such as Open WebUI already stores its own history; the harness log is for agent sessions.
4. **Tool format per model:** run `bench-agent` (benchmarking `docker/bench-agent/`) on the offered
   profiles and pick native tool calls, text edits or GBNF per model.
5. **Prepared roster adapter:** accept the gateway's ready model routes and served limits, then expose
   them to the chosen harness as model options or subagents. Verify model identity and readiness; do not
   generate a second offer from the benchmarking registry.
6. **Gateway as dispatcher** (llm-gateway work): per-profile queue, queue depth in status, cancel on
   disconnect.
7. **Later:** durable leader on the rig side with remote attach (Codex `app-server-daemon` design),
   MCP server for the rig, a ledger of outcomes feeding back into the roster.

## Boundaries

The repos keep their own responsibilities. Benchmarking publishes tested model knowledge; the gateway's
existing importer takes in that knowledge and publishes model routes. Gateway and orchestration prepare
the rig and report which routes are actually ready. The harness consumes that prepared roster through a
gateway API. It needs model identity, served context and output limits, tool-call capability, and
availability. Its hash-verified model-catalog snapshot supports offline planning and trials; live
serving decisions use Gateway routes and the ready roster, not that snapshot.

The harness writes what it learns to `lessons/` (see `lessons/README.md`). Benchmarking copies those
lessons when requested (`scripts/active/collect_lessons.py`). At runtime the harness talks only to the
gateway's inference and roster APIs, not to another repo's files or llama-server ports.

The experimental `delegate_task` adapter passes role, minimum or exact context,
tool profile, and `auto|shared_model|separate_model` strategy to Gateway. It
never selects a card or computes free VRAM. Its durable child receipt preserves
Gateway's admission and Orchestration reservation receipts so guardrail and
model-quality experiments can be reproduced without turning Harness into a
hardware scheduler.

## Rules

- The harness talks to models only through the gateway API, never to llama-server ports or the rig.
- Model routes come from the gateway's prepared roster, never typed into agent code or inferred from
  benchmarking roles. A benchmark model ID used in a test plan is not automatically a ready gateway route.
- This repo is public: do not add keys, hostnames, network inventory, or private project notes.
- Keep upstream code out of this repo until the fork exists; record what is used in `UPSTREAM.md`.

## Implementation status

Implemented and tested: installable engine/MCP entry points, direct-provider execution,
Gateway ready-only compatibility, authenticated run control, stable event replay, bounded
input/cancel handling and restart reconciliation. Search comparisons moved to Benchmarking.
The full registered suites pass 178 tests plus 15 subtests. An isolated wheel install executes
an actual workspace tool through a fake provider with a fresh HOME and unrelated project.
Interrupted execution is intentionally not replayed; stack reconstruction remains separate
from the explicit reconciliation contract. See [standalone operations](docs/STANDALONE.md).
