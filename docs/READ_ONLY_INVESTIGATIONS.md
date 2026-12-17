# Read-only investigations

Use `harness_core.investigate` for a bounded JSON investigation with evidence and a separate answer call. The adapter accepts arbitrary read-only tool names and stable citation IDs. A caller opts in explicitly. Installing this package leaves Gateway jobs, production prompts, provider settings and tool grants unchanged.

## Embedding

```python
from harness_core import Page, ResearchPolicy, investigate, review_evidence

result = investigate(
    question,
    policy=ResearchPolicy(model=selected_model, rounds=5, max_calls=24,
                          max_pages=2, page_chars=1400, evidence_chars=18000,
                          max_tokens=2048, final_tokens=2048),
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
policy = ResearchPolicy.for_context(selected_model, admitted_per_chat_tokens,
                                    round_chars=19200, final_tokens=2048)
```

At 64K the default allows 19,200 new characters per round and 49,152
across the investigation. The remaining round allowance is shared among
pending actions before continuations. A smaller window lowers both caps.
Record these character counts separately from provider token usage.
The original constructor retains fixed-page behavior for existing trials.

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
