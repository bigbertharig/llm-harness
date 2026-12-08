# Search and research tool direction

Updated 2026-12-07. This document maps the legacy research shoulder and its
four arms onto the shared Harness tool contracts and future Gateway work graph.
It builds on [shared tool families](TOOL_FAMILIES.md),
[execution variants](TOOL_EXECUTION_VARIANTS.md), and the
[Harness upgrade roadmap](HARNESS_UPGRADE_ROADMAP.md).

## What exists

The Pi contains a nested `list-generator` repository under the retired
Orchestration plans tree. It is the common implementation behind four research
modes:

1. prospecting: natural-language request to ranked people or companies;
2. contact enrichment: partial records to sourced professional profiles;
3. topic/news research: a topic and time window to a sourced digest;
4. event discovery: event type, place, and time window to a structured timeline.

The shared code already separates many CPU and LLM stages. It includes search
providers, page fetching and cleaning, date extraction, scoring, deduplication,
input normalization, per-person and per-day fan-out, LLM evaluation/extraction,
and report compilation. The arm plans explicitly describe independent
CPU -> LLM -> CPU lanes for each person, day, or event.

The implementation is not yet a reusable tool package:

- it is coupled to legacy plan placeholders, batch directories, NFS paths,
  Ollama environment variables, and the retired brain/worker vocabulary;
- event discovery owns a separate script set while the other modes mostly call
  the shared shoulder;
- frozen submission copies duplicate scripts under runtime input directories;
- direct DuckDuckGo and page-fetch logic overlaps the active Harness
  `rig_search` provider router;
- result schemas exist in several scripts and plans rather than one versioned
  contract set;
- the active shoulder has no test files even though it contains dozens of
  scripts and substantial parsing, scoring, and quality logic;
- old plans mix workflow definition, hardware choice, model names, commands,
  and domain policy.

The nested repository is physically on the Pi and has useful Git history. It
should be preserved as migration input, not used as a mutable shared runtime
directory or copied independently to workers.

## Architectural decision

Create one independently installable, Pi-authoritative research-tools package.
It owns deterministic research logic, schemas, provider adapters that are not
already shared, tests, CLI entry points, and an MCP service. The legacy arms
become fixtures and workflow references after their useful behavior is covered.

The four modes are Gateway work-graph recipes or later skills over common
logical tools. They are not four copies of the search engine and do not own
their own scheduler.

```text
topic / people / contact / event request
                 |
       Gateway workflow recipe
                 |
       common logical research tools
        /          |           \
 cpu_single    cpu_swarm      llm or gpu_script
                 |
       normalized evidence artifacts
                 |
       validation and final synthesis
```

Harness supplies grants, model/tool execution, provenance, bounds, and
receipts. Gateway owns the graph, fan-out policy, retries, and variant choice.
The Gateway fleet scheduler can place `cpu_swarm` shards. Orchestration remains
responsible for local model and accelerator placement.

## Logical tool layers

### Three deliberately separate phases

Research collection is not one swarm operation:

1. **Find URLs (discovery).** A small centrally admitted search stage chooses a
   provider and issues a bounded query. Search-provider quotas and upstream
   engine limits are shared resources, so adding workers must not multiply
   simultaneous discovery calls. Results are URL candidates, not evidence.
2. **Visit URLs (retrieval).** A deterministic admission step selects a bounded
   URL manifest. CPU workers may fetch independent admitted URLs in parallel,
   subject to the global budget, per-domain concurrency, robots/source policy,
   caching, and retry-after state.
3. **Process documents (local work).** Cleaning, hashing, metadata extraction,
   deterministic scoring, and deduplication are the natural high-fan-out CPU
   swarm stages because they do not consume search-provider quotas.

The Pi-authoritative package now exposes `plan_url_discovery` for phase one and
`prepare_research_fetches` for the boundary into phase two. Neither tool sends a
network request. The existing Harness `search_web` and `fetch_page` tools remain
the live single-request primitives; a future durable retrieval executor will
consume the fetch manifest.

### Provider evidence and provisional routing

The November 2026 comparison used matched GIS person, organization,
publication, and event cases, plus a named-person case and older official-source
controls. It is enough to seed a versioned policy, not declare a universal
winner:

