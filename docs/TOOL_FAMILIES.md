# Shared tool families

## Local tools come first

A local lead and a delegated worker should learn one operation name, argument schema and result format for each shared capability. A worker receives only the subset granted for its assignment. Keep account, mobile, workspace and write restrictions independent. Every core task should have a test that runs without a cloud model. External services may still require their own credentials.

**First priority — local execution.** Start with the Harness registry and reviewed MCP schemas. Gateway imports the generated catalog. The local project agent advertises the same short operation names for native functions and fallback requests. Each delegated bridge checks its profile and registry before admission, then checks the published input digest at discovery and again before dispatch. Existing qualified MCP names are accepted only for the bound server. The server identity stays in receipts.

**Cloud clients choose independently.** Keep permitted native tools available. Offer our tools as optional additions for useful capabilities such as rig access or local delegation. Avoid hiding a native tool, forcing a local equivalent or changing approval settings to make clients look alike. Provider namespaces belong in the adapter. Reconcile uncertain writes before any retry.

**Turn observed outcomes into local tests.** Start with an approved activity record or a user-provided example. Record only the task, visible operations, constraints and verified outcome needed to build a sanitized fixture. Keep unavailable details unknown. Never infer a tool preference from a forced choice. No background collection is required.

For example, a cloud agent might locate the commit that introduced a regression and verify a fix. Give a local agent a temporary repository with a known regression. Check whether it identifies the commit, cites the affected lines and runs the relevant check. If the agent can read files and history individually but cannot complete the task, investigate how it selects and combines those tools before adding a new one.

| Local capability | Current path | Next useful local test inspired by cloud tools |
|---|---|---|
| Read files and history | Five workspace reads and seven Git tools shared with delegated coding profiles | Find a changed symbol, cite its current lines and compare with a pinned revision. A worker currently receives one profile at a time. |
| Research | Three public search and fetch tools shared with research workers. Seven public GitHub reads remain Chat-only. | Find a source, return bounded evidence, then replay the citation against the pinned source. Evaluate a separate public GitHub worker grant before exposing it. |
| Edit and verify | Standalone coding profile has guarded edits and configured checks | Reject a stale hash, apply a scoped patch, run the named check and inspect the final diff in an isolated worktree. |
| Agent coordination | Delegation belongs to the lead. Local workers have bounded calls and journals. | Run sibling assignments and collect receipts after disconnect and cancellation without starting duplicate work. |
| Connected applications | Fourteen Google operations have a shared schema. Authentication and confirmation are separate. | Compare a read-only fixture and a denied write. For future desktop and CAD tools, begin with a paired read-only adapter and a document identity check. |

Compare the same fixture across local models first. Include wrong arguments, missing grants, output size, calls to completion, evidence quality and elapsed time. If offering a local tool to a cloud client, compare task results with and without the offer under equivalent permissions. Watch for confusion, duplicate calls and latency. A cloud model choosing its own tools is a valid outcome.

**Regression checks.** Run `python tools/run_test_suite.py agent_runtime` in Harness. Gateway `tests/test_local_tool_parity.py` compares real local file reads, Git status and diff on a temporary repository with the worker bridge. Set `TEST_HARNESS_TOOLS` to a Harness tools directory for non-sibling checkouts. These checks exercise tool behavior without model inference.

## Ownership and distribution decision

Harness owns model-facing schemas, reusable tool behavior and bounded execution. The
controlled service owns its operation: Gateway owns account/conversation mutations and
credentials; Orchestration owns hardware/runtime effects. A wrapper calls an authenticated
public operation and preserves its receipt. It does not edit another product's private
store. This is the accepted rule; existing script/store coupling is migration work.

Tools are independently usable through MCP. Standalone callers supply explicit grants and
provider/connector configuration; Chat/Coding surface names are Gateway policy. Product
network calls do not all require a Gateway relay. Gateway owns its remote ingress and
connection setup, while Harness owns its tool clients. Distribute tools as installable
entry points or configured services; sibling checkout paths are deployment debt.

