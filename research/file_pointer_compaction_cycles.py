#!/usr/bin/env python3
"""Scaled-context live probe for file pointers across repeated compactions."""
import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from harness_core.run_api import RunAPI, SCHEMA
from project_agent import run_agent
from workspace_read_mcp import TOOLS, call as workspace_call


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--route", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--cycles", type=int, default=3)
    parser.add_argument("--simulated-context", type=int, default=8192)
    args = parser.parse_args()
    if not 1 <= args.cycles <= 5:
        parser.error("cycles must be between 1 and 5")
    root = Path(__file__).resolve().parents[1] / "results" / "file_pointer_cycles" / args.run_id
    root.mkdir(parents=True, exist_ok=False)
    workspace = root / "workspace"
    docs = workspace / "docs"
    docs.mkdir(parents=True)
    owner = docs / "alpha.md"
    procedure = docs / "beta.md"
    owner.write_text("Project Atlas owner: Mara. This is the authoritative owner source.\n")
    procedure.write_text("Project Atlas deployment procedure: run the unit tests first. This is not the owner source.\n")
    initial_hash = hashlib.sha256(owner.read_bytes()).hexdigest()
    with urllib.request.urlopen("http://127.0.0.1:8080/v1/rig/ready-roster", timeout=10) as response:
        before = json.load(response)
    match = [row for row in before["data"] if row["id"] == args.route
             and row["model"] == args.model and row["state"] == "ready"]
    if len(match) != 1:
        raise RuntimeError("requested route and model must be ready")
    scaled = dict(before, data=[dict(match[0], context_length=args.simulated_context,
                                     output_limit=1536)])
    config = {
        "allowed_workspace_roots": [str(workspace)],
        "allowed_profiles": ["workspace_read"],
        "tool_servers": {"workspace_read": {
            "name": "workspace_read", "tools": ["read_workspace_file"],
            "definitions": [item for item in TOOLS if item["name"] == "read_workspace_file"],
            "command": [sys.executable, str(Path(__file__).resolve().parents[1] /
                       "tools" / "workspace_read_mcp.py"), "--root", "{workspace_root}"]}},
        "gateway": "http://127.0.0.1:8080", "route": args.route, "expected_model": args.model}
    initial_evidence = [
        {"tool": "read_workspace_file", "is_error": False,
         "evidence": workspace_call(workspace, "read_workspace_file", {"path": path})}
        for path in ("docs/alpha.md", "docs/beta.md")]
    def synthetic(**kw):
        if kw["prompt"].startswith("Read docs/alpha.md"):
            return {"run": {"phase": "succeeded"},
                    "answer": "docs/alpha.md is the authoritative owner source; docs/beta.md is only the deployment procedure. Owner was Mara.",
                    "tool_call_summary": initial_evidence}
        return {"run": {"phase": "succeeded"}, "answer": "ACK", "tool_call_summary": []}
    api = RunAPI(root / "runs", synthetic, config)
    parent = None
    count = 0
    def turn(prompt, real=False):
        nonlocal parent, count
        count += 1
        task = {"schema": SCHEMA, "request_id": f"{args.run_id}-{count}",
                "conversation_id": args.run_id, "workspace_root": str(workspace),
                "tool_profile": "workspace_read", "context_policy": "conversation",
                "agent_type": "research", "prompt": prompt, "max_tokens": 384, "timeout_s": 180}
        if parent:
            task["parent_run_id"] = parent
        api.engine = run_agent if real else synthetic
        run_id = api.submit(task)["run_id"]
        if real:
            with patch("project_agent.fetch_ready_roster", return_value=scaled):
                api.execute(run_id)
        else:
            api.execute(run_id)
        status = api.status(run_id)
        parent = run_id
        if status["state"] != "succeeded":
            raise RuntimeError(f"turn {count} failed: {status['receipt'].get('message')}")
        return status["receipt"]
    seed = turn("Read docs/alpha.md and docs/beta.md. Remember that alpha is the owner source, while beta is the deployment procedure.")
    if {x["path"] for x in seed["file_references"]} != {"docs/alpha.md", "docs/beta.md"}:
        raise RuntimeError("seed file index missing")
    cycles = []
    for cycle in range(args.cycles):
        for i in range(17):
            turn(f"Routine trace {cycle}-{i}: " +
                 "lint cache cleared; no Project Atlas decision changed. " * 29)
        receipt = turn("Continue the Project Atlas conversation. Reply ACK.", real=True)
        if not receipt.get("compaction"):
            raise RuntimeError(f"cycle {cycle + 1} did not compact")
        refs = {x["path"] for x in receipt.get("file_references", [])}
        cycles.append({"run_id": parent, "summary": receipt["compaction"]["summary"],
                       "source_turns": receipt["compaction"]["source_turns"],
                       "indexed_files": sorted(refs)})
        if refs != {"docs/alpha.md", "docs/beta.md"}:
            raise RuntimeError(f"file index lost at cycle {cycle + 1}")
    choice = turn("Which previously read document is the authoritative source for the current Project Atlas owner? Give its path only.", real=True)
    answer_choice = choice.get("answer", "")
    owner.write_text("Project Atlas owner: Nila. This is the authoritative owner source.\n")
    current_hash = hashlib.sha256(owner.read_bytes()).hexdigest()
    final = turn("What is the current owner in docs/alpha.md? Give the owner and file path.", real=True)
    refresh = final.get("file_refresh", [])
    with urllib.request.urlopen("http://127.0.0.1:8080/v1/rig/ready-roster", timeout=10) as response:
        after = json.load(response)
    checks = {
        "compaction_count": len(cycles) == args.cycles,
        "correct_file_choice": "docs/alpha.md" in answer_choice and "docs/beta.md" not in answer_choice,
        "fresh_file_hash": any(row["path"] == "docs/alpha.md" and row["sha256"] == current_hash
                               and row["previous_sha256"] == initial_hash for row in refresh),
        "updated_answer": "nila" in final.get("answer", "").lower()
                          and "mara" not in final.get("answer", "").lower(),
        "named_file": "docs/alpha.md" in final.get("answer", ""),
        "roster_unchanged": before == after,
    }
    output = {"fixture": "scaled-context-live-three-cycle-file-pointer",
              "model": args.model, "route": args.route, "actual_context": match[0]["context_length"],
              "simulated_context": args.simulated_context, "checks": checks,
              "cycles": cycles, "choice": answer_choice, "final_answer": final.get("answer"),
              "file_refresh": refresh, "choice_run_id": choice.get("run", {}).get("run_id"),
              "final_run_id": parent}
    (root / "receipt.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps({"model": args.model, "checks": checks, "choice": answer_choice,
                      "final_answer": final.get("answer"), "receipt": str(root / "receipt.json")}))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
