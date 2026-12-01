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
