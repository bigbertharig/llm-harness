# Harness upgrade roadmap for tool-driven work

Updated 2026-12-07. This is a working design document for the next Harness
experiments. It does not approve a new Gateway planner, graph syntax, or
coordinator implementation.

## Direction

Follow the [local tool priorities](TOOL_FAMILIES.md#local-tools-come-first). Let cloud clients use their permitted native workflows and offer local capabilities where helpful. Turn useful observed outcomes into reproducible tasks for local chat and workers. Measure how well local models complete those tasks, regardless of which tools a cloud client chooses.

The project is moving toward modular tools without giving up independently
runnable domain packages. A package such as the GitHub Analyzer should own its
deterministic logic, tests, command-line entry point, and optional service. It
should also expose a small, reviewed MCP surface so a caller can compose its
capabilities with model judgments and other tools.

The eventual work model resembles the useful parts of Fabro: a durable graph
with dependencies, conditions, parallel branches, bounded repair loops, model
steps, deterministic checks, and human gates. That graph belongs to Gateway.
Harness executes one bounded model/tool assignment and returns authoritative
events and receipts. Orchestration resolves local runtime fit and hardware
lifecycle. Benchmarking establishes which model and recipe can perform a
particular kind of judgment.

This gives shoulders and arms a narrower, more useful meaning: they are
installable capability or tool suites, not independent schedulers, queues, or
fixed model personas. A job does not have to be packaged as a shoulder.

## Existing foundation

The project-owned Harness already provides much of the execution substrate:

- a pure reducer and canonical run/event vocabulary;
- append-only journals, terminal receipts, restart reconciliation, and delayed
  job supervision;
- model-neutral task envelopes, explicit tool grants, bounded turns and tool
  calls, duplicate-call protection, and tool-free finalization;
- MCP discovery, schema validation, normalized result handling, call guards,
  and a reviewed tool registry;
- typed, digest-bound untrusted evidence and separation between evidence and
  authority;
- bounded workspace, Git, public GitHub, search, rig-information, and delegated
  agent surfaces;
- fake-provider, fixture-tool, isolated-install, and live-model test lanes.

The next work should extend these mechanisms rather than introduce a second
agent loop or revive the retired Markdown planner.

## Boundary to preserve

| Owner | Owns | Does not own |
| --- | --- | --- |
| Gateway | requested work, future work graph, dependencies, work-level retries, cloud assignment, approvals and run presentation | MCP execution internals or GPU placement |
| Harness | bounded model/tool execution, grants, evidence admission, context, journals, receipts and step-level recovery | project scheduling or hardware selection |
| Tool package | domain logic, deterministic transformations, validation, artifacts and tool-specific reconciliation | the overall work graph |
| Orchestration | local model fit, admission, placement, runtime lifecycle and hardware recovery | user-work planning |
| Benchmarking | model/recipe capability evidence and comparative measurements | live assignment or admission |

A future Gateway graph should request capabilities and constraints, not GPU
indexes. Harness should consume the resulting prepared provider route and
effective grant. Tool metadata may describe a resource class or expected cost
for planning, but must not select a machine.

## Upgrade lanes

### 1. Standardized tool contract

Extend the registry and execution contract so production tool behavior is
explicit rather than inferred from descriptions. Candidate fields include:

- stable tool and contract version;
- owning service and permission owner;
- effect class: read, local write, external write, execution, or privileged;
- data boundary: local, private network, public network, or external account;
- idempotency and reconciliation strategy;
- synchronous, delayed, or artifact-producing result mode;
- input, inline-result, artifact, time, and call limits;
- named failure classes and terminal reasons;
- receipt schema and redaction policy;
- optional resource hints such as CPU-heavy, GPU-capable, or network-bound.

Keep model-facing names and schemas small. Internal implementation functions do
not each need to become tools. A useful tool represents a bounded unit of work
with an independently testable outcome.

One logical tool may have single-CPU, CPU-swarm, LLM, and GPU-script execution
variants. These are implementations of one stable contract, not separate
hardware-specific public tools. Multiple executable variants require a shared
result contract and deterministic equivalence validator. See
[Logical tools and execution variants](TOOL_EXECUTION_VARIANTS.md).

Acceptance requires registry validation, deterministic contract tests, a fake
implementation or fixture, permission review, receipt examples, and recovery
behavior before dashboard enablement.

### 2. General durable tool jobs

The delayed-script and child-job mechanisms prove the core pattern. Generalize
it for long-running analyzers and CPU fan-out without turning Harness into a
cluster scheduler:

- stable job, attempt, call, and argument-digest identities;
- start, progress, artifact, terminal, cancellation, and reconciliation events;
- bounded progress summaries rather than unbounded log injection;
- exactly-once terminal delivery to the model step;
- caller-visible waiting and cancellation;
- an adapter interface for a local process, Pi worker service, or another
  owning service.

The tool implementation or owning service decides how to fan work out across
CPU workers. Harness tracks the logical call and its evidence, not individual
worker placement.

### 3. Artifact and evidence bundles

Large repository work should not move source trees, indexes, scanner output, or
million-line evidence sets through model context. Add a common artifact
contract with:

- content digest, media/schema type, producer, source revision, and creation
  receipt;
- bounded preview and targeted read operations;
- immutable evidence references suitable for citations;
- retention and redaction policy;
- snapshot consistency checks across a run;
- explicit derivation links from source artifact to index, evidence bundle,
  assessment, validation result, and report.

Models should receive compact evidence manifests and request only the relevant
sections. Deterministic validators should reject citations that do not resolve
to the pinned artifact or source revision.

### 4. Deterministic drivers and tool composition

Continue moving mechanical loops out of model control. Useful drivers include:

- complete or targeted repository inventory;
- sharded file classification and symbol/dependency indexing;
- bounded search over pinned artifacts;
- scanner execution and normalized finding ingestion;
- evidence-obligation coverage and citation validation;
- comparison of two assessments against the same evidence ledger;
- report assembly from validated structured records.

Drivers may call several internal operations, checkpoint cursors, and emit one
logical receipt. They are not miniature planners: their transitions are fixed
and deterministic.

### 5. Guardrail profiles

Replace broad notions such as "can use repository tools" with composable,
auditable profiles. At minimum distinguish:

1. read-only inspection of a pinned snapshot;
2. deep static analysis that may run bounded parsers and scanners;
3. installation or execution in a disposable sandbox;
4. write-capable repository work;
5. public-network or authenticated external operations.

Level 3 repository testing must be a separate privileged execution surface,
not an option hidden inside a read tool. Its contract should require an
explicit grant, immutable input revision, disposable workspace, bounded CPU,
memory, disk and time, network default-off, secret-free environment, captured
commands and exit status, artifact limits, cleanup receipt, and uncertain-state
handling. Container or VM enforcement belongs to the execution owner; Harness
verifies the grant and preserves the receipt.

Adversarial tests should cover prompt injection in repositories and tool
results, symlink and path escape, archive bombs, malicious build scripts,
oversized output, secret exfiltration attempts, repeated calls, malformed
structured output, cancellation, and restart during dispatch.

### 6. Model capability and tool-use routing

The helper-policy prototype is the right boundary but needs broader evidence.
Define benchmarked task classes such as:

- claim extraction and normalization;
- evidence selection;
- repository architecture judgment;
- contradiction detection;
- security hypothesis generation;
- assessment adjudication;
- concise report synthesis.

For each class, Benchmarking should publish quality, tool-call reliability,
context needs, latency class, memory/runtime requirements, and failure modes.
For delegation follow `llm-gateway/docs/LOCAL_AGENT_DELEGATION.md`. Prefer independent chats of the strongest approved local generalist on one deployment. Queue when full. Benchmark a specialist against the same model with task-specific instructions and tools. Require a unique capability or repeatable benefit including load cost and foreground interference before automatic selection. Respect explicit user choices.

Gateway owns branch selection. Harness records requested capability, actual service and chat identity, effective limits and benchmark evidence without hard-coding model names. Compare bounded runs on immutable inputs and check claims against source evidence.

### 7. Context and result discipline

Repository analysis will stress context more than the current small tool
fixtures. Extend tests and policies for:

- structured evidence manifests and targeted retrieval;
- result budgets per tool and per run;
- deduplication by content and argument digest;
- preservation of objectives, open obligations, artifact IDs, and source
  revision across compaction;
- explicit incomplete-coverage reporting;
- final answers linked to structured assessments rather than reconstructed
  solely from conversation text;
- context exhaustion and model truncation at each phase.

The durable structured record is authoritative. Prose conversation is a view of
that record, not the only place project state exists.

### 8. Skills and workflow recipes

Skills are useful for teaching an agent when and why to combine tools. They are
not a substitute for deterministic code, grants, or recovery. A skill may
describe the Level 1/2/3 decision, evidence standards, escalation rules, and
report interpretation. It must not be the only enforcement for sandboxing,
permissions, citation validity, or completion.

Likely future skills are a repository claim audit and a repository security
audit. Create them only after the underlying tool contracts stabilize; until
then, keep experimental workflows as versioned test scenarios and task
envelopes so behavior remains measurable.

### 9. Observability and evaluation

Every experimental workflow should be reproducible from receipts. Add views or
exports for:

- elapsed and active time by deterministic tool, model step, wait, and retry;
- CPU/GPU/network resource class and owning service;
- input/output tokens and context pressure;
- tool calls, errors, duplicates, approvals, cancellations, and recovery;
- evidence coverage and citation validity;
- model disagreements and adjudication outcomes;
- estimated cost and operator time;
- final correctness scored against fixed fixtures or human review.

Do not optimize solely for exact elapsed time. The important comparison is the
quality and flexibility obtained from a resource configuration, including slow
split-GPU and large-server routes.

## GitHub Analyzer pilot

The Analyzer is a good first vertical test because it needs deterministic CPU
work, selective model judgment, immutable evidence, parallelism, and an eventual
privileged execution tier.

Its package should remain independently usable and initially expose a compact
surface resembling:

- `prepare_repository`: pin the revision and create an inventory artifact;
- `extract_claims`: create normalized, testable claims from declared behavior;
- `build_evidence`: satisfy claim-specific obligations with deterministic
  searches, indexes, static checks, and bounded CPU fan-out;
- `validate_assessment`: verify coverage, citations, contradictions, and
  unsupported conclusions;
- `compare_assessments`: compare multiple models against one evidence ledger;
- `render_report`: produce the human-facing claim-versus-reality report;
- separate privileged tools to prepare and execute Level 3 tests.

Model judgments remain Harness runs, not hidden model calls inside deterministic
tools. This preserves model identity, prompts, limits, and receipts and permits
Qwen, Nemotron, cloud, or future models to be compared fairly over identical
evidence.

The first end-to-end experiment should use a small known repository and one
larger repository, run two model branches concurrently where capacity permits,
and test failure/resume with one CPU worker or model route unavailable. It
should measure evidence quality and final correctness before throughput.

## Search and research pilot

The legacy research shoulder already divides topic, people, contact, and event
work into CPU and LLM stages. Its migration is the strongest early test of
`cpu_single`/`cpu_swarm` equivalence, network admission and caching, artifact
reuse, and per-item work-graph fan-out. The concrete inventory and proposed
logical tools are in [Search and research tool direction](SEARCH_RESEARCH_TOOL_DIRECTION.md).

## Suggested implementation sequence

1. Specify Tool Contract v2 and artifact/evidence schemas without changing the
   current public tools.
2. Wrap the Analyzer's deterministic core in an installable MCP service and CLI;
   enter its tools as disabled registry candidates.
3. Add fake Analyzer fixtures and contract tests for pinning, artifacts,
   citations, cancellation, restart, and malicious repository content.
4. Generalize durable delayed jobs behind one adapter and use it for bounded CPU
   fan-out.
5. Run Level 1 Analyzer trials with one model, then matched dual-model trials
   over the same saved evidence.
6. Add the deep static-analysis profile and large-repository stress tests.
7. Design and isolate the privileged Level 3 execution service; enable it only
   after adversarial and cleanup tests pass.
8. Feed the resulting step and receipt requirements into the later Gateway work
   graph design. Prototype the smallest graph needed to reproduce the proven
   Analyzer workflow; do not begin with a general planner UI.

## Decisions deliberately deferred

- Gateway work-graph schema and storage implementation;
- DOT, YAML, JSON, or another authoring representation;
- automatic plan generation by a manager model;
- dynamic replanning and cross-project scheduling;
- a universal distributed worker protocol;
- whether skills are packaged with Harness, Analyzer, or Gateway;
- security-audit product boundaries beyond shared evidence and tool contracts.

Experiments may inform these decisions, but Harness upgrades should not silently
claim ownership of them.

Tool source is not deferred: the Pi-hosted owning repository is authoritative.
Remote CPU and GPU nodes run immutable, digest-verified deployments built from
that source and report the executed revision/digest in their receipts.

## Success criteria

This phase succeeds when an independently runnable tool package can be installed,
registered, granted, executed, interrupted, reconciled, and evaluated through
Harness with deterministic receipts; when two models can judge the same pinned
evidence without duplicating collection work; and when Gateway can later compose
those exact capabilities without the package or Harness becoming a second
scheduler.
