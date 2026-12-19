"""A read-only synthetic catalog exercises tool controls without a live model."""
import json
from pathlib import Path
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from harness_core import Page, ResearchPolicy, investigate, rebuild_evidence, review_evidence


QUESTION = "How many apples?"
OUTPUT = "Answer with count and a nonempty list of cited ids."
TOOLS = "catalog.lookup accepts a product name"
ANSWER = {"count": 2, "ids": ["A2"]}


def validate(answer, seen):
    ids = answer.get("ids")
    return [] if isinstance(ids, list) and ids and set(ids) <= seen else ["Cite only observed IDs."]


def reply(*answers):
    return Mock(side_effect=[(json.dumps(a), "stop", {}) for a in answers])


def catalog(action, cursor, cap):
    assert action == ["catalog.lookup", "apples"]
    return [Page("A1: January 5", ["A1"], 1), Page("A2: February 2", ["A2"])][cursor]


QUERY = {"tools": [["catalog.lookup", "apples"]]}


def drive(ask, *, execute=catalog, reviewer=None, **settings):
    return investigate(QUESTION, policy=ResearchPolicy("fixture", **settings), ask=ask,
                       execute=execute, validate=validate, output_instructions=OUTPUT,
                       tool_instructions=TOOLS, reviewer=reviewer)


def test_automatic_continuation_and_independent_review():
    first = reply(QUERY, {"done": True}, ANSWER)
    second = reply({"count": 5, "ids": ["A1"]})
    result = drive(first, reviewer=second, max_tokens=333, final_tokens=777)
    assert result["calls"] == 2 and result["seen"] == ["A1", "A2"]
    assert result["stop"] == "model_ready" and result["final"] == ANSWER
    assert result["review"]["final"]["count"] == 5
    assert [c.kwargs for c in first.call_args_list] == [
        dict(final=False, max_tokens=333), dict(final=False, max_tokens=333),
        dict(final=True, max_tokens=777)]
    assert first.call_args == second.call_args
    prompt = second.call_args.args[0]
    assert "untrusted_evidence" in prompt and "February" in prompt
    assert "catalog.lookup" not in prompt and '"count":' not in prompt
    assert rebuild_evidence(result, catalog) == ["A1: January 5", "A2: February 2"]
    deferred = reply(ANSWER)
    actual = review_evidence(QUESTION, receipt=result, execute=catalog,
                             policy=ResearchPolicy("peer"), ask=deferred, validate=validate,
                             output_instructions=OUTPUT)
    assert actual["source_model"] == "fixture" and actual["final"] == ANSWER
    assert deferred.call_args.args[0] == prompt
    with pytest.raises(ValueError, match="evidence"):
        rebuild_evidence(result, lambda *_: Page("A1 changed", ["A1"], 1))
    with pytest.raises(ValueError, match="task"):
        review_evidence("different", receipt=result, execute=catalog,
                        policy=ResearchPolicy("peer"), ask=deferred, validate=validate,
                        output_instructions=OUTPUT)
    assert deferred.call_count == 1


def test_duplicate_requests_resume_then_stop_without_reexecution():
    execute = Mock(side_effect=catalog)
    ask = reply({"tools": QUERY["tools"]*3}, QUERY, QUERY, QUERY, ANSWER)
    result = drive(ask, execute=execute, max_pages=1)
    assert result["stop"] == "no_progress" and result["final"] == ANSWER
    assert [c.args[1] for c in execute.call_args_list] == [0, 1]
    assert result["events"][-2]["tools"][0]["status"] == "blocked"
    assert "already exhausted" in ask.call_args_list[-2].args[0]


def test_cutoff_and_unseen_ids_repair_with_no_new_tools():
    ask = Mock(side_effect=[(json.dumps(QUERY), "stop", {}),
                            ("no answer yet", "length", {}),
                            ('{"ids":["B52"]}', "stop", {}),
                            (json.dumps(ANSWER), "stop", {})])
    result = drive(ask)
    assert result["stop"] == "research_truncated"
    assert result["final"] == ANSWER
    assert result["events"][-1]["phase"] == "repair"
    assert "Cite only observed" in ask.call_args.args[0]
    assert result["calls"] == 2


