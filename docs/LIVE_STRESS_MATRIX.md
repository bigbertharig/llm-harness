# Live Harness stress matrix

Run on the Pi after reviewing the current dashboard model list:

    .venv/bin/python tools/run_test_suite.py live_stress_contract test_infrastructure
    .venv/bin/python tools/live_stress_matrix.py --cycles 5 --out-dir results/live_stress_YYYYMMDD

The matrix uses the four ordinary local dashboard profiles by default. Shared-KV
profiles use the separate Gateway conversation lane because their completion route
consumes the newest turn from live KV state rather than replaying prior messages. It prepares
one model at a time through Gateway, verifies the ready roster, runs five cases,
then restores Gemma E4B. The runner never loads a cold route by inference.
A completed case has a JSON receipt. The manifest is updated after each case
and is safe to inspect while the campaign runs. Repeating the same command skips
completed cases. Requests and model responses stay in the ignored results
directory. If a process exits unexpectedly, rerun the command to finish
uncompleted cases; each attempt has a distinct journal ID.

Cases per model:

- control: corrected owner/code recall with no compaction.
- churn: three fresh, contradictory single-task agents in separate Harness
  processes and journals.
- tool: one bounded workspace-read call against an isolated fixture.
- conversation: blind corrected-fact retention across the requested number
  of compactions using the main-chat policy.
- agent: the same retention fixture under the later-triggering agent policy.

Each compaction cycle saves the request, launches a fresh Harness process, and
persists the complete receipt and journal. The next cycle reconstructs context
from the committed summary and retained turns. Intermediate cycles only request
an acknowledgement; they do not quiz or refresh the facts. The final cycle asks
for the current owner and code and rejects the obsolete owner. Mechanical
transaction success and answer quality are separate verdicts.

The long prior turns are deterministic synthetic history. The client-side
trigger uses Harness's conservative UTF-8 cost estimator against the ready
route's advertised context. This is a compaction-policy and cold-process
continuity test, not proof of actual tokenizer-boundary pressure or a production
conversation's full fidelity. The saved summary and Gateway token usage permit
later diagnosis. Genuine 250K token-boundary endurance remains the separate
campaign described in COMPLETE_READING_AND_COMPACTION_TESTS.md.

For each model, compare its control with both compaction policies before
attributing a failed recall to compaction. Failed runs remain in the matrix;
do not silently remove a model or alter its fixture after seeing the result.

## Shared-KV lane

The ordinary Harness completion route intentionally consumes only the newest
turn from a live shared-KV chat. Passing synthetic prior messages there is not
a valid continuity test. For Qwen 35B and Nemotron, run the Gateway conversation
lane on the Pi:

    .venv/bin/python tools/live_shared_chat_stress.py --cycles 3 --out-dir results/shared_chat_YYYYMMDD

It explicitly unloads the previous profile, starts Qwen 35B with a 16K main
chat and Nemotron with its required full 262K main chat, creates a saved Gateway
test conversation, seeds corrected facts,
and sends routine filler until the requested in-place resets are observed by decreases
in occupied tokens. Only then does it ask the owner/code question. It checks
that the service instance and reservation remain stable, saves each turn's
token observations, and restores Gemma E4B at the end. This is a distinct
integration lane; compare its results within each model, not as a direct
score against the synthetic-history Harness lane.

Nemotron defaults to one full-context compaction; Qwen defaults to three.
Use --nemo-cycles only when a longer full-context endurance run is intended.
