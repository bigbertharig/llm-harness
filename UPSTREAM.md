# Upstream

Reference clones on the Pi, outside this repo. Not forked yet; record the fork commit here when it
happens, and every change pulled in since.

| Project | License | Clone | Commit | Date |
|---|---|---|---|---|
| deepseek-ai/deepseek-harness | MIT | `~/deepseek-harness` | `687f282e86` | 2026-10-17 |
| openai/codex | Apache-2.0 | `~/codex` (partial clone, `--filter=blob:none`) | `7389eebf45` | 2026-10-20 |
| earendil-works/pi | MIT | `~/harness-references/pi` (shallow partial clone) | `6c384aa30f61` | 2026-10-26 |
| anomalyco/opencode | MIT | `~/harness-references/opencode` (shallow partial clone) | `f97f82c96f6e` | 2026-10-26 |
| NousResearch/hermes-agent | MIT | `~/harness-references/hermes-agent` (shallow partial clone) | `e5f2b15300a3` | 2026-10-26 |
| HKUDS/nanobot | MIT | `~/harness-references/nanobot` (shallow partial clone) | `23c4acc21609` | 2026-10-26 |

The research summary reviewed DeepSeek Harness at its 2026-09-29 commit and Codex at its 2026-09-30
commit; the deep dive (2026-08-14) used `47f943859b` (2026-08-13). Check findings against the
current clones before relying on them.

Licensing when code is copied: keep DeepSeek's MIT notice; keep Codex's Apache-2.0 license text and
NOTICE on anything taken from it, and mark changed files.

The four 2026-10-26 checkouts are research references, not installed or run. They were downloaded
as shallow partial clones on a networked workstation and copied to the Pi because the Pi could not
reach GitHub over HTTPS during this session. Current working-tree files are present; older history
and some unneeded blobs are not. Record a new commit here if any reference is refreshed.

## Review before refreshing

The six reference checkout revisions above were confirmed on the Pi on
2026-12-13. [Upstream heads](EXTERNAL_REPOS.md#upstream-watch) record the
independent GitHub observations. The Pi search source checkout in
`~/services/searxng-src` was at cccbc9e158b0.

Inspect a clean checkout, verify its origin and fetch the relevant branch
without moving the reviewed revision. Review source, notices and behavior in
a separate worktree. Shallow clones may need more history. Preserve the
old pin and append the new revision, rationale, local adaptations and test
receipt when a change is adopted.

## Freefall desktop provider

The separate [Freefall repository](https://github.com/walidboulanouar/freefall) is an MIT-licensed runtime dependency for the optional [Harness window service](docs/WINDOW_TOOLS.md). The reviewed commit is `a85dec96ac00fbbd59b36a1f308a3b57c9a1c16a` (package 0.3.1). Harness owns the source fingerprint, target policy, Windows and X11 adapters, service and tool schemas. Update the external checkout separately and review changes before repinning. Keep deployment paths and secrets out of Git.

Run `python tools/upstream_watch.py` from Harness to compare the [local watch list](EXTERNAL_REPOS.md#upstream-watch) with public branch heads. Review the [Freefall changes since the pin](https://github.com/walidboulanouar/freefall/compare/a85dec96ac00fbbd59b36a1f308a3b57c9a1c16a...main) separately. The optional `--refresh` records observations only. Multi-window frame routing, screen capture bounds and input grants live in Harness and survive an upstream package replacement.