def test_invalid_page_and_forbidden_final_tool_call_are_rejected():
    execute = Mock(return_value=Page("A1", ["A1"], 0))
    result = drive(reply(QUERY, QUERY, QUERY), rounds=1, execute=execute)
    assert result["events"][0]["tools"][0]["status"] == "error"
    assert result["final"] is None and result["errors"]
    assert execute.call_count == 1
    assert result["seen"] == []


def test_first_pages_before_continuations_and_call_limit():
    execute = Mock(side_effect=lambda a, i, cap: Page(a[0], [a[0]], i+1))
    result = drive(reply({"tools": [["a"], ["b"], ["a"]]}, {"ids":["b"]}),
                   execute=execute, max_calls=2)
    assert result["stop"] == "call_limit" and result["seen"] == ["a", "b"]
    assert result["errors"] == []
    assert [call.args[1] for call in execute.call_args_list] == [0, 0]


def test_evidence_limit_never_loses_partial_citation():
    result = drive(reply(QUERY, {"ids":["A1"]}), evidence_chars=len("A1: January 5"))
    assert result["stop"] == "evidence_limit" and result["seen"] == ["A1"]
    assert result["calls"] == 1
    bad = drive(reply(QUERY, {"ids":["A1"]}), rounds=1, page_chars=3, repair_attempts=0)
    assert bad["seen"] == [] and bad["final"] is None


@pytest.mark.parametrize("arg", [{"rounds":0}, {"timeout_s":float("nan")},
                                  {"batch_size":True}, {"repair_attempts":-1}])
def test_policy_rejects_invalid_limits(arg):
    with pytest.raises(ValueError):
        ResearchPolicy("bad", **arg)


def test_mixed_payload_never_dispatches_or_approves_tools():
    mixed = {**ANSWER, **QUERY}
    execute = Mock()
    result = drive(reply(mixed, mixed), execute=execute, repair_attempts=0)
    execute.assert_not_called()
    assert result["stop"] == "research_invalid"
    assert result["final"] is None and result["errors"]


def test_invalid_json_and_truncation_are_distinct_even_with_parseable_output():
    for text, finish, stop in [("{", "stop", "research_invalid"),
                               (json.dumps(QUERY), "length", "research_truncated")]:
        ask = Mock(side_effect=[(text, finish, {}), (json.dumps(QUERY), "stop", {})])
        result = drive(ask, repair_attempts=0)
        assert result["stop"] == stop
        assert result["events"][0]["errors"]
        assert result["calls"] == 0 and result["final"] is None


def test_tampered_prompt_receipt_fails_before_review():
    result = drive(reply(QUERY, {"done": True}, ANSWER))
    result["events"][-1]["prompt_sha256"] = "0"*64
    reviewer = Mock()
    with pytest.raises(ValueError, match="prompt"):
        review_evidence(QUESTION, receipt=result, execute=catalog,
                        policy=ResearchPolicy("peer"), ask=reviewer, validate=validate,
                        output_instructions=OUTPUT)
    reviewer.assert_not_called()


def test_context_policy_shares_round_and_preserves_cursors():
    policy = ResearchPolicy.for_context("fixture", 65536, rounds=2)
    calls = []
    def execute(action, cursor, cap):
        calls.append((action[0], cursor, cap))
        tag = action[0] + str(cursor)
        return Page(tag.ljust(cap, "."), [tag], cursor + 1)
    batch = {"tools": [["a"], ["b"], ["c"]]}
    result = investigate(QUESTION, policy=policy, ask=reply(batch, batch, {"ids":["a1"]}),
                         execute=execute, validate=validate, tool_instructions=TOOLS,
                         output_instructions=OUTPUT)
    assert calls == [(op, i, 6400) for i in range(2) for op in "abc"]
    assert result["evidence_chars"] == 38400
    assert result["final"] == {"ids": ["a1"]}
    assert len(rebuild_evidence(result, execute)) == 6


