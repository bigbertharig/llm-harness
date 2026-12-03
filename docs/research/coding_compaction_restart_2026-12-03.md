# Coding continuation through compaction and restart, 2026-12-03

Harness now rejects degenerate compaction summaries, including one-word `ACK`, before committing the checkpoint. It aborts the run and preserves the original durable turns when the summary is incomplete, nonshrinking, or too thin to carry task state. This is a deterministic guard against obvious collapse, not a proof that every relevant fact appears in a plausible summary.

For ready Gateway routes that advertise `tokenizer_path`, Harness uses the route's `/tokenize` endpoint when deciding whether the conversation needs compaction and whether the rebuilt prompt fits. The endpoint counts flattened role-labeled content; Harness adds per-message chat-frame headroom and reserves output tokens. This is tokenizer-informed accounting, not an exact chat-template count. Routes without a tokenizer continue to use the conservative UTF-8 estimate. A failed advertised tokenizer call fails the run rather than silently changing accounting methods.

## Live coding gate

`research/live_coding_compaction_restart.py` was run as two separate Python processes against the externally prepared `gpu-rig/gpt-oss-20b` Gateway route. The served route had 131,072 context tokens and advertised `/tokenize`. Harness's local trigger was set to 4,096 for this focused continuation test; the provider's actual context was unchanged. The first process made a real `read_workspace_file` call against an isolated Git workspace containing `task.txt` with `target=blue`, then stored seven deterministic filler exchanges in the durable RunAPI chain. The second process reopened the same RunAPI state, generated and committed a live compaction summary, refreshed `task.txt` by its file reference, and made real `replace_workspace_text` and `read_workspace_file` calls. The final file contained `target=green`, and the run succeeded.

The committed summary retained the pending target change and the old value. The durable receipt is under `results/live_coding_compaction_20261203/` on the Pi (`seed_receipt.json`, `continuation_receipt.json`, `result.json`, and RunAPI journals). The fixture workspace and results are ignored by Git. This tests the tool-result and restart mechanism at an induced compaction boundary, not a coding task at the route's full 131K window or stochastic reliability.

The full Harness pytest suite passed after the change: **217 tests and 17 subtests**. The next Harness lane is delayed tools, failures, denials, cancellation, and pending-job restart behavior.
