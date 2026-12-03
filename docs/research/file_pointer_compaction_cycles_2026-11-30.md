# File pointers after repeated compaction

The live runner `research/file_pointer_compaction_cycles.py` tests whether a continuing Harness chat can recover the right external file after three model-generated compactions. It seeds two actual workspace-read receipts: `docs/alpha.md` is the Project Atlas owner source and `docs/beta.md` is a deployment procedure. Routine synthetic turns fill the conversation; each cycle uses the ready local model to generate and commit a real compaction summary. The model must then choose the owner source. The runner changes its owner from Mara to Nila and verifies that Harness refreshes the file by hash before the model answers.

Run with `--route`, `--model`, and a unique `--run-id`; the selected route must already be ready. The default 8,192-token context is a **simulated compaction trigger**; the live inference route retains its actual served context. The seed and filler receipts are deterministic, while the three summaries, file choice, and final answer are live model outputs. Each receipt is preserved under `results/file_pointer_cycles/<run-id>/receipt.json` on the Pi.

| Model | Before index evidence | With durable index evidence |
| --- | --- | --- |
| Gemma 4 E4B | 3 cycles; correct file; fresh Nila | 3 cycles; correct file; fresh Nila |
| Qwen 3.6 27B | 3 cycles; correct file; fresh Nila | 3 cycles; correct file; fresh Nila |
| GPT-OSS 20B | 3 cycles; chose `log.txt`; explicit path still refreshed to Nila | 3 cycles; correct file; fresh Nila |

The GPT-OSS failure was informative: its second summary collapsed to `ACK`, and its third claimed no relevant files. The durable ledger still held both paths, but the model had no index to consult. Harness now supplies a bounded navigation index from that ledger as untrusted evidence on continuations with a workspace-read grant. It carries paths and the user reference that established each file's role; it does not carry file contents. Explicit file references still trigger a fresh bounded read. The `agent_runtime` suite passed with 126 tests and 5 subtests after this change.

This is one run per model and a short two-file task. It verifies the pointer-and-reread path, not long-file retrieval, stochastic reliability, or native-window compaction timing.

## Native-window repeated series

The runner now supports `--context-mode native` and records each model's actual summary prompt-token usage, elapsed time, progress, and terminal status. The test creates synthetic filler turns but uses the real model to generate each compaction summary, select the owner file, and answer after a changed-file reread. A calibrated `--filler-target-ratio 1.6` pushed the actual summary prompt to about 79 to 82% of each served context. The normal byte-based Harness estimator would trigger earlier; this calibration is a test input, not a production-policy change.

| Model and route | Served context | Independent runs | Near-window cycles | Actual prompt tokens per near-window cycle | File choice and fresh answer |
| --- | ---: | ---: | ---: | ---: | --- |
| Gemma 4 E4B, Gateway ready | 131,072 | 3 near-window, plus 1 lower-load pilot | 6 | 104,360 to 104,540 | 3/3 near-window runs passed |
| Qwen 3.8 27B, Gateway ready | 226,048 | 2 near-window, plus 1 lower-load pilot | 3 | 179,125 to 179,331 | 2/2 near-window runs passed |
| Nemotron 3.5 Bolt 74B, direct provider | 16,384 | 2 near-window, plus 1 pilot | 5 | 13,357 to 13,558 | 2/2 near-window runs passed |

All ten completed native-context runs, including the three pilots, selected `docs/alpha.md` and answered Nila after its hash changed. The ignored raw receipts are in `results/file_pointer_cycles/` on the Pi, under run IDs beginning `gemma-e4b-native-`, `qwen38-27b-native-`, and `nemotron74b-native-`.

Summary quality differed sharply on this repetitive fixture. Four of Gemma's six near-window summaries and two of Qwen's three near-window summaries collapsed to a one-word `ACK`; none of Nemotron's five did. The file ledger carried the role across those collapses. Other conversation facts or objectives without durable external pointers remain vulnerable. This is one fixed task with synthetic filler, so the counts are not a general model ranking.

Nemotron's current managed loading-stage limit is 16K. The default `harness-74b` load selected GPUs 0,1,2,3 and failed CUDA allocation on GPU2; the failed lease cleaned up. An explicit managed load on the recorded GPUs 0,1,3,4 passed fit and loaded. The dynamic profile was not advertised in the Gateway ready roster, so the Nemotron tests used Harness's supported direct-provider adapter through a temporary Pi-loopback SSH forward. The forward was closed and Gemma E4B restored afterward. Raising Nemotron's supported context needs separate hardware-fit and depth validation; the older 227K capacity note is not a current approved loading stage.

Two concrete Harness follow-ups emerge from the evidence: validate that a compaction summary preserves task state instead of accepting `ACK`, and count tokens with the ready route's tokenizer before deciding when to compact. The file-pointer behavior tested here passes even when the prose summary collapses.

The `ACK` failure now has an abort guard, and a focused tokenizer-informed coding/restart continuation passed on 2026-12-03. See [the coding compaction restart result](coding_compaction_restart_2026-12-03.md). The guard does not semantically certify a plausible summary, and the route tokenizer still needs chat-template framing headroom.
