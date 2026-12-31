# Project-owned Harness framework

The active Harness is a small control plane around probabilistic models. External harnesses remain
removable references. Provider vocabulary terminates at adapters; authorization, state transitions,
tool execution, recovery, and terminal classification are deterministic project-owned mechanisms.

## Layers

1. **Contracts** — versioned run and event schemas, route/model identity, budgets, grants, fixture
   identity, and terminal reasons.
2. **Provenance boundary** — operator objectives remain separate from uploads, repositories, web
   pages, external messages, and tool results. External content is admitted as typed, digest-bound
   `untrusted_evidence`; callers cannot supply its role or trust. Evidence can inform an answer but
   cannot alter grants, approvals, policy, or the objective.
3. **Adapters** — translate Chat Completions, Responses, MCP, and validated text bridges into the
   canonical event vocabulary. Adapters do not decide permissions or success.
4. **Reducer** — a pure state machine consumes ordered events and decides the next allowed action.
   Every loop has a bound and progress invariant.
5. **Tool broker** — discovery, schema normalization, validation, approval binding, idempotency,
   execution, reconciliation, and result persistence are distinct transitions.
6. **Drivers** — deterministic multi-step operations such as complete-document reading and delayed
   jobs own their cursors/checkpoints. Models interpret evidence; they do not control mechanical
   progress loops.
7. **Journal and receipts** — append-only events are the recovery source of truth. A versioned run
   receipt references events and protected artifacts, while redacting sensitive payloads by default.
8. **Policies** — retry, compaction, delegation, cancellation, and finalization are small replaceable
   policies tested with fake providers and clocks.

The project-owned reducer and broker are the default engine. The Planned versioned engine adapter will connect
additional harnesses through the same task/event/receipt boundary. Provider adapters normalize model
and MCP protocols inside an engine; an engine adapter connects a complete bounded agent implementation
to an embedding caller while preserving the project's authorization boundary. See
[Harness engine adapters](ENGINE_ADAPTERS.md).

Gateway owns conversations, operator policy, and requested work. Orchestration alone owns hardware
admission and monitoring. Harness consumes explicit provider capabilities and grants, then returns auditable
events and a terminal receipt. The active loop requires a Gateway ready route; direct-provider
execution and the public embedding contract are Planned. Harness owns execution journals;
Gateway owns conversation history and projects events through their public interface.

## Implementation sequence

- P0a (built): canonical schemas and centralized terminal classification.
- P0b (integrated): scripted provider transport and a pure reducer for ordered model, tool,
  retry, compaction, child, input, and terminal events. Conformance tests cover full tool
  lifecycle, truncation repair, sequence/link rejection, transport errors, malformed provider
  payloads, and defensive request/response copies. The active project-agent adapter now emits the
  same canonical events used by these conformance tests.
- P0c (integrated for the project agent): a private JSONL journal validates the pure reducer under an exclusive
  process lock and fsyncs every accepted event. Recovery policy resumes validation/approval,
  permits execution only from the durable `approved` state, and treats `executing` as an uncertain
  outcome that must be reconciled rather than repeated. Committed results are persisted and then
  delivered as separate steps. Tool results are private artifacts and model-visible results cross
  the provenance boundary as untrusted evidence. Tool-specific reconciliation remains required
  before write-capable profiles can recover an uncertain dispatch automatically.
- P0-security (integrated boundary): uploaded files and all other external evidence have fixed
  source types, origins, content digests, and system-owned trust. Receipts retain provenance without
  copying content. Allowlist validation and approvals remain the authority boundary; prompt labels
  are defense in depth, not the security mechanism.
- P0d (document driver integrated): a model selects targeted reading or requests a complete read
  with cursor zero. The Harness then advances every cursor mechanically, pins the snapshot digest,
  journals each chunk, and reports exact contiguous coverage. Bounded compaction transactions remain.
