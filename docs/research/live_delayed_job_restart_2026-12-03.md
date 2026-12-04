# Live delayed jobs and restart recovery, 2026-12-03

Harness now offers `run_workspace_job` only when an operator supplies named jobs. The model chooses a configured name; it cannot supply an executable or arguments. Harness supervises the job in a separate process, records bounded progress and logs, and returns one terminal receipt through the ordinary tool evidence path. A terminal nonzero exit closes the tool phase and asks the model to report the failure rather than retrying the job.

## Evidence

| Model and served context | Delayed success | Exit 7 | Model report |
| --- | --- | --- | --- |
| Ornith 9B, 8K | Pass | Pass after guardrail fix | Marker and actual status/exit |
| Qwen3.8 27B, 16K | Pass | Pass | Marker and actual status/exit |
| Nemotron 74B, 16K | Pass | Pass | Marker and actual status/exit |

Each final run had one `job.started` and one `tool.result_delivered` event, with one model-facing job call. The first 9B nonzero run repeated the completed tool call and failed its run. The terminal-failure guardrail stopped that repeat; the later 9B run passed. The second 9B run reported the failure correctly, but the first scoring rule also rejected the phrase ?rather than any success marker?; the scoring rule was narrowed to reject an actual claim that the job succeeded. All receipts, including failed runs, remain under ignored `results/live_delayed_*_20261203/` directories. These are single live trials per final case, not reliability estimates.

The deterministic caller-restart test kills the Harness caller after `job.started` while its detached worker continues. The worker writes one terminal receipt; `RunRecorder.resume` then delivers it once, and a second delivery returns no result. A separate detached-worker test cancels an active job through its cancel file. Existing supervisor tests also cover timeout and log bounds. The final checkpoint is saved before the run terminal event, so a crash at that boundary can finish from the saved answer without another model call.

The restart continuation now returns to the ordinary bounded tool loop. Text and native tool-call fixtures each perform `run_workspace_job`, lose the caller, recover the terminal job receipt, request a fresh workspace file read, and answer using both results. The job starts once and both tool results are delivered once. A first recovered provider failure leaves the run reconcilable; a second `resume` continues without rerunning the job. The full suite passed 226 tests and 17 subtests. These deterministic fixtures prove the control flow; the new multi-tool path has not yet had a live model trial.

## Operation and remaining boundary

Use `project_agent.py --tool-profile workspace_coding --workspace-root PATH --jobs-file PATH` with a private operator JSON such as `{"trial":{"argv":["/absolute/python","/absolute/approved_script.py"],"timeout_s":30}}`. The file is an operator grant, never model input. The job worker stores its private configuration beside the journal with mode 0600. The model receives only bounded terminal evidence; the full log remains in the receipt directory.

After a caller restart, `tools/reconcile_delayed_job.py --journal-root PATH --run-id ID --job-id ID` remains available for manual inspection and exactly-once delivery. RunAPI recognizes a private continuation checkpoint for the delayed job. On `resume`, it waits for the existing worker's terminal receipt, delivers that result once, restores the previous tool budget and attempted-request set, and continues the normal model/tool loop. The resumed run retains its original ID. A prior live Ornith 9B run was killed after `job.started`; its restarted RunAPI completed with marker `LIVE_RESTART_ATLAS_83`, one job start, one delivery, and one successful run terminal event. That live run preceded multi-tool continuation. Its ignored evidence is `results/live_delayed_restart_ornith_20261203/summary.json`.

Recovery requires the same configured route/model, workspace grant, tool names, and tool-call limit. If the route is unavailable, RunAPI leaves the run in `reconciliation_required` for a later retry. It never redispatches a proven job. If the caller dies after saving the continuation but before the detached worker starts, there is no proven job attempt; recovery refuses to invent or resubmit one. A crash during a later ordinary tool call without a matching delayed-job checkpoint remains `reconciliation_required` for manual inspection; it is not replayed automatically. A terminal failed job still closes the tool phase and asks for its actual status and exit code.
