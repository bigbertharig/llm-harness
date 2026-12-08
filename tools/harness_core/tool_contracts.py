"""Validation and inheritance for machine-readable Harness tool contracts."""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

from jsonschema.validators import validator_for


CONTRACT_SCHEMA_ID = "harness-tool-contract/1"
ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "schemas/tool-contract-v1.schema.json"


class ToolContractError(ValueError):
    """A registry tool contract is missing, malformed, or contradictory."""


def _validator():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    cls = validator_for(schema)
    cls.check_schema(schema)
    return cls(schema)


def _merge(base: dict | None, override: dict | None) -> dict:
    merged = deepcopy(base or {})
    for key, value in (override or {}).items():
        if key == "limits" and isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key].update(deepcopy(value))
        else:
            merged[key] = deepcopy(value)
    return merged


def _semantic_checks(contract: dict, qualified_name: str) -> None:
    effect = contract["effect"]
    repeatability = contract["repeatability"]
    reconciliation = contract["reconciliation"]
    if effect == "read" and repeatability != "safe":
        raise ToolContractError(f"{qualified_name}: read tools must be safe to repeat")
    if repeatability == "safe" and reconciliation != "not_required":
        raise ToolContractError(
            f"{qualified_name}: safely repeatable tools do not require reconciliation"
        )
    if repeatability != "safe" and reconciliation == "not_required":
        raise ToolContractError(
            f"{qualified_name}: effectful tools must declare reconciliation behavior"
        )
    if contract["execution_mode"] == "delayed" and "timeout_seconds" not in contract.get("limits", {}):
        raise ToolContractError(f"{qualified_name}: delayed tools require a timeout limit")
    variants = contract["variants"]
    variant_ids = [variant["id"] for variant in variants]
    if len(variant_ids) != len(set(variant_ids)):
        raise ToolContractError(f"{qualified_name}: variant IDs must be unique")
    executors = [variant["executor"] for variant in variants if variant["status"] != "planned"]
    if len(executors) != len(set(executors)):
        raise ToolContractError(
            f"{qualified_name}: only one active or candidate variant per executor is allowed"
        )
    comparable = [variant for variant in variants if variant["status"] in {"active", "candidate"}]
    if len(comparable) > 1 and not isinstance(contract.get("equivalence"), dict):
        raise ToolContractError(
            f"{qualified_name}: multiple executable variants require an equivalence contract"
        )
    for variant in comparable:
        if variant["execution_mode"] == "delayed" and "timeout_seconds" not in contract.get("limits", {}):
            raise ToolContractError(
                f"{qualified_name}: delayed variant requires a timeout limit"
            )
        source = ROOT / variant["source_path"]
        if not source.is_file():
            raise ToolContractError(
                f"{qualified_name}: variant source is not in the Pi-authoritative repository: "
                f"{variant['source_path']}"
            )
    if isinstance(contract.get("equivalence"), dict):
        validator = ROOT / contract["equivalence"]["validator"]
        if not validator.is_file():
            raise ToolContractError(
                f"{qualified_name}: equivalence validator is not in the Pi-authoritative repository"
            )


def normalized_contracts(registry: dict) -> dict[str, dict[str, dict]]:
    """Return contracts by surface/tool and fail closed for migrated surfaces."""
    if registry.get("tool_contract_schema") != CONTRACT_SCHEMA_ID:
        raise ToolContractError("unsupported or missing tool contract schema")
    required = registry.get("standardized_surfaces")
    surfaces = registry.get("surfaces")
    if not isinstance(required, list) or len(required) != len(set(required)):
        raise ToolContractError("standardized_surfaces must be a unique list")
    if not isinstance(surfaces, dict):
        raise ToolContractError("tool registry has no surfaces")
    validator = _validator()
    output: dict[str, dict[str, dict]] = {}
    for surface_name in required:
        surface = surfaces.get(surface_name)
        if not isinstance(surface, dict):
            raise ToolContractError(f"unknown standardized surface: {surface_name}")
        base = surface.get("contract")
        if not isinstance(base, dict):
            raise ToolContractError(f"{surface_name}: missing surface contract")
        output[surface_name] = {}
        for tool in surface.get("tools", []):
            if not isinstance(tool, dict) or not isinstance(tool.get("name"), str):
                raise ToolContractError(f"{surface_name}: invalid tool entry")
            name = tool["name"]
            contract = _merge(base, tool.get("contract"))
            errors = sorted(validator.iter_errors(contract), key=lambda error: list(error.path))
            if errors:
                detail = "; ".join(error.message for error in errors[:3])
                raise ToolContractError(f"{surface_name}.{name}: {detail}")
            _semantic_checks(contract, f"{surface_name}.{name}")
            output[surface_name][name] = contract
    return output


def contract_for(registry: dict, surface: str, tool: str) -> dict | None:
    """Return a normalized contract, or None while a surface is still unmigrated."""
    if surface not in registry.get("standardized_surfaces", []):
        return None
    return normalized_contracts(registry)[surface][tool]