| Provider | Provisional role | Evidence and limitation |
| --- | --- | --- |
| SearXNG | Cheap broad first pass | Strong older official-document control and fast tuned runs; sparse narrow person/site results and vulnerable to upstream throttling. |
| Direct DuckDuckGo | Free fallback after a health probe | Older controls succeeded, but later Pi probes returned empty/cooldown responses. |
| Exa | Early targeted source discovery | Best small-sample official organization/publication/event precision; mirror duplicates still need normalization. |
| Tavily | Broad metered fallback | Broad yield, but weak requested-role precision in the person case. |
| Firecrawl | Broad fallback and future search-plus-content experiment | Useful coverage with aggregator/social noise; scrape mode was not part of the comparison. |
| SerpApi | Last fallback pending revalidation | Poorer strict-site relevance and opaque redirects in the sample. |

The November 4 concurrency trial is the clearest scheduler result: worker counts
of one, two, and four all produced zero nonempty results and rate-limit signals.
Four workers only increased the throughput of empty throttled responses, and a
spaced recovery remained limited. Discovery therefore needs a shared quota
ledger and adaptive cooldown, not `cpu_swarm` fan-out.

### Shared collection primitives

These should be small, deterministic, and useful outside any one research
mode:

| Logical tool | Job | Likely variants |
| --- | --- | --- |
| `search_sources` | Execute one centrally admitted bounded provider query and normalize hits | `cpu_single`; concurrency belongs behind a shared provider quota ledger, not worker fan-out |
| `fetch_documents` | Fetch bounded selected URLs with content type, digest, status, and provenance | `cpu_single`, `cpu_swarm` |
| `normalize_documents` | Clean text and metadata into immutable document artifacts | `cpu_single`, `cpu_swarm`; `gpu_script` only for proven heavy transforms |
| `deduplicate_evidence` | Canonical URL and content/near-duplicate grouping | `cpu_single`, `cpu_swarm`, optional embedding `gpu_script` |
| `rank_evidence` | Apply a declared deterministic score recipe | `cpu_single`, `cpu_swarm`, optional cross-encoder `gpu_script` |

The active Harness `search_web` and `fetch_page` tools are the first provider
boundary. The new package should call or reuse their provider/router contracts
instead of adding another unrelated DuckDuckGo implementation. Batch collection
may use a durable tool job around the same provider logic.

### Deterministic domain transforms

| Logical tool | Job | Natural fan-out |
| --- | --- | --- |
| `prepare_time_windows` | Turn a date range into day/window work items | usually `cpu_single` |
| `normalize_contacts` | Parse CSV/JSON/Markdown contacts into a stable schema | `cpu_single`, large files may use `cpu_swarm` |
| `build_query_matrix` | Expand structured terms, domains, dates, and exclusions without inventing strategy | `cpu_single` |
| `score_identity_evidence` | Compute name/company/email/source match signals | per person/source on `cpu_swarm` |
| `merge_event_candidates` | Normalize dates/locations and group reports of the same event | `cpu_single`, `cpu_swarm`, optional `gpu_script` for large semantic grouping |
| `compile_research_output` | Validate and render structured results | normally `cpu_single` |

Domain-specific transformations should remain separate when their success
meaning differs. Identity matching and event deduplication are not hardware
variants of one generic scoring tool.

### Judgment tools or Harness model steps

| Capability | Job | Appropriate implementations |
| --- | --- | --- |
| `formulate_search_strategy` | Resolve ambiguous intent and choose query/source coverage | primarily `llm`; deterministic templates as a limited baseline |
| `evaluate_relevance` | Judge whether evidence satisfies the requested topic/person/event | `llm`, benchmarked `gpu_script` classifier, deterministic baseline where valid |
| `extract_people` | Produce sourced person/company candidates | `llm`, optional local NER `gpu_script`, limited CPU rules |
| `extract_events` | Produce sourced event candidates with dates and places | `llm`, optional domain parser/classifier variants |
| `adjudicate_identity` | Decide whether sources refer to the same person | `llm` or benchmarked classifier; deterministic high-confidence cases first |
| `synthesize_research` | Create the final sourced narrative from validated records | normally `llm` |

Model judgments should normally be explicit Harness steps so route identity,
prompt/recipe, evidence, context limits, and receipts remain visible. A model
may be packaged as a logical tool variant only when every implementation shares
the same structured result contract and equivalence/quality validator.

## Where the CPU swarm helps

