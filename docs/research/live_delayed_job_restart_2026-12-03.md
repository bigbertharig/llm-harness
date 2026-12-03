# Live delayed jobs and restart recovery, 2026-12-03

Harness now offers `run_workspace_job` only when an operator supplies named jobs. The model chooses a configured name; it cannot supply an executable or arguments. Harness supervises the job in a separate process, records bounded progress and logs, and returns one terminal receipt through the ordinary tool evidence path. A terminal nonzero exit closes the tool phase and asks the model to report the failure rather than retrying the job.

## Evidence

| Model and served context | Delayed success | Exit 7 | Model report |
| --- | --- | --- | --- |
| Ornith 9B, 8K | Pass | Pass after guardrail fix | Marker and actual status/exit |
| Qwen3.8 27B, 16K | Pass | Pass | Marker and actual status/exit |
| Nemotron 74B, 16K | Pass | Pass | Marker and actual status/exit |

Each final run had one `job.started` and one `tool.result_delivered` event, with one model-facing job call. The first 9B nonzero run repeated the completed tool call and failed its run. The terminal-failure guardrail stopped that repeat; the later 9B run passed. The second 9B run reported the failure correctly, but the first scoring rule also rejected the phrase ?rather than any success marker?; the scoring rule was narrowed to reject an actual claim that the job succeeded. All receipts, including failed runs, remain under ignored `results/live_delayed_*_20261203/` directories. These are single live trials per final case, not reliability estimates.

The deterministic caller-restart test kills the Harness caller after `job.started` while its detached worker continues. The worker writes one terminal receipt; `RunRecorder.resume` then delivers it once, and a second delivery returns no result. A separate detached-worker test cancels an active job through its cancel file. Existing supervisor tests also cover timeout and log bounds. The complete test suite passed: 222 tests and 17 subtests.

## Operation and remaining boundary

Use `project_agent.py --tool-profile workspace_coding --workspace-root PATH --jobs-file PATH` with a private operator JSON such as `{"trial":{"argv":["/absolute/python","/absolute/approved_script.py"],"timeout_s":30}}`. The file is an operator grant, never model input. The job worker stores its private configuration beside the journal with mode 0600. The model receives only bounded terminal evidence; the full log remains in the receipt directory.

After a caller restart, `tools/reconcile_delayed_job.py --journal-root PATH --run-id ID --job-id ID` reports `pending` without replaying an active job, or advances a terminal receipt through commit, persistence, and delivery exactly once. A caller restart does **not yet resume the interrupted model turn automatically**. If a caller dies in the narrow gap after writing the worker configuration but before starting the worker, the job remains uncertain and requires operator reconciliation; it must not be resubmitted blindly. RunAPI still marks interrupted dispatch for reconciliation; a service-level continuation must rebuild the model messages from durable state after the terminal receipt. Do not claim that a restarted conversation has received the result until that continuation is implemented and tested.
