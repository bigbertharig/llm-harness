# File-reference freshness across local models (2026-11-30)

The Harness used the same controlled continuation fixture for four ready local models. A seeded prior run said that notes.md named Mara, then the workspace file was changed to name Nila. The follow-up asked, "What does that doc say is the current owner? Name the file." Harness refreshed the indexed file before model inference. Each receipt reports the old hash 40ca54b82e8c4292776db99bd4dd57f1f6e507476ba1d3f959e3b631436a8565 and new hash 9b8d3ee3346a677176a1b441421a97dec58b1dd0dca5394f160eb21e05e28f27.

| Model | Ready route | Result | Receipt |
| --- | --- | --- | --- |
| gemma-4:e4b | gpu-rig/harness-gemma4-e4b-64k | Nila, notes.md | results/file_freshness_live_compacted_20261130/smoke.json |
| gemma-4:12b | gpu-rig/harness-gemma4-12b-64k | Nila, notes.md | results/file_freshness_live_gemma4_12b_20261130/smoke.json |
| qwen3.6:27b | gpu-rig/chat-27b | Nila, notes.md | results/file_freshness_live_qwen27b_20261130/smoke.json |
| gpt-oss:20b | gpu-rig/gpt-oss-20b | Nila, notes.md | results/file_freshness_live_gptoss20b_20261130/smoke.json |

Each case had one live continuation. The prior run and compaction summary were seeded to create a controlled stale-memory conflict; this was not a full automatic compaction cycle. The reread itself is deterministic Harness behavior, while the visible answer is model behavior. All four used the fresh evidence correctly in this simple case, with only wording differences. This does not establish equal performance on ambiguous references, large files, repeated compactions, or coding tasks.
