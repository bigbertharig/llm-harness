# Read-only investigations

Use `harness_core.investigate` for a bounded JSON investigation with evidence and a separate answer call. The adapter accepts arbitrary read-only tool names and stable citation IDs. A caller opts in explicitly. Installing this package leaves Gateway jobs, production prompts, provider settings and tool grants unchanged.

## Embedding

```python
from harness_core import Page, ResearchPolicy, investigate, review_evidence

result = investigate(
    question,
    policy=ResearchPolicy.for_context(selected_model, admitted_per_chat_tokens),
    ask=provider,
    execute=read_only_dispatcher,
    validate=check_answer,
    tool_instructions=tool_help,
    output_instructions=answer_schema,
)
```

- Select a policy per admitted model. The caller owns the actual model binding, sampling settings, tokenizer, context limit, deadline enforcement and cancellation. The model identifier in the receipt records the supplied policy. It does not attest server identity.
- `provider(prompt, *, final, max_tokens)` returns `(text, finish_reason, usage)`. Return `stop` for a complete JSON object. Pass only the public response text. Start fresh for each prompt and remove all tool bindings and tool instructions when `final=True`.
- `read_only_dispatcher(action, cursor, cap)` validates the action against the caller's allowed tools and uses its immutable snapshot. It returns `Page(text, ids, next_cursor)`. Use a zero initial cursor, strictly increasing integer continuation cursors and `None` for completion. Each ID must appear in the supplied text. Do not return a partial line with a citation to unseen text. Keep the result within the character cap. An argument error may raise `ValueError`. Unexpected provider or infrastructure failures propagate to the caller.
- `check_answer(answer_dict, seen_ids)` returns a list of validation errors or an empty list. Check schema, provenance, and the application's evidence rules here. Keep messages concise and safe for the model. Never include hidden reference answers.
- For each research round, the model requests a JSON `tools` array of action arrays or returns `{"done":true}`. The driver gives each selected action a first page before continuing the next page. Requests for unfinished actions resume from the last cursor. Completed actions are blocked. Repeated identical page contents do not count as progress.
- The character budget counts unique admitted page text. Allow context space for JSON escaping, instructions, recent history and the answer. The time budget ends research at callback boundaries, reserving a final call. Configure callback timeouts for an absolute deadline.

## Context-aware investigations

For sustained work, start with 65,536 positions **per chat** and pass the
actual admitted capacity. Use the same read-only callbacks as above.

```python
policy = ResearchPolicy.for_context(selected_model, admitted_per_chat_tokens)
```

Version 2 gives every model the same starting settings. At 64K, research
and final calls each allow up to 8,192 generated tokens. This allowance
scales with the admitted window up to that ceiling. An explicit done signal
can end research immediately. The model chooses which questions need more
evidence. Three consecutive rounds without new content stop repetitive
searches. Backstops are 24 research rounds, 96 page calls and one hour
of research, checked between callbacks. Provider deadlines still apply.

A round shares 19,200 characters between requests at 64K. The total
character ceiling scales with context (65,536 at 64K). The rendered prompt
and answer reserve can bind sooner. When a page would crowd out the
answer, the driver tries a smaller page at the same cursor. Retries count
against the call budget. Only admitted pages supply citations.

Prefer the shared policy. Apply a named override such as
`final_tokens=12288` only for a measured model and task combination.
Record the resolved policy and compare evidence coverage, verdicts,
citations, cutoffs and elapsed time on identical tasks. The fixed
constructor remains available to reproduce earlier trials.

The driver estimates the rendered prompt conservatively using UTF-8 bytes
for local byte-fallback models. It reserves 2,048 positions for provider
framing, the configured generation allowance and room for a repair hint.
Keep the provider's own token and context checks enabled. A page that
would crowd out the final answer stays outside the evidence and citation
set. A context stop moves to the separate tool-free answer. Oversized
assignments and blind replays fail before a provider call. Check
`stop`, per-call usage, length finishes, returned IDs and final validation
separately. The policy does not resize a model or grant new tools.

## Interpreting results

The receipt contains the research stop reason, history, evidence IDs, model calls, timings, page actions, cursor boundaries, result digests and validation errors. The final prompt includes the assignment, output contract and untrusted evidence. Prior model output and search instructions stay outside that prompt. A validation failure gets one repair by default, always with tools disabled. An exhausted repair budget returns `final=None` with explicit errors. Keep receipts private because queries and responses can include sensitive data.

For an immediate independent assessment, pass a fresh `reviewer` callback with the provider signature. For a later second model, use the same task and output instructions.

```python
other = review_evidence(
    question, receipt=result, execute=read_only_dispatcher,
    policy=ResearchPolicy(model=second_model), ask=other_provider,
    validate=check_answer, output_instructions=answer_schema,
)
```

The replay regenerates pages using the supplied read-only dispatcher, checks result hashes, IDs, continuation cursors and the final prompt digest, and asks for an independent answer. The application compares the two answers. A changed snapshot or mismatched prompt stops replay before calling the reviewer. Use trusted local receipts and the same scoped tools. Digests check consistency and do not provide authentication.
