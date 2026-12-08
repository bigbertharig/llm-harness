# rig-search

Experimental web discovery and bounded page-reading tool in the main Pi's `llm-harness/mcp_servers/rig_search`
directory. It normalizes search
hits from SearXNG, direct DuckDuckGo, Tavily, Exa, Firecrawl, and SerpApi into
one `search_web` contract. Projects retain their own query strategy, ranking,
page selection, and acceptance rules. `fetch_page` reads one selected public
HTTPS page on one CPU with public-DNS validation, pinned TLS connection,
checked redirects, a 1 MB body limit, and bounded extracted text. Its explicit
`rendering=rendered` mode sends the already-public URL to `r.jina.ai` when a
source rejects the direct reader; the response is accepted only when its final
host matches the admitted source and it does not contain a known bot-check
page. Rendered retrieval is never an automatic fallback. The old
research assistant's `scrape_pages.py` is a batch CPU task; its fetcher is not
exposed directly because it follows redirects without public-address checks.
`fetch_pdf_text` applies the same public-host and redirect admission to a
selected PDF, caps the download at 25 MB, verifies the PDF signature, and uses
Poppler to extract at most the requested pages and characters. Its receipt
includes the source byte count, SHA-256 digest, reported page count, extracted
page bound, and `cpu_single` executor identity. Scanned/image-only PDFs are
rejected for now rather than silently invoking OCR; OCR and richer document
preparation belong in a later, explicitly bounded processing layer.
The Orange Pi workers are reachable again, but dispatch from this MCP is not wired yet.
The core uses the Python standard
library; the direct DuckDuckGo adapter optionally uses `ddgs`.

Start with [Search: evidence and lessons](docs/SEARCH_OVERVIEW.md) for the
cross-provider results, old research-assistant findings, and next evaluation
steps. The dated documents in `docs/` keep the detailed trial evidence.

Entry points:

- `mcp_server.py`: stdio MCP server for the harness and research shoulder.
- `search.py`: one JSON search response for scripts and jobs.
- `ingest.py`: normalize URLs supplied by a model's native web search.

Installed commands are `rig-search`, `rig-search-mcp`, and `rig-search-ingest`.

## Search routing

The default order is `searxng,duckduckgo,tavily,exa,firecrawl,serpapi`. In the default
`fallback` mode, every query starts with the first provider in that list.
Set `RIG_SEARCH_ROUTING_MODE=rotate` to start successive queries at the next
provider; the position persists in local state. If a provider returns
fewer than `min_results` distinct URLs (default: 3, bounded by `max_results`),
the router tries the next provider and merges new URLs. It also falls through
on an error, HTTP 429, empty response, disabled budget, or provider cooldown.
It stops once the result target is met. The response records every attempt and
labels each hit with its provider. Result counts are discovery yield, not a
relevance or factual accuracy score.

To call one provider explicitly, pass `provider` as `searxng`,
`duckduckgo`, `tavily`, `exa`, `firecrawl`, or `serpapi` to the MCP
`search_web` tool. `auto` (or
omitting the field) uses normal routing. An explicit provider must appear in
`RIG_SEARCH_PROVIDERS`; it makes at most one upstream request and never falls
back. The same choice is available from `search.py --provider exa "query"`.
Each paid provider still needs its key, positive cap, and shared state budget.
DuckDuckGo needs no key; install the optional `ddgs` dependency with
`pip install '.[duckduckgo]'` or use the Pi's existing `ddgs` installation.
The adapter forces the library's `duckduckgo` backend. It does not inherit the
older helper's hidden Bing fallback. Rate-limit and CAPTCHA errors trigger
the router's shared cooldown. SearXNG's own DuckDuckGo engine remains disabled
on this Pi, independently of this direct helper.

Set `RIG_SEARCH_PROVIDERS` to a comma-separated subset in preferred order.
For example, `searxng,tavily,exa` uses only those three. When only
SearXNG is configured, no state database is needed and its previous behavior
is preserved.

The Pi-local SearXNG endpoint defaults explicitly to
`http://127.0.0.1:8888`. Set `SEARXNG_URL` or pass `--endpoint` when the MCP
process runs on another host. A missing remote configuration must not make a
working Pi-local provider appear unconfigured.

The optional provider environment variables are:

| Provider | API key variable | Monthly request cap variable |
| --- | --- | --- |
| Tavily | `TAVILY_API_KEY` | `RIG_SEARCH_MONTHLY_CAP_TAVILY` |
| Exa | `EXA_API_KEY` | `RIG_SEARCH_MONTHLY_CAP_EXA` |
| Firecrawl | `FIRECRAWL_API_KEY` | `RIG_SEARCH_MONTHLY_CAP_FIRECRAWL` |
| SerpApi | `SERPAPI_API_KEY` | `RIG_SEARCH_MONTHLY_CAP_SERPAPI` |

Each paid provider needs both a key and a positive cap. Every paid cap
defaults to 0. Set conservative caps based on the account's current allowance
and usage elsewhere. The cap counts attempted requests by this tool, including
uncertain network failures; it is not an account-wide billing limit. Exa and
Firecrawl bill in credits rather than one universal request unit, so their
request caps cannot guarantee staying inside a credit allowance. Set account
spend limits where available and check current vendor terms before enabling.
SearXNG and direct DuckDuckGo have no monthly request cap here, though their
upstream services can throttle. DuckDuckGo rate-limit signals use the shared
cooldown state.