- P1 (integrated core): the MCP result-shape matrix normalizes text-only, structured-only,
  mirrored mixed, distinct mixed, explicit error, malformed, empty, and oversized results have one
  canonical outcome. The pure input policy now makes normal sends wait for `turn_end`, permits steers
  only after a model, tool, or compaction boundary, and preserves FIFO order within each class.
  The durable session adapter emits and applies that policy across restart. Delayed jobs have
  canonical start,
  contiguous progress, and terminal events bound to a stable job ID, attempt, session, and tool call;
  recovery reconciles an active attempt and delivers a terminal receipt once without model polling.
  The supervisor owns bounded logs, atomic terminal receipts, timeout/cancellation, and exactly-once
  result delivery; a deterministic delayed-script fixture covers success, nonzero exit, timeout, and
  restart. Child completion, failure, timeout, and cancellation require durable receipts and recover
  without replay. Model-call receipts retain requested route, served model/provider, provider request
  ID, usage, finish reason, and latency. Tool-capable turns follow the task's requested call budget up
  to the hard cap of 12, with two separate tool-free finalization turns reserved for synthesis and one
  bounded truncation repair. Known transient pre-response provider failures receive at most one retry
  with a capped, cancellation-aware delay; failed attempts remain visible without consuming a logical model turn.
  Invalid requests and exhausted retries terminate explicitly. Each run is also bound to one stable
  conversation ID across events, receipts, and journal resume; contradictory conversation requests
  are constructed and persisted independently. Historical failure conversion and provider-specific
  adapters remain incremental P1 coverage.
- P2/P3: engine-adapter conformance, repeated live reliability, security adversaries, endurance, and
  pinned external subsets.

In the active integrated deployment, Benchmarking publishes measured model-specific generation
settings in the model library's runtime startup profile. Gateway passes the profile to Orchestration; the project agent inherits
those runtime defaults and sends only its task output budget. Harness has no sampler CLI or per-run
sampler overrides. Receipts identify `generation_settings_source=runtime_profile`; they do not claim
to have measured effective sampler values. Benchmarking experiments compare settings before updating
a profile. In the Planned standalone path, Orchestration owns explicit local runtime
configuration and direct providers expose their configured defaults; receipts preserve the source.
Harness does not add hidden sampler policy. Task contract v4 permits up to four independent native tool calls per turn while keeping
the text-call fallback to one strict JSON object; named tests, source paths, and symbols take priority
over broad documentation searches.

For local children without tools, `delegate_task` accepts an optional
`result_format`. The default `report` keeps evidence and verification in the
answer. Choose `json_object` for named fields, `json_array` for a list, or `python_expression` for a
single expression. Specify names, types and acceptance criteria in the task.
The same format applies to the existing single repair after truncation.
For example, the following request uses the manager's local candidate selection.

```json
{"agent_type":"coding","task":"Extract port (integer) and debug (boolean) from port=8181 debug=false.","result_format":"json_object"}
```

Check the MCP error flag first. The receipt includes the requested format and
the answer remains text. Harness requires a normal stop and parses the result.
It rejects arrays, duplicate keys and nonstandard constants in JSON object mode.
Python expressions are parsed without execution. Syntax alone cannot verify
field names, types, semantics or safe behavior. Validate against the task and
never evaluate a child response directly. Use a report when the assignment
needs tools, citations or a narrative explanation.

The P1 parent-boundary regression runs the real delegation MCP adapter and child wrapper with controlled
child outcomes. Timeout and cancellation produce one error response and one saved failure receipt,
release the child reservation once, and never retry or invent an answer. A reservation-release failure
also sets a nonzero receipt exit code. Active-agent restart integration and corrected-fact/compaction
retention remain separate pending gates.

No new general-purpose tool enters the active catalog without a named failure class, deterministic
contract test, receipt fields, permission owner, and rollback/recovery behavior.

The broker must append and fsync `tool.executing` before external dispatch. After that boundary it
must never infer that a missing response means the action did not happen. A retry requires either a
connector idempotency key tied to the normalized argument digest or a reconciliation result proving
the original action absent. `tool.committed` means the external outcome is known and references its
receipt; it does not mean the result has yet been durably stored or returned to the model.
An interrupted `executing`/`uncertain` call can advance through `tool.reconciled` only when a connector
proves a committed outcome with the exact durable argument digest and an external receipt. The result
is then persisted and delivered in separate restart-safe transitions; reconciliation never emits a
second `tool.executing` event.