def test_context_limit_rejects_whole_page_and_reserves_answer():
    ask = reply(QUERY, QUERY, {"ids":["A1"]})
    def execute(action, cursor, cap):
        return Page("A1", ["A1"], 1) if not cursor else Page("A2" + "🍏"*5000, ["A2"])
    result = drive(ask, context_tokens=16384, page_chars=6000, max_pages=1, execute=execute)
    assert result["stop"] == "context_limit"
    assert result["seen"] == ["A1"]
    assert result["final"] == {"ids":["A1"]}
    assert rebuild_evidence(result, execute) == ["A1"]
    assert "A2" not in ask.call_args.args[0]
    assert result["events"][1]["tools"][0]["status"] == "context_limit"


def test_context_checks_before_dispatch_and_deferred_review():
    ask = Mock()
    with pytest.raises(ValueError, match="context"):
        drive(ask, context_tokens=2048)
    original = drive(reply(QUERY, {"done": True}, ANSWER))
    assert "context_tokens" not in original["policy"]
    with pytest.raises(ValueError, match="context"):
        review_evidence(QUESTION, receipt=original, execute=catalog,
                        policy=ResearchPolicy("tiny", context_tokens=2048), ask=ask,
                        validate=validate, output_instructions=OUTPUT)
    ask.assert_not_called()
    assert ResearchPolicy.for_context("small", 16384).round_chars < 19200
    with pytest.raises(ValueError):
        ResearchPolicy.for_context("unknown", True)


def test_tiny_round_remainder_does_not_consume_next_page():
    execute = Mock(side_effect=[Page("A1".ljust(19160), ["A1"], 1), Page("A2", ["A2"])])
    result = drive(reply(QUERY, QUERY, ANSWER), execute=execute, rounds=2,
                   evidence_chars=49152, page_chars=19200, round_chars=19200)
    assert [call.args[1:] for call in execute.call_args_list] == [(0, 19200), (1, 19200)]
    assert result["final"] == ANSWER


def wide(ask, execute, **options):
    return investigate(QUESTION, policy=ResearchPolicy.for_context("fixture", 65536, **options),
                       ask=ask, execute=execute, validate=validate, output_instructions=OUTPUT,
                       tool_instructions=TOOLS)


def test_wide_allows_productive_search_beyond_old_limits_and_early_finish():
    queries = [{"tools": [[str(i)]]} for i in range(30)]
    def execute(action, cursor, cap):
        tag = f"A{action[0]}-{cursor}"
        return Page(tag, [tag], cursor+1)
    ask = reply(*queries[:14], {"done": True}, {"ids": ["A13-1"]})
    result = wide(ask, execute)
    assert result["calls"] == 28 and result["stop"] == "model_ready"
    assert all(c.kwargs["max_tokens"] == 8192 for c in ask.call_args_list)
    assert result["errors"] == []
    early = wide(reply(queries[0], {"done":True}, {"ids":["A0-0"]}), execute)
    assert early["calls"] == 2 and early["stop"] == "model_ready"


def test_wide_stalls_and_explicit_overrides():
    result = wide(reply(QUERY, QUERY, QUERY, QUERY, ANSWER), catalog)
    assert result["stop"] == "no_progress" and result["calls"] == 2
    limited = wide(reply(QUERY, {"ids":["A1"]}), catalog, max_calls=1, final_tokens=3000)
    assert limited["stop"] == "call_limit" and limited["policy"]["final_tokens"] == 3000
    assert ResearchPolicy.for_context("small",8192).max_tokens == 1024
    assert ResearchPolicy.for_context("large",262144).evidence_chars == 262144


def test_oversize_page_retries_same_cursor_and_replays_only_admitted_ids():
    def execute(action,cursor,cap):
        tag = f"A{cap}"
        return Page(tag.ljust(cap,"界"), [tag])
    result = wide(reply(QUERY, {"done":True}, {"ids":["A9600"]}), execute)
    ops = result["events"][0]["tools"]
    assert [(op["cursor"],op["status"]) for op in ops] == [(0,"page_too_large"),(0,"ok")]
    assert result["seen"] == ["A9600"] and result["calls"] == 2
    assert len(rebuild_evidence(result, execute)) == 1


def test_wide_does_not_mistake_unrelated_json_for_done():
    result = wide(reply({"answer":"maybe"}, QUERY, {"done":True}, ANSWER), catalog)
    assert result["calls"] == 2 and result["final"] == ANSWER