Research is a strong swarm workload when work is divided by admitted URL, person,
date window, event candidate, or document. Useful swarm work includes:

- page fetching after global admission;
- HTML/text cleaning, hashing, metadata and date extraction;
- deterministic source filtering and scoring;
- exact and near-duplicate grouping;
- parsing many input contacts;
- assembling evidence bundles for independent candidates;
- monitoring known sources for changes.

Discovery queries may run concurrently only when the central controller proves
that their provider, credential, and egress budgets are independent. A worker
count is never itself permission to increase search traffic.

The limiting resource is often not CPU. Search-provider quotas, robots policy,
shared public IPs, connection limits, and repeated downloads apply to the whole
fleet. `cpu_swarm` therefore requires a central admission and cache contract:

- rate budgets by provider, domain, credential, and egress identity;
- canonical request keys and cached immutable responses;
- per-domain concurrency and retry-after handling;
- duplicate suppression before dispatch;
- bounded response and artifact sizes;
- cancellation and late-result rejection;
- source terms and data-handling policy;
- accepted-result receipts tied to worker and deployed code digest.

Adding workers should increase independent coverage and local processing, not
multiply traffic against the same target. The Gateway fleet queue already has
stable job IDs, leases, retry limits, stale-worker reassignment, and first-result
acceptance; research shards need to add these network-specific controls.

Future Pi fleets may have multiple legitimate egress networks. Workers should
advertise an opaque `egress_id` and optional region as capabilities, and every
network receipt should record the selected identity. Routing may use that for
availability, locality, or provider-approved independent quotas. Global
credential quotas, terms, robots policy, cooldowns, and per-domain limits still
apply across the fleet; egress selection must not become automatic throttle
evasion.

## Variant equivalence

`cpu_single` is the reference implementation for deterministic tools. A
`cpu_swarm` candidate must produce the same normalized semantic result for the
same pinned input regardless of shard count, completion order, retry, or one
worker disappearing. Worker IDs, timings, and shard attempts belong in the
receipt, not the result.

Exact equality is appropriate for parsing, hashes, canonical URLs, fixed scoring
recipes, and final ordering with declared tie-breakers. Near-duplicate or ML
ranking requires a pinned algorithm/model and tolerance-aware validator. LLM
variants require schema, evidence, coverage, citation, and quality checks rather
than byte equality.

Equivalence fixtures should include empty results, provider errors, duplicate
URLs, redirect aliases, conflicting dates, common names, two people with the
same name, one event described by several outlets, prompt injection in fetched
text, cancellation, stale workers, and different shard completion orders.

## Four workflow recipes

### Topic/news research

Prepare windows -> search sources -> deterministic filter/dedupe -> judgment of
relevance -> fetch selected documents -> normalize -> synthesize and validate.
The current per-day lanes map directly to parallel Gateway branches.

### People/company prospecting

Formulate strategy -> build query matrix -> search -> deterministic prefilter ->
extract candidates -> fan out evidence collection per candidate -> score and
adjudicate -> compile ranked results. Expensive model judgment should follow
cheap source and identity checks.

### Contact enrichment

Normalize input -> fan out per contact -> build targeted queries -> collect and
score identity evidence -> adjudicate identity -> extract sourced professional
fields -> compile. Privacy/source-scope policy is part of the workflow grant,
not just prompt text.

### Event discovery

Parse intent -> build date/place/source matrix -> search -> extract candidates ->
normalize time/location -> group duplicate reports -> fan out enrichment ->
score against declared significance criteria -> compile a timeline. Deep topic
research can consume a selected event artifact without rerunning discovery.

## Pi-authoritative migration

1. Preserve the nested `list-generator` Git history and record its final source
   revision. Do not promote frozen submission copies or worker images as source.
2. Create a normal Pi checkout/package for research tools, with no dependency on
   a sibling Orchestration checkout or mutable NFS plan directory.
3. Extract pure schemas, normalization, date handling, dedupe, scoring, rendering,
   and provider-independent functions first; add unit fixtures before behavior
   changes.
4. Reuse the Harness search provider boundary and move missing source plugins
   behind reviewed adapters.
5. Publish `cpu_single` reference tools as disabled catalog candidates with
   bounded inputs, artifacts, failure classes, and receipts.
6. Add `cpu_swarm` variants through the Gateway fleet queue. Workers install an
   immutable wheel/container built from the Pi revision and reject digest drift.
