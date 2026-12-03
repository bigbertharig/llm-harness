# Live delayed jobs and restart recovery, 2026-12-03

Harness now offers `run_workspace_job` only when an operator supplies named jobs. The model chooses a configured name; it cannot supply an executable or arguments. Harness supervises the job in a separate process, records bounded progress and logs, and returns one terminal receipt through the ordinary tool evidence path. A terminal nonzero exit closes the tool phase and asks the model to report the failure rather than retrying the job.

## Evidence

| Model and served context | Delayed success | Exit 7 | Model report |
| --- | --- | --- | --- |
| Ornith 9B, 8K | Pass | Pass after guardrail fix | Marker and actual status/exit |
| Qwen3.8 27B, 16K | Pass | Pass | Marker and actual status/exit |
| Nemotron 74B, 16K | Pass | Pass | Marker and actual status/exit |

Each final run had one `job.started` and one `tool.result_delivered` event, with one model-facing job call. The first 9B nonzero run repeated the completed tool call and failed its run. The terminal-failure guardrail stopped that repeat; the later 9B run passed. The second 9B run reported the failure correctly, but the first scoring rule also rejected the phrase ?rather than any success marker?; the scoring rule was narrowed to reject an actual claim that the job succeeded. All receipts, including failed runs, remain under ignored `results/live_delayed_*_20261203/` directories. These are single live trials per final case, not reliability estimates.

The deterministic caller-restart test kills the Harness caller after `job.started` while its detached worker continues. The worker writes one terminal receipt; `RunRecorder.resume` then delivers it once, and a second delivery returns no result. A separate detached-worker test cancels an active job through its cancel file. Existing supervisor tests also cover timeout and log bounds. After the continuation work, the full suite passed 225 tests and 17 subtests. The final checkpoint is saved before the run terminal event, so a crash at that boundary can finish from the saved answer without another model call.

## Operation and remaining boundary

Use `project_agent.py --tool-profile workspace_coding --workspace-root PATH --jobs-file PATH` with a private operator JSON such as `{"trial":{"argv":["/absolute/python","/absolute/approved_script.py"],"timeout_s":30}}`. The file is an operator grant, never model input. The job worker stores its private configuration beside the journal with mode 0600. The model receives only bounded terminal evidence; the full log remains in the receipt directory.

After a caller restart, `tools/reconcile_delayed_job.py --journal-root PATH --run-id ID --job-id ID` remains available for manual inspection and exactly-once delivery. RunAPI now also recognizes a private continuation checkpoint for the delayed job. On `resume`, it waits for the existing worker's terminal receipt, delivers that result once, then makes one final model call with tools disabled. The resumed run retains its original ID. A live Ornith 9B run was killed after `job.started`; its restarted RunAPI completed with marker `LIVE_RESTART_ATLAS_83`, one job start, one delivery, and one successful run terminal event. A deterministic restart case also forces the resumed model call to fail once, then retries the recovery without redispatching the job. Another case proves that a checkpoint with no `job.started` cannot be resumed. Its ignored evidence is `results/live_delayed_restart_ornith_20261203/summary.json`.

Recovery requires the same configured route/model to be ready. If the route is unavailable, RunAPI leaves the run in `reconciliation_required` for a later retry. It never redispatches the job. If the caller dies in the narrow gap after saving the continuation but before the detached worker starts, there is no proven job attempt; recovery refuses to invent or resubmit one. Recovery intentionally closes the tool phase and asks the model for a final answer; multi-tool continuation after the restart is still a separate design task.