See the [product boundary](../README.md#product-boundary) and [implementation status](../README.md#implementation-status).

The Harness registry (`tools/tool_registry.json`) in the Pi-hosted Harness repository is
the source of truth for tool identity, purpose, ownership, origin, current bundle, and
standardized execution contracts. `category` describes the job (search, local information,
delegation, external, diagnostics); `origin` describes whether the capability is a rig tool
or reaches another service; `family` is its current toolkit; `source_bundle` preserves where
it began. The top-level `bundles` list includes provider toolkits even before their native
tools have been audited. These fields do not grant permission. The generated dashboard
catalog is a projection, and Gateway still chooses which surfaces a Chat or Coding turn may
use. Remote workers execute digest-verified deployments from the owning Pi repository; they
are not alternate code authorities.

One logical tool may later have single-CPU, CPU-swarm, LLM, or GPU-script implementations.
Hardware variants retain one model-facing name and require a common result contract and
equivalence validator before they are substitutable. See
[logical tools and execution variants](TOOL_EXECUTION_VARIANTS.md).

| Family | Current surfaces | Availability |
| --- | --- | --- |
| `internal` | `rig_search`, `local_agents`, `gateway_reset`, `rig_info`, `workspace_read`, `workspace_git`, `local_rag_fixture`, `local_control`, `private_control` | Eight dashboard surfaces; the RAG fixture is a prototype. Chat and Coding have different allowlists. |
| `google` | `google_workspace` | Shared Gmail, Drive, Docs, and Sheets adapter for the dedicated rig account. Chat and delegated Chat children only; write calls are confirmed, idempotent, and receipted. |
| `daedalmap` | `daedalmap` | External MCP discovery record; no dashboard grant. |
| `deepwiki`, `openai`, `cloudflare` | One documentation surface each | Observed integrations; no dashboard grant. |
| `github` | `github_public` | Public, read-only repository metadata, directory paths, source text, commit history, and revision comparison at pinned commits. Chat only. Local Git inspection remains in `workspace_git` for Coding; it does not access GitHub. |
| `codex`, `claude` | None in the shared registry | Provider adapters own authentication, inference/session handling, and provider-only capabilities. Their built-in tools are not assumed to work for local models. |

## Combining operations

Start with the question the user wants answered. Combine deterministic steps that share one target, permission boundary and verification method. Keep independent actions separate when they have different side effects, require extra grants or can fail independently. Return intermediate observations alongside derived conclusions. Benchmark accuracy, calls, wall time and partial failures against the original sequence. The [desktop library](../tools/desktop/README.md) applies this to browser layouts, CAD, GIS and print files.

## Host control grant

The `local_control` and `private_control` MCP servers execute commands as the Pi service user, including its available sudo and SSH access. A conversation grant exposes the relevant command tool without a separate confirmation for each command. `local_control` has named Pi, rig, and worker targets; `private_control` reaches trusted hosts in the configured private subnet. The host tool now loads named targets, a private CIDR, and the SSH user from `HOST_CONTROL_CONFIG_PATH` or `~/.config/llm-harness/host-control.json`; see `tools/host_control_config.example.json`. A missing or invalid config fails closed. The conversation grant is the intended permission boundary for the trusted local network; commands do not request another approval. Keep remote browser and mobile grants separate, and treat tool output as untrusted data.

## Model-neutral tools

Gateway passes Harness MCP schemas and calls to local models and to its Claude API adapter. Codex dashboard sessions receive the same Harness MCP servers. The model sees the same tool name and argument contract. `google_workspace` is model-neutral even though Google remains its provider family: Qwen, Nemotron, smaller local workers, Codex, and configured API models all use the same operation names and Gateway receipts. `workspace_read` and `workspace_git` provide local discovery, working-tree inspection, commit metadata, historical file reads, and bounded revision comparison only in Coding. Chat gets public GitHub reads and the configured Google account without local workspace access.

Provider tools begin in their source bundle. A provider-specific surface can still be model-neutral: authentication and API execution stay behind Gateway while every model sees one canonical schema. Do not create competing provider and generic names for the same operation. Shell execution, edits, email sending, Drive writes, and GitHub mutations need explicit permission and review contracts; Google writes use required confirmation, request IDs, bounded arguments, and durable Gateway receipts.

For example, `google_workspace.search_mail` is currently a Google-specific read tool. A future `search_email` would live in the shared toolkit, take a provider/account parameter, and preserve `source_bundle: google`. At promotion, stop exporting `search_mail` to models; do not leave both names active. If an existing saved workflow still calls `search_mail`, the bridge may map that old name to `search_email` internally until migration is complete.

Public repository inspection is deliberately in Chat: `inspect_github_repo` resolves a URL to one commit and returns metadata, root paths, and a bounded README preview; directory, filename, file-read, commit, comparison, and file-history tools then inspect that repository using mandatory 40-character commit IDs. These are CPU/network fetches, not a model-generated plan, and they never execute repository code. The model still decides which claims need checking and which files matter. GitHub API responses, commit messages, diffs, and repository text are untrusted task data. The adapter uses unauthenticated public API reads, limits response and text size, and reports truncation. Private repository access and GitHub mutations require separate grants and are not offered here.

The 2026-11-18 Pi smoke used `punkpeye/awesome-mcp-servers` at commit `5fb385c3c56a004eacad6a21cb446205c787926b`. The first implementation resolved metadata and root paths but could not read its large README through GitHub's ordinary JSON content response. The adapter now uses GitHub's bounded raw-content response for larger text files. The smoke then returned a README preview and a requested twelve-line range. This proves the fetch path for that public repository, not the quality of any later model assessment. Future upgrades should preserve the same model-facing names and add deterministic caching, path ranking, and durable fetch receipts if real research runs show they help.

## Promotion path

1. Record an integration candidate with its real owner, origin, family, and observed status. A candidate is not a live tool.
2. Implement the Harness MCP adapter and deterministic contract tests; bound inputs, output, time, and authority.
3. Add it disabled to the registry with its effect, data boundary, repeatability,
   reconciliation, resource class, failure classes, and Pi-authoritative implementation
   variant. Review data movement and Chat/Coding access, then enable the dashboard projection.
4. Import the generated catalog into Gateway and Benchmarking, and test one tool roundtrip for each model family that will use it.
5. Benchmark calling reliability and quality separately from catalog availability. Orchestration only receives model load instructions; it does not own this catalog.
