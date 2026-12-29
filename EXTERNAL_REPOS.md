# External repositories

The [four-repo map](README.md#where-it-sits) explains our internal boundaries.
This page identifies outside projects used as a build base, evaluated as
references, or integrated through the gateway. Original integration review on 2026-11-15. See [current heads](#upstream-watch).

| Upstream | Relationship | Checkout / detail |
|---|---|---|
| [deepseek-ai/deepseek-harness](https://github.com/deepseek-ai/deepseek-harness) | Planned fork and build base; candidate controller under test | `~/deepseek-harness`; exact reviewed revision in [UPSTREAM.md](UPSTREAM.md). |
| [openai/codex](https://github.com/openai/codex) | Reference design for agent sessions and remote attach, not the local build base | `~/codex`; [UPSTREAM.md](UPSTREAM.md). |
| [earendil-works/pi](https://github.com/earendil-works/pi), [anomalyco/opencode](https://github.com/anomalyco/opencode), [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent), [HKUDS/nanobot](https://github.com/HKUDS/nanobot) | Candidate and design references; research checkouts, not deployed runtimes | `~/harness-references/`; revisions and limitations in [UPSTREAM.md](UPSTREAM.md). |
| [ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp), [Niko1221/Strata](https://github.com/Niko1221/Strata) | Model runtimes reached through llm-gateway; the harness consumes their advertised API and does not install them | Runtime ownership: [llm-gateway](https://github.com/bigbertharig/llm-gateway/blob/main/EXTERNAL_REPOS.md). Strata API observations: [integration note](docs/research/strata_harness_integration_2026-11-03.md). |
| [searxng/searxng](https://github.com/searxng/searxng) | Local search service consumed by `rig_search`; not the harness build base | [rig_search README](mcp_servers/rig_search/README.md). |

The existing [UPSTREAM.md](UPSTREAM.md) is the revision ledger for harness
research clones; update it when those clones move. The Strata source checkout
is tracked with the runtime owners, not as a harness fork.

## Checking for updates

The source links above are the upstream projects. A local checkout or release
pin is a snapshot, not an automatic update. For a checkout, run
`git -C PATH status --short --branch`, then `git -C PATH fetch origin` and
`git -C PATH log --oneline HEAD..origin/BRANCH` (replace PATH and BRANCH from
the table or the checkout's `git branch -r`). Review release notes and changes
before changing a deployed binary, model recipe, or benchmark baseline. Record
the new source revision and the validation receipt here when adopting it.

## Design sources and verification

[Candidate survey](docs/research/harness_candidate_survey_2026-10-26.md)
records which projects informed extensions, context, memory and edit formats.
[Compaction notes](docs/research/compaction_lessons_2026-11-30.md) preserve
the historical Pi reference. See the [search comparison](docs/research/searxng_mcp.md)
and [session and tool contracts](docs/HARNESS_FRAMEWORK.md).
Replay tool-free results, tool grants, timeout and release tests before
adopting changes. Export Gateway's catalog only after schema review.

## Upstream watch

Credit belongs to each linked project and its contributors. The table includes
design references as well as direct integrations. A head is an observation
of the default branch, independent of the revision reviewed, built or deployed.
Keep source notices and the license at the exact revision for copied work.
Track model and dataset terms separately. For design-only references, review
the relevant change before proposing local work. Never merge unrelated histories.

From this checkout run `python tools/upstream_watch.py` to compare this repository's own watch list. Use `--offline` for citation coverage and
`--refresh` to record new observations. Review the diff and record any
adoption with a pin, local changes and regression evidence before committing.
An unresolved lookup keeps the previous observation. Check moves or access
before changing its source. The UTC date is the last successful observation.

| Project and credit | Use or research topic | Observed default branch and revision | UTC date |
|---|---|---|---|
| [aaif-goose/goose](https://github.com/aaif-goose/goose) | MCP extension and provider study | [main b87aff279222](https://github.com/aaif-goose/goose/commit/b87aff279222ebf269f228651120043023c749bf) | 2026-12-14 |
| [Aider-AI/aider](https://github.com/Aider-AI/aider) | Code edit formats and repository context | [main 5dc9490bb35f](https://github.com/Aider-AI/aider/commit/5dc9490bb35f9729ef2c95d00a19ccd30c26339c) | 2026-12-14 |
| [anomalyco/opencode](https://github.com/anomalyco/opencode) | Agent session design | [dev 3bd0a5fad1d1](https://github.com/anomalyco/opencode/commit/3bd0a5fad1d1002a62a35553326043fcb19b8692) | 2026-12-14 |
| [badlogic/pi-mono](https://github.com/badlogic/pi-mono) | Historical compaction reference | [main e5f16d57a36b](https://github.com/badlogic/pi-mono/commit/e5f16d57a36b477ccdb2b3b7f835a511d65628ec) | 2026-12-14 |
| [deepseek-ai/deepseek-harness](https://github.com/deepseek-ai/deepseek-harness) | Harness design and candidate base | [master bb6cdc38265d](https://github.com/deepseek-ai/deepseek-harness/commit/bb6cdc38265d7e445b9ae6e18ff025cc918a9b87) | 2026-12-14 |
| [earendil-works/pi](https://github.com/earendil-works/pi) | Agent loop comparison | [main e5f16d57a36b](https://github.com/earendil-works/pi/commit/e5f16d57a36b477ccdb2b3b7f835a511d65628ec) | 2026-12-14 |
| [ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp) | Inference runtime, Pi source 3376eb34e022 | [master 8d406b03ce1e](https://github.com/ggml-org/llama.cpp/commit/8d406b03ce1e887e2ddee934e00960143bfc9d69) | 2026-12-14 |
| [HKUDS/nanobot](https://github.com/HKUDS/nanobot) | Small agent implementation | [main bce951ffd5c4](https://github.com/HKUDS/nanobot/commit/bce951ffd5c4f99e58bbcbdb25c948b857e03466) | 2026-12-14 |
| [ihor-sokoliuk/mcp-searxng](https://github.com/ihor-sokoliuk/mcp-searxng) | Search integration comparison | [main fbc1a28e6371](https://github.com/ihor-sokoliuk/mcp-searxng/commit/fbc1a28e637129976930ed3f33c83069316be9e6) | 2026-12-14 |
| [letta-ai/letta-code](https://github.com/letta-ai/letta-code) | Durable memory and sessions | [main eb61bfba49fe](https://github.com/letta-ai/letta-code/commit/eb61bfba49fedc4b4a5e9417ca7d33acf3b8152c) | 2026-12-14 |
| [nanocoai/nanoclaw](https://github.com/nanocoai/nanoclaw) | Execution isolation | [main eab515915d92](https://github.com/nanocoai/nanoclaw/commit/eab515915d922f7d9ae3d9d70af8bb6cdfa45e18) | 2026-12-14 |
| [Niko1221/Strata](https://github.com/Niko1221/Strata) | Runtime comparison, Pi source baf16363b440 | [main 68d642db54d4](https://github.com/Niko1221/Strata/commit/68d642db54d4e41054f74ff09d9d173dbcaa446d) | 2026-12-14 |
| [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) | Memory and long-running workers | [main 25295f77dcbf](https://github.com/NousResearch/hermes-agent/commit/25295f77dcbfb77e3951de43e5093c14041ea4bd) | 2026-12-14 |
| [openai/codex](https://github.com/openai/codex) | Cloud parent and session bridge | [main 8b7448bd1489](https://github.com/openai/codex/commit/8b7448bd1489ccff187abb4d59a35809f9fd020d) | 2026-12-14 |
| [openclaw/openclaw](https://github.com/openclaw/openclaw) | Personal agent and access design | [main c26d497252a2](https://github.com/openclaw/openclaw/commit/c26d497252a22eac2701843bf90cf83c3075ab90) | 2026-12-14 |
| [OpenHands/docs](https://github.com/OpenHands/docs) | Local model guidance | [main 6ae3b69c9d49](https://github.com/OpenHands/docs/commit/6ae3b69c9d49f1de15f28102dbcbd332aa239c68) | 2026-12-14 |
| [OpenHands/software-agent-sdk](https://github.com/OpenHands/software-agent-sdk) | Agent server design | [main 029a831d1682](https://github.com/OpenHands/software-agent-sdk/commit/029a831d16821e60ef85edc4766eefaf3375bbcd) | 2026-12-14 |
| [QwenLM/Qwen3.8](https://github.com/QwenLM/Qwen3.8) | Long-prompt tool behavior | [main 2ea10dc72582](https://github.com/QwenLM/Qwen3.8/commit/2ea10dc725823bf7c3e21ce8557cbe15245132ae) | 2026-12-14 |
| [searxng/searxng](https://github.com/searxng/searxng) | Local search, Pi source cccbc9e158b0 | [master 24d2ed53d4df](https://github.com/searxng/searxng/commit/24d2ed53d4df3d2693700beae5c2db3a610e67e3) | 2026-12-14 |
| [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall) | Desktop input and capture research, scope policy maintained in Harness | [main e2644207c196](https://github.com/walidboulanouar/freefall/commit/e2644207c196d70f737a4a4260e30a34baefe470) | 2026-12-29 |
| [zeroclaw-labs/zeroclaw](https://github.com/zeroclaw-labs/zeroclaw) | Lightweight agent design | [master e4cf0da262d5](https://github.com/zeroclaw-labs/zeroclaw/commit/e4cf0da262d5958b495ad84c0f73bf25a66f04cc) | 2026-12-14 |
