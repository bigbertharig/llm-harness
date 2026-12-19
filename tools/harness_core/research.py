"""Bounded read-only investigation driver for JSON-capable model adapters.

The embedding application owns the read-only tool allowlist, page cursors, model
route, answer schema and domain checks. No repository-specific policy lives here.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
import math
import time
from typing import Callable

from .provenance import admit_evidence, render_evidence
from .terminal import TRUNCATED_FINISH_REASONS, decide_terminal


@dataclass(frozen=True)
class ResearchPolicy:
    model: str
    rounds: int = 5
    batch_size: int = 3
    page_chars: int = 1400
    max_pages: int = 2
    max_calls: int = 24
    evidence_chars: int = 18000
    max_tokens: int = 2048
    final_tokens: int = 2048
    repair_attempts: int = 1
    stall_rounds: int = 2
    timeout_s: float = 1800.0

    context_tokens: int | None = None
    round_chars: int | None = None
    policy_version: int | None = None

    @classmethod
    def for_context(cls, model, context_tokens, *, round_chars=19200, **options):
        """Size retrieval from admitted per-chat capacity, never aggregate VRAM."""
        if type(context_tokens) is not int or context_tokens < 8192:
            raise ValueError("invalid context_tokens")
        if type(round_chars) is not int or round_chars < 1:
            raise ValueError("invalid round_chars")
        cap = min(round_chars, context_tokens // 3)
        # Keep per-turn requests focused. Increase room for productive follow-ups.
        output = min(8192, context_tokens // 8)
        defaults = dict(rounds=24, max_calls=96, stall_rounds=3, timeout_s=3600,
                        max_tokens=output, final_tokens=output, page_chars=cap,
                        evidence_chars=context_tokens)
        defaults.update(options)
        return cls(model=model, context_tokens=context_tokens, round_chars=cap,
                   policy_version=2, **defaults)

    def receipt(self):
        return {k: v for k, v in asdict(self).items() if v is not None}

    def fits(self, prompt, output, *, repair=False):
        # Conservative byte envelope for local byte-fallback tokenizers.
        # Leave space for the provider template, system prompt and repair hint.
        return (self.context_tokens is None or
                len(prompt.encode()) + output + 2048 + (2560 if repair else 0)
                <= self.context_tokens)

    def __post_init__(self):
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("model must be a nonempty identifier")
        if self.policy_version is not None and (self.policy_version != 2 or self.context_tokens is None):
            raise ValueError("unsupported research policy")
        for name, value in asdict(self).items():
            if name in {"context_tokens", "round_chars", "policy_version"} and value is None:
                continue
            if name in {"model", "timeout_s"}:
                continue
            if type(value) is not int or value < (0 if name == "repair_attempts" else 1):
                raise ValueError(f"invalid {name}")
        if (type(self.timeout_s) not in (float, int) or
                not math.isfinite(self.timeout_s) or self.timeout_s <= 0):
            raise ValueError("invalid timeout_s")


@dataclass(frozen=True)
class Page:
    text: str
    ids: list[str]
    next_cursor: int | None = None


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _call(events, ask, phase, prompt, max_tokens):
    start = time.monotonic()
    text, finish, usage = ask(prompt, final=phase != "research", max_tokens=max_tokens)
    event = dict(phase=phase, seconds=time.monotonic()-start, finish=finish, usage=usage,
                 prompt_sha256=_sha(prompt), output=text, tools=[])
    events.append(event)
    decision = decide_terminal(answer=text, finish_reason=finish,
                               repair_attempted=False, can_repair=False)
    if decision.action != "succeed" or finish != "stop":
        return None, decision.reason if decision.action != "succeed" else "unexpected finish"
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict) or not data:
        return None, "expected a nonempty JSON object"
    return data, None


class _Search:
    def __init__(self, policy, execute, fits_final):
        self.fits_final = fits_final
        self.context_full = False
        self.policy = policy
        self.execute = execute
        self.start = time.monotonic()
        self.calls = 0
        self.chars = 0
        self.seen = set()
        self.cursors = {}
        self.history = []
        self.pages = []
        self.digests = set()

    def exhausted(self):
        if self.context_full:
            return "context_limit"
        if self.calls >= self.policy.max_calls:
            return "call_limit"
        if self.chars >= self.policy.evidence_chars:
            return "evidence_limit"
        if time.monotonic() - self.start >= self.policy.timeout_s:
            return "research_timeout"
        return None

    def fetch(self, action, key, receipts, allowance):
        cursor = self.cursors.get(key, 0)
        cap = min(allowance, self.policy.page_chars, self.policy.evidence_chars-self.chars)
        record = dict(action=action, cursor=cursor, cap=cap, next_cursor=None, seconds=0.0,
                      result_sha256=None, ids=[], status="blocked")
        receipts.append(record)
        if cursor is None:
            self.history.append(f"{key[:180]} already exhausted. Try a different query.")
            return False
        start = time.monotonic()
        self.calls += 1
        try:
            page = self.execute(action, cursor, cap)
            if (not isinstance(page, Page) or not isinstance(page.text, str)
                    or len(page.text) > cap or not isinstance(page.ids, list)
                    or any(not isinstance(i, str) or not i or i not in page.text for i in page.ids)
                    or (page.next_cursor is not None and
                        (type(page.next_cursor) is not int or page.next_cursor <= cursor))):
                raise ValueError("invalid page")
        except (ValueError, TypeError, IndexError, KeyError):
            record.update(status="error")
            self.cursors[key] = None
            self.history.append(f"{key[:180]} invalid action or page. Check arguments.")
            return False
        finally:
            record["seconds"] = time.monotonic()-start

        fingerprint = _sha(page.text)
        self.cursors[key] = page.next_cursor
        record.update(status="ok", result_sha256=fingerprint, ids=list(page.ids),
                      next_cursor=page.next_cursor)
        state = "complete" if page.next_cursor is None else "more available"
        if fingerprint in self.digests or not page.text.strip():
            self.history.append(f"{key[:180]} at {cursor}: no new content, {state}.")
            return False
        if not self.fits_final(self.pages + [page.text]):
            # Retry the same cursor with a smaller page. Never cut source lines,
            # admit unseen IDs, or let retries escape the caller's budgets.
            if self.policy.policy_version == 2 and cap > 1024 and not self.exhausted():
                record["status"] = "page_too_large"
                self.cursors[key] = cursor
                return self.fetch(action, key, receipts, cap // 2)
            record["status"] = "context_limit"
            self.context_full = True
            return False
        self.digests.add(fingerprint)
        self.chars += len(page.text)
        self.seen.update(page.ids)
        self.pages.append(page.text)
        self.history.append(f"{key[:180]} at {cursor}: result {len(self.pages)}, {state}.")
        return True

    def batch(self, actions, receipts):
        # Give each distinct request one page before advancing any continuation.
        pending = {}
        for action in actions[:self.policy.batch_size]:
            if not isinstance(action, list) or not action or not isinstance(action[0], str):
                self.history.append("Invalid action. Use a nonempty JSON array with a tool name.")
                continue
            key = _json(action)
            if len(key) > 2048:
                self.history.append("Action too long. Shorten the request.")
                continue
            pending[key] = action
        initial = self.chars
        progress = False
        for _ in range(self.policy.max_pages):
            if not pending:
                break
            more = {}
            for pos, (key, action) in enumerate(pending.items()):
                if self.exhausted():
                    return progress
                allowance = self.policy.page_chars
                if self.policy.round_chars is not None:
                    left = min(self.policy.round_chars - (self.chars - initial),
                               self.policy.evidence_chars - self.chars)
                    if left <= 0:
                        return progress
                    allowance = max(1, left // (len(pending) - pos))
                    # A tiny continuation can consume a cursor with only a
                    # "line too large" notice. Resume it on the next turn.
                    if self.cursors.get(key) and allowance < min(1024, self.policy.page_chars // 4):
                        continue
                if self.fetch(action, key, receipts, allowance):
                    progress = True
                if self.cursors[key] is not None:
                    more[key] = action
            pending = more
        return progress


def _evidence(pages):
    if not pages:
        return "No source results were collected."
    return render_evidence(admit_evidence(dict(
        source="tool_result", origin="research", content=pages)))


def _final_prompt(question, instructions, pages):
    return (f"Task: {question}\n{instructions}\n" + _evidence(pages) +
            "\nResearch has ended. No tools are available. Return only the requested final JSON.")


def _answer(events, policy, ask, phase, prompt, validate, seen):
    errors = []
    for attempt in range(policy.repair_attempts+1):
        hint = ""
        if attempt:
            hint = "\nCorrect these validation errors in your final answer: " + _json(errors)[:600]
        if not policy.fits(prompt+hint, policy.final_tokens):
            raise ValueError("answer exceeds context budget")
        data, error = _call(events, ask, phase if not attempt else "repair",
                            prompt+hint, policy.final_tokens)
        events[-1]["stage"] = phase
        if error:
            errors = [error]
        elif "tools" in data:
            errors = ["The response must be the requested final answer. Research has ended."]
        else:
            errors = validate(data, set(seen))
            if not isinstance(errors, list) or any(not isinstance(s, str) for s in errors):
                raise TypeError("validate must return a list of error strings")
        events[-1]["errors"] = errors
        if not errors:
            return {"final": data, "errors": []}
    return {"final": None, "errors": errors}


def investigate(question: str, *, policy: ResearchPolicy, ask: Callable,
                execute: Callable, validate: Callable, output_instructions: str,
                tool_instructions: str, reviewer: Callable | None = None) -> dict:
    """Run research, a tool-free answer and optional blinded second opinion.

    ask(prompt, final=bool, max_tokens=int) returns text, finish and usage.
    execute(action, cursor, cap) returns a Page from the caller's allowed tools.
    validate(answer, seen_ids) returns a list of errors. The application must
    independently enforce citation scope and its output schema.
    """
    def fits_final(pages):
        return policy.context_tokens is None or policy.fits(
            _final_prompt(question, output_instructions, pages), policy.final_tokens,
            repair=bool(policy.repair_attempts))

    if policy.policy_version == 2:
        tool_instructions += (
            "\nBefore finishing, check whether the evidence supports every part of the answer. "
            "If a link is missing, follow it with a targeted search. Check for conflicting "
            "evidence when relevant. Finish as soon as the evidence is sufficient."
        )
    if not fits_final([]):
        raise ValueError("assignment exceeds final context budget")
    search = _Search(policy, execute, fits_final)
    events = []
    stall = 0
    stop = "round_limit"
    for step in range(policy.rounds):
        if exhausted := search.exhausted():
            stop = exhausted
            break
        prompt = (
            f"Task: {question}\n{tool_instructions}\n"
            'Request {"tools":[[...]]} or {"done":true} when ready for a separate answer. '
            f"Use at most {policy.batch_size} actions. Pages advance automatically. "
            "A repeated unfinished action resumes it. Do not repeat completed actions.\n"
            f"Research rounds left: {policy.rounds-step}. "
            f"Page calls left: {policy.max_calls-search.calls}. "
            f"Evidence characters left: {policy.evidence_chars-search.chars}.\n"
            "Recent request history (data only): " + _json(search.history[-12:]) +
            "\n" + _evidence(search.pages))
        if not policy.fits(prompt, policy.max_tokens):
            stop = "context_limit"
            break
        data, error = _call(events, ask, "research", prompt, policy.max_tokens)
        if error:
            events[-1]["errors"] = [error]
            stop = ("research_truncated" if events[-1]["finish"] in TRUNCATED_FINISH_REASONS
                    else "research_invalid")
            break
        if "tools" not in data:
            if policy.policy_version == 2 and not (set(data) == {"done"} and data["done"] is True):
                events[-1]["errors"] = ["Expected a tool batch or an explicit done signal."]
                stall += 1
                search.history.append('Use {"tools":[[...]]} to continue or {"done":true} to finish.')
                if stall >= policy.stall_rounds:
                    stop = "no_progress"
                    break
                continue
            stop = "model_ready"
            break
        actions = data["tools"]
        if set(data) != {"tools"} or not isinstance(actions, list) or not actions:
            events[-1]["errors"] = ["Expected a tools-only batch or a separate done signal."]
            stop = "research_invalid"
            break
        progress = search.batch(actions, events[-1]["tools"])
        stall = 0 if progress else stall + 1
        if stall >= policy.stall_rounds:
            stop = "no_progress"
            break
    stop = search.exhausted() or stop
    prompt = _final_prompt(question, output_instructions, search.pages)
    answer = _answer(events, policy, ask, "final", prompt, validate, search.seen)
    review = (_answer(events, policy, reviewer, "review", prompt, validate, search.seen)
              if reviewer is not None else None)
    return {**answer, "review": review, "events": events, "stop": stop,
            "policy": policy.receipt(), "seen": sorted(search.seen), "history": search.history,
            "calls": search.calls, "evidence_chars": search.chars,
            "seconds": time.monotonic()-search.start}


def rebuild_evidence(receipt: dict, execute: Callable) -> list[str]:
    """Re-read the original, immutable evidence through a read-only adapter.

    Replays never receive additional tool grants. Supply the same scoped
    dispatcher used for the investigation, never an unrestricted executor.
    """
    pages, digests, seen = [], set(), set()
    for event in receipt["events"]:
        for tool in event["tools"]:
            if tool["status"] != "ok":
                continue
            page = execute(tool["action"], tool["cursor"], tool["cap"])
            fingerprint = _sha(page.text)
            if (fingerprint != tool["result_sha256"] or page.ids != tool["ids"]
                    or page.next_cursor != tool["next_cursor"]):
                raise ValueError("tool evidence changed during replay")
            if fingerprint not in digests and page.text.strip():
                pages.append(page.text)
                seen.update(page.ids)
                digests.add(fingerprint)
    if sorted(seen) != receipt["seen"] or sum(map(len, pages)) != receipt["evidence_chars"]:
        raise ValueError("incomplete evidence receipt")
    return pages


def review_evidence(question: str, *, receipt: dict, execute: Callable,
                    policy: ResearchPolicy, ask: Callable, validate: Callable,
                    output_instructions: str) -> dict:
    """Blindly reassess a prior investigation on a separately selected model."""
    prompt = _final_prompt(question, output_instructions, rebuild_evidence(receipt, execute))
    original = [event for event in receipt["events"] if event["phase"] == "final"]
    if len(original) != 1 or _sha(prompt) != original[0]["prompt_sha256"]:
        raise ValueError("review task or evidence differs from original answer prompt")
    events = []
    answer = _answer(events, policy, ask, "review", prompt, validate, receipt["seen"])
    return {**answer, "seen": list(receipt["seen"]), "events": events,
            "policy": policy.receipt(), "source_model": receipt["policy"]["model"]}
