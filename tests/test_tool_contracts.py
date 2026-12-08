import copy
import json
from pathlib import Path

import pytest

from harness_core.tool_contracts import ToolContractError, contract_for, normalized_contracts


ROOT = Path(__file__).resolve().parents[1]


def registry():
    return json.loads((ROOT / "tools/tool_registry.json").read_text(encoding="utf-8"))


def test_repository_surfaces_have_normalized_read_contracts():
    contracts = normalized_contracts(registry())
    assert set(contracts) == {"rig_search", "rig_info", "workspace_read", "workspace_git", "github_public"}
    assert contracts["rig_search"]["search_web"]["data_boundary"] == "public_network"
    assert contracts["rig_search"]["search_fixture_web"]["data_boundary"] == "local"
    assert contracts["workspace_read"]["read_workspace_file"]["data_boundary"] == "local"
    assert contracts["workspace_git"]["get_workspace_git_diff"]["repeatability"] == "safe"
    assert contracts["github_public"]["read_github_file"]["resource_class"] == "network"
    assert contracts["rig_info"]["get_rig_status"]["effect"] == "read"
    assert contracts["workspace_read"]["read_workspace_file"]["variants"] == [{
        "id": "cpu_single", "executor": "cpu_single", "status": "active",
        "source_authority": "pi_repository", "source_path": "tools/workspace_read_mcp.py",
        "placement_owner": "harness", "execution_mode": "synchronous",
        "resource_class": "cpu_light",
    }]
    assert contract_for(registry(), "local_agents", "delegate_task") is None


def test_tool_override_merges_limits_without_losing_surface_defaults():
    data = registry()
    tool = data["surfaces"]["workspace_read"]["tools"][0]
    tool["contract"] = {"limits": {"max_result_bytes": 500}}
    contract = normalized_contracts(data)["workspace_read"][tool["name"]]
    assert contract["limits"] == {"timeout_seconds": 10, "max_result_bytes": 500}
    assert contract["effect"] == "read"


@pytest.mark.parametrize("change", [
    {"repeatability": "unsafe"},
    {"reconciliation": "connector"},
    {"effect": "made_up"},
])
def test_contradictory_or_unknown_contracts_fail_closed(change):
    data = copy.deepcopy(registry())
    data["surfaces"]["workspace_read"]["contract"].update(change)
    with pytest.raises(ToolContractError):
        normalized_contracts(data)


def test_standardized_surface_cannot_omit_contract():
    data = registry()
    del data["surfaces"]["github_public"]["contract"]
    with pytest.raises(ToolContractError, match="missing surface contract"):
        normalized_contracts(data)


def test_multiple_variants_require_equivalence_and_central_source():
    data = registry()
    contract = data["surfaces"]["workspace_read"]["contract"]
    contract["variants"].append({
        "id": "swarm", "executor": "cpu_swarm", "status": "candidate",
        "source_authority": "pi_repository", "source_path": "tools/workspace_read_mcp.py",
        "placement_owner": "gateway", "execution_mode": "delayed",
        "resource_class": "cpu_heavy",
    })
    with pytest.raises(ToolContractError, match="equivalence contract"):
        normalized_contracts(data)
    contract["equivalence"] = {
        "result_contract": "workspace-read/1",
        "validator": "tests/test_tool_contracts.py",
    }
    assert len(normalized_contracts(data)["workspace_read"]["read_workspace_file"]["variants"]) == 2
    contract["variants"][1]["source_path"] = "workers/not-on-pi.py"
    with pytest.raises(ToolContractError, match="Pi-authoritative"):
        normalized_contracts(data)
