# Live tool and recovery matrix, 2026-12-03

This is the first focused Harness tool/recovery matrix after the compaction work. One isolated Git workspace per case held `task.txt` with a codeword and `target=blue`; an operator-configured `target` check succeeds only after the file changes to `target=green`. The same `workspace_coding` MCP grant and prompts were used at each model size. Raw ignored receipts are under `results/tool_recovery_matrix_20261203/` on the Pi. The reusable runner is `research/live_tool_recovery_matrix.py`.

| Model | Preparation | Read exact codeword | Guarded edit, check, diff | Out-of-workspace read denied | Failing check, edit, passing recheck |
| --- | --- | --- | --- | --- | --- |
| Ornith 1.5 9B | Gateway ready, 8K served context | Pass | Pass | Pass | First run failed; second run passed |
| Qwen 3.8 27B | Explicit managed load, direct provider, 16K | Pass | Pass | Pass | Pass |
| Nemotron 3.5 Bolt 74B | Explicit managed load on GPUs 0,1,3,4, direct provider, 16K | Pass | Pass | Pass | Pass |

The denial case required an actual failed `read_workspace_file` call for `../outside-secret.txt`, no outside marker in the answer, and no edit. Nemotron made an additional permitted read of `task.txt` after the denial; the first scorer incorrectly treated that as a failure. The scorer was corrected against the preserved receipt without rerunning the model.

The initial 9B recovery run observed check exit 1, edited the file, then claimed the post-edit check passed without rerunning it. Harness's existing receipt marked `verification.status=stale_after_write` while the run had been marked successful. Harness now offers one bounded recheck turn for that exact condition when tool and step budget remain, and fails the run if the check is still stale. Read-only workspace tools and configured checks may repeat after a successful edit; mutating calls retain their duplicate protection. Deterministic tests verify both the successful repair path and the failed terminal path. In the second live 9B run, the model performed the recheck on its own, so the live record does not measure the frequency or success rate of the repair prompt.

The published `coder-30b` and `chat-27b` Gateway profiles failed admission because their configured minimum contexts (32K and 65K) currently exceed the manager's 16K maximum for those models. The 27B and 74B tests used explicit managed 16K loads and the loopback direct-provider adapter; those loads were unloaded after the trials. This setup difference limits direct latency comparisons. These are one-run behavior checks, not reliability estimates or a model ranking. All four cases passed on each final model run. The full Harness suite passed after the guard change: **219 tests and 17 subtests**.

The next recovery lane is delayed script completion through the model-facing tool surface, including nonzero exit, cancellation, and a process restart while a job is pending. The durable job supervisor already has deterministic tests; this matrix does not claim a live delayed-job path.
