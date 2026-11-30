"""Deterministic contracts for the live stress fixture and scoring."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from live_stress_matrix import FACTS, cost, fill_to_boundary, score


def test_boundary_fixture_triggers_both_policies_without_exceeding_context():
    for context in (8192, 16384, 65536, 131072):
        for policy, fraction in (("conversation", 0.8), ("agent", 0.9)):
            prompt = "Acknowledge."
            prior = [dict(row) for row in FACTS]
            fill_to_boundary(prior, context, policy, 1, prompt, 96)
            reserve = 96 + max(256, context // 20)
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