7. Add LLM and GPU-script variants only to tools with stable result contracts
   and matched evaluation sets.
8. Reproduce one saved run from each legacy mode, compare evidence and output,
   then archive the old scheduler-facing plans.

The first vertical slice should be topic research over a small fixed source
fixture: one `cpu_single` result, the same result under several `cpu_swarm`
shard counts and completion orders, one bounded relevance model step, and one
validated report. Live web access comes after deterministic equivalence passes.

The first portion of that slice is now implemented in the Pi-authoritative
`research-tools` checkout: explicit time-window preparation, result
normalization, near-duplicate grouping, versioned result schemas, and an MCP
surface. Normalization has a `cpu_single` reference plus a `cpu_swarm` candidate
whose shard-count and completion-order equivalence is covered by deterministic
tests. The Harness registry records the package as a candidate surface; it is
not yet a dashboard grant.

## First live event vertical slice: AGU26

The 7 December 2026 AGU26 run exercised discovery and retrieval separately. It
also found failures that fixtures had not exposed:

- `rig_search` ignored the healthy Pi-local SearXNG service when
  `SEARXNG_URL` was absent;
- direct DuckDuckGo was not installed and its HTML endpoint presented a bot
  challenge;
- AGU returned HTTP 403 to the bounded direct reader;
- a JavaScript schedule application returned HTTP 200 with no evidence;
- the external text renderer could either recover useful official content or
  return another bot-check page;
- fetch receipts still used the retired `pi_cpu` executor name.

Version 0.4 fixes the locally owned defects. Pi-local SearXNG has an explicit
loopback default. Fetch receipts use `cpu_single`. Direct retrieval returns
structured failure classes, including `origin_blocked`, `rate_limited`, and
`render_required`. Rendered retrieval is an explicit call, validates that the
reported final host is the admitted source, and rejects CAPTCHA/security-check
content instead of treating it as evidence. A live repeat discovered five AGU
URLs through SearXNG without environment configuration. The AGU program then
correctly moved from `render_required` in direct mode to useful bounded content
in explicit rendered mode.

## Second live vertical slice: NeurIPS 2026 program to papers

The next test deliberately avoided treating a giant conference program as one
document. A broad official-program download contained 9,276 events and returned
an arbitrary alphabetical slice under a character bound. The useful plan was
instead claim-directed: search for a narrow technical theme, select ten
official poster records, then fetch each official abstract as an independent
evidence unit.

The test selected papers on low-bit scalar and power-of-two quantization,
activation quantization, reproducibility across heterogeneous GPUs, KV-cache
reconstruction/compensation/eviction/transfer, and lossless 12-bit weight
storage. All ten official NeurIPS poster pages produced bounded abstracts. This
exposed two useful rules for the eventual manager:

- broad program pages are discovery indexes, not evidence bundles to slice;
- fan-out should follow selected claims or records, with per-domain admission,
  rather than arbitrary byte or file partitions.

The run also exercised the new `fetch_pdf_text` primitive on the 23-page
NyoomFloat12 paper. It downloaded 671,764 bytes, extracted only the first four
pages and 12,000 characters, and recorded a SHA-256 digest. The OpenReview PDF
origin returned HTTP 403 while a public paper mirror succeeded, demonstrating
why source selection and failure receipts remain manager-visible. The PDF tool
does not search, rank, chunk for embeddings, or perform OCR. It is a narrow
retrieval primitive that can be dispatched after URL admission.

## Disaster Clippy as future document-preparation input

The shared Disaster Clippy checkout was fast-forwarded from upstream to
`f5c1044` (2026-10-01). Its newer `clippy-core` package is useful migration
input for a later document-preparation layer: page-aware PDF extraction,
stable chunking, manifest ingestion, local/hash/OpenAI embedding choices,
SQLite hybrid retrieval, citations, portable packs, and golden-set evaluation.
The checkout under the Orchestration path and the shared-media path is the same
NFS inode, not two independent copies.

Those capabilities should not be folded into `rig_search`. Search nominates
URLs, bounded retrieval acquires immutable source artifacts, and a separate
document-preparation tool family can turn those artifacts into page-aware
chunks and indexes. Before reuse, Clippy's app-specific types and storage
choices should be separated from the generic contracts, and every embedding or
chunking implementation should carry its algorithm/model revision in the
artifact receipt.