`RIG_SEARCH_STATE` selects the SQLite state file. With optional providers
configured, it defaults to `~/.local/state/rig-search/state.sqlite3`. Put it on
the Pi's local disk and point every Pi search process at that same file. It
stores UTC monthly counters, the rotation position, and temporary cooldowns.
Do not use separate state files for clients sharing one API account. The
router does not access vendor account quota endpoints.

Example:

```sh
export SEARXNG_URL=http://127.0.0.1:8888
export RIG_SEARCH_PROVIDERS=searxng,tavily,exa
export RIG_SEARCH_ROUTING_MODE=fallback
export RIG_SEARCH_STATE=/path/to/rig-search-state.sqlite3
export TAVILY_API_KEY=...              # load from a local secret manager
export RIG_SEARCH_MONTHLY_CAP_TAVILY=100
export EXA_API_KEY=...
export RIG_SEARCH_MONTHLY_CAP_EXA=25
python3 search.py "research topic" --max-results 5 --min-results 3
python3 mcp_server.py
```

For an MCP child process that does not inherit the shell environment, launch
`python3 mcp_server.py --env-file <harness-checkout>/.env`. The server
reads literal key/value entries without executing shell code. The optional
`--providers searxng` narrows that process for a staged comparison; it does
not remove keys from the private file. The harness comparison runner selects
this package with `--backend rig_search` and defaults to SearXNG-only for
that lane. Set `RIG_SEARCH_COMPARE_PROVIDERS` to test another enabled subset.
This keeps paid calls out of the default harness gate.

The CLI exits nonzero if every available provider fails and yields no URLs.
The MCP tool accepts a 3–300 character query, `max_results` 1–10, and optional
`min_results` 1–`max_results`. Each result has a normalized URL, title,
snippet, provider, and optional date. Top-level fields include distinct URLs,
counts, attempts, latency, degradation, rate limit, and upstream status where
available. The MCP server accepts an optional JSONL receipt path as its first
argument and `--endpoint URL` after that. Receipts contain query arguments,
URLs, and safe provider status; they contain no API keys or raw request URLs.
SerpApi requires its key in the HTTPS request URL, so avoid request tracing or
proxy logs that record the full URL.

The research shoulder can set `RESEARCH_SEARCH_BACKEND=searxng_mcp` and point
`RESEARCH_SEARXNG_MCP_SERVER` at this repo's `mcp_server.py`. That existing
adapter consumes the same result shape. Its local fixture test passes with the
router. The backend variable keeps its historical name for now.

## Model search and CPU page work

If a cloud model performs initial discovery with its own web search, export
its candidate hits as JSON and pass them through `ingest.py`:

```json
{"query":"research topic","source":"model_web_search","results":[{"url":"https://example.org/a","title":"A","snippet":"Candidate"}]}
```

```sh
python3 ingest.py candidates.json
```

This route is an explicit import, not an automatic API fallback. Imported hits
carry `verification_status: unfetched`. The model or an arm chooses URLs; a
separate page worker then fetches and extracts them before the model relies on
details absent from snippets. This keeps model-native discovery and the
reusable URL-fetch boundary separate.

Run SearXNG discovery near the Pi instance, which currently listens on Pi
loopback. CPU workers should receive selected URLs for fetch and extraction.
Seven workers were healthy at the last check, but current dispatch has no
worker affinity and Pi brain tasks run synchronously. This repo does not yet
dispatch page work. The research shoulder's `lib.web_common.fetch_page_text`
is an existing extraction path to generalize. A future shared page receipt
should carry source query/hit ID, URL, fetched time, status, content hash, and
text length. Per-domain pacing belongs at the coordinator.

Direct page and PDF fetch failures return structured `failure_class`, `http_status`, and
`retryable` fields so the manager can distinguish a permanent 404, origin bot
blocking, rate limiting, a JavaScript-only application shell that needs the
explicit renderer, and transient upstream failure. The executor identity
is `cpu_single`; placement on the Pi or another worker belongs in the receipt,
not the logical execution variant.

## Status and tests

This is the dashboard's active search MCP. The earlier standalone SearXNG and
DuckDuckGo MCP adapters were retired; provider comparisons remain in this package. The original five providers
were compared live on four matched queries from the main Pi. Direct DuckDuckGo
was added afterward as a sixth option and needs a matched quality replay.
Its first live Pi probe returned no DDG hits, and the DDG HTML endpoint
returned HTTP 202 without results; use fallback until a later live check
confirms availability.
The small original trial
suggests an intent-aware order, but the router still uses fixed fallback or
rotation. Account usage elsewhere and future API changes require separate
checks.

Run `python -m unittest discover -s tests -v` for the deterministic contracts.
For a bounded SearXNG replay, see
[`docs/PROSPECT_REPLAY_2026-11-13.md`](docs/PROSPECT_REPLAY_2026-11-13.md).
That replay compares preserved old queries and is an observation, not a
relevance verdict.

The matched four-case, under-5%-of-free-tier provider trial is recorded in
[`docs/PROVIDER_COMPARISON_2026-11-13.md`](docs/PROVIDER_COMPARISON_2026-11-13.md).
The staged harness switch and old-tool comparison are in
[`docs/REPLACEMENT_READINESS_2026-11-13.md`](docs/REPLACEMENT_READINESS_2026-11-13.md).
