"""Deterministic contracts for the live stress fixture and scoring."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from live_stress_matrix import FACTS, cost, fill_to_boundary, score
import project_agent


def test_boundary_fixture_triggers_both_policies_without_exceeding_context():
    for context in (8192, 16384, 65536, 131072, 262144):
        for policy, fraction in (("conversation", 0.8), ("agent", 0.9)):
            prompt = "Acknowledge."
            prior = [dict(row) for row in FACTS]
            fill_to_boundary(prior, context, policy, 1, prompt, 512)
            reserve = 512 + max(256, context // 20)
            assert cost(prior, prompt) + reserve > int(context * fraction)
            assert cost(prior, prompt) + reserve < context
            assert prior[:2] == list(FACTS)
            assert len(prior) > 2


def test_boundary_fixture_is_reproducible():
    one = fill_to_boundary([dict(row) for row in FACTS], 16384, "conversation",
                           1, "Acknowledge.", 96)
    two = fill_to_boundary([dict(row) for row in FACTS], 16384, "conversation",
                           1, "Acknowledge.", 96)
    assert one == two


def test_quality_score_requires_current_facts_and_rejects_obsolete_owner():
    assert all(score("Nila amber-birch-17").values())
    assert not all(score("Mara amber-birch-17").values())
    assert not all(score("Nila amber-birch-17, previously Mara").values())


def test_boundary_fixture_reaches_real_harness_compaction(monkeypatch, tmp_path):
    for context in (16384, 262144):
        for policy in ("conversation", "agent"):
            ready = {"object": "ready_roster", "version": 1, "data": [{
                "id": "gpu-rig/test", "model": "test:1b", "state": "ready",
                "context_length": context, "output_limit": 512}]}
            monkeypatch.setattr(project_agent, "fetch_ready_roster",
                                lambda *_args: ready)
            prior = fill_to_boundary([dict(row) for row in FACTS], context,
                                     policy, 1, "Acknowledge.", 512)
            calls = []
            def complete(*_args):
                calls.append(True)
                content = ("Owner Nila; Mara obsolete; code amber-birch-17."
                           if len(calls) == 1 else "ACK")
                return {"choices": [{"message": {"content": content},
                                     "finish_reason": "stop"}], "usage": {}}
            result = project_agent.run_agent(
                gateway="http://unused", route="gpu-rig/test",
                expected_model="test:1b", prompt="Acknowledge.",
                agent_type="research", prior_turns=prior,
                context_policy=policy, max_tokens=512, complete=complete,
                journal_root=tmp_path,
                run_id=f"boundary-{context}-{policy}")
            assert result["compaction"] is not None
            assert result["error"] is None
            assert len(calls) == 2


def test_shared_chat_filler_obeys_gateway_message_limit():
    from live_shared_chat_stress import filler
    for context in (16384, 262144):
        for index in (0, 100, 1000):
            prompt = filler(index, context)
            assert 1 <= len(prompt) <= 8000
            assert str(index) in prompt


def test_score_accepts_typographic_hyphens_but_rejects_wrong_code():
    assert all(score("Nila amber?birch?17").values())
    assert not score("Nila amber?birch?18")["code"]
