# Logical tools and execution variants

Updated 2026-12-07. This document refines the shared tool direction in
[Tool families](TOOL_FAMILIES.md), the deterministic execution boundary in
[Harness framework](HARNESS_FRAMEWORK.md), and the upgrade sequence in
[Harness upgrade roadmap](HARNESS_UPGRADE_ROADMAP.md).

## One capability, several implementations

A model-facing plan should request a logical capability, not a specific machine
or implementation. Where useful, one logical tool may have several execution
variants:

- `cpu_swarm`: deterministic or bounded CPU work distributed across workers;
- `llm`: a bounded Harness model step over the same typed inputs and evidence;
- `gpu_script`: deterministic or statistical GPU computation without an agent
  conversation.

The current one-process implementations are identified as `cpu_single`. They are
the reference and fallback while distributed variants are developed. Not every
tool needs every variant. File reads, Git status, and exact hashes are naturally
CPU-only; ambiguous claim extraction may benefit from LLM variants; parsing,
embedding, or scanning may justify GPU scripts.

Variants do not receive different public tool names merely because they use
different hardware. The logical name, input contract, result contract,
permission boundary, and success meaning remain stable. Gateway may select an
eligible variant using availability, benchmark evidence, cost, and policy.
Orchestration resolves local accelerator placement. Harness enforces the
effective grant and records which variant actually ran.

## Equivalence, not assumed identity

Multiple implementations are substitutable only after they share a versioned
result contract and pass a deterministic equivalence validator.

For deterministic CPU and GPU implementations, the normalized structured
result should normally be identical. Ordering, timestamps, worker IDs, and
performance counters belong in receipts rather than semantic output.

LLM results are not expected to be byte-identical. An LLM variant is equivalent
only when a validator can establish the same required fields, evidence binding,
coverage rules, citation validity, and calibrated outcome vocabulary. Quality
thresholds require matched benchmark cases. If two implementations promise
meaningfully different guarantees, they are different logical tools rather
than variants of one tool.

A variant remains `candidate` until it passes:

1. the common input and result schemas;
2. fixed successful, empty, malformed, oversized, timeout, and cancellation
   cases;
3. the logical tool's equivalence validator against the reference variant;
4. permission and provenance tests;
5. restart and receipt tests appropriate to its execution mode;
6. model-quality benchmarks when the implementation uses an LLM.

## Repository source of truth

The selected, version-controlled project checkout is the source authority for
tool code, schemas, prompts/recipes, validators, manifests, and deployment
packaging. Workers and runtime hosts receive immutable deployments built from
that source; they do not become editable authorities.

Every executable variant therefore declares:

- `source_authority=pi_repository` (the version 1 contract's legacy name for
  the authoritative project repository);
- a relative `source_path` present in the owning project repository;
- an executor kind, placement owner, execution mode, and resource class;
- active, candidate, or planned status.

Execution mode and resource class are variant properties. A `cpu_single`
implementation can be synchronous while its equivalent `cpu_swarm` adapter is
a delayed durable job; a GPU-script or LLM variant may require a prepared local
runtime. The logical tool retains one success contract across those differences.

Deployment receipts should add the repository revision, clean/dirty state,
package or image digest, destination node, and verified deployed digest. A
worker must reject a task when the requested source revision or artifact digest
does not match its installed package. Results must report the executed digest
so Gateway can distinguish an unavailable variant from a stale one.

Remote edits should be treated as drift and replaced from the authoritative
project revision. No runtime should import Python modules by reaching into a
sibling checkout or a shared mutable directory on another node.

## Selection boundary

The eventual selection flow is:

```text
Gateway logical step
  -> eligible variants from the Harness catalog
  -> capability and benchmark policy
  -> Orchestration offer/admission when local acceleration is needed
  -> Harness bounded execution
  -> normalized result + variant/deployment receipt
```

Gateway owns the work-level choice and fallback order. Harness must not silently
change implementation after dispatch. A fallback is a new recorded attempt so
comparisons, failures, and resource use remain visible.

## Initial migration

`rig_info`, `workspace_read`, `workspace_git`, and `github_public` are the first
standardized surfaces. Their existing single-CPU implementations remain active and
their public MCP schemas are unchanged. Analyzer tools will be the first place
to add genuine CPU-swarm, LLM, and GPU-script candidates with shared result and
equivalence contracts.
