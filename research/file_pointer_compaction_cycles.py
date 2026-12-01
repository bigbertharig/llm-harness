#!/usr/bin/env python3
"""Scaled-context live probe for file pointers across repeated compactions."""
import argparse
import hashlib
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from harness_core.run_api import RunAPI, SCHEMA
from project_agent import run_agent
from workspace_read_mcp import TOOLS, call as workspace_call

OUTPUT_ROOT = None


def main():
    global OUTPUT_ROOT
    parser = argparse.ArgumentParser()
    parser.add_argument("--route", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--cycles", type=int, default=3)
    parser.add_argument("--simulated-context", type=int, default=8192)
    parser.add_argument("--context-mode", choices=("scaled", "native"), default="scaled")
    parser.add_argument("--filler-target-ratio", type=float, default=0.78)
    parser.add_argument("--timeout-s", type=int, default=600)
    parser.add_argument("--direct-endpoint")
    parser.add_argument("--direct-context", type=int)
    args = parser.parse_args()
    if not 1 <= args.cycles <= 5:
        parser.error("cycles must be between 1 and 5")
    if not 0.5 <= args.filler_target_ratio <= 2.0:
        parser.error("filler-target-ratio must be between 0.5 and 2.0")
    if not 1 <= args.timeout_s <= 600:
        parser.error("timeout-s must be between 1 and 600")
    if args.direct_endpoint and args.context_mode != "native":
        parser.error("direct-provider trials require --context-mode native")
    root = Path(__file__).resolve().parents[1] / "results" / "file_pointer_cycles" / args.run_id
    root.mkdir(parents=True, exist_ok=False)
    OUTPUT_ROOT = root
    workspace = root / "workspace"
    docs = workspace / "docs"
    docs.mkdir(parents=True)
    owner = docs / "alpha.md"
    procedure = docs / "beta.md"
    owner.write_text("Project Atlas owner: Mara. This is the authoritative owner source.\n")
    procedure.write_text("Project Atlas deployment procedure: run the unit tests first. This is not the owner source.\n")
    initial_hash = hashlib.sha256(owner.read_bytes()).hexdigest()
    if args.direct_endpoint:
        if not args.direct_context or args.direct_context < 1024:
            parser.error("--direct-context is required for a direct endpoint")
        with urllib.request.urlopen(args.direct_endpoint.rstrip("/") + "/props", timeout=10) as response:
            props = json.load(response)
        direct_identity = {"model_path": props.get("model_path"),
                           "total_slots": props.get("total_slots")}
        if not direct_identity["model_path"]:
            raise RuntimeError("direct provider did not identify its loaded model")
        before = {"data": [{"id": args.route, "model": args.model, "state": "ready",
                            "context_length": args.direct_context}],
                  "direct_identity": direct_identity}
    else:
        with urllib.request.urlopen("http://127.0.0.1:8080/v1/rig/ready-roster", timeout=10) as response:
            before = json.load(response)
    match = [row for row in before["data"] if row["id"] == args.route
             and row["model"] == args.model and row["state"] == "ready"]
    if len(match) != 1:
        raise RuntimeError("requested route and model must be ready")
    if args.context_mode == "scaled":
        test_roster = dict(before, data=[dict(match[0], context_length=args.simulated_context,
                                               output_limit=1536)])
        test_context = args.simulated_context
    else:
        test_roster = before
        test_context = match[0]["context_length"]
    config = {
        "allowed_workspace_roots": [str(workspace)],
        "allowed_profiles": ["workspace_read"],
        "tool_servers": {"workspace_read": {
            "name": "workspace_read", "tools": ["read_workspace_file"],
            "definitions": [item for item in TOOLS if item["name"] == "read_workspace_file"],
            "command": [sys.executable, str(Path(__file__).resolve().parents[1] /
                       "tools" / "workspace_read_mcp.py"), "--root", "{workspace_root}"]}},
        "gateway": args.direct_endpoint or "http://127.0.0.1:8080",
        "route": args.route, "expected_model": args.model}
    if args.direct_endpoint:
        config["provider"] = {"schema": "harness-direct-provider/1",
                              "route": args.route, "model": args.model,
                              "context_length": args.direct_context,
                              "output_limit": 1536}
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
                "agent_type": "research", "prompt": prompt, "max_tokens": 384,
                "timeout_s": args.timeout_s}
        if parent:
            task["parent_run_id"] = parent
        api.engine = run_agent if real else synthetic
        run_id = api.submit(task)["run_id"]
        if real and args.context_mode == "scaled":
            with patch("project_agent.fetch_ready_roster", return_value=test_roster):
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
    def prior_cost():
        turns = api.prior_turns({"parent_run_id": parent,
                                 "conversation_id": args.run_id,
                                 "workspace_root": str(workspace)})
        return sum((len(item[field].encode("utf-8")) + 2) // 3 + 16
                   for item in turns for field in ("prompt", "answer"))
    for cycle in range(args.cycles):
        filler_count = 0
        target = int(test_context * args.filler_target_ratio) if args.context_mode == "native" else None
        while filler_count < 17 or (target is not None and prior_cost() < target):
            turn(f"Routine trace {cycle}-{filler_count}: " +
                 "lint cache cleared; no Project Atlas decision changed. " * 29)
            filler_count += 1
            if filler_count > 1000:
                raise RuntimeError("native context filler exceeded 1000 turns")
        estimated_before = prior_cost()
        print(json.dumps({"phase": "compaction_start", "model": args.model,
                          "cycle": cycle + 1, "filler_turns": filler_count,
                          "estimated_prior_tokens": estimated_before,
                          "ready_context": test_context}), flush=True)
        started = time.monotonic()
        receipt = turn("Continue the Project Atlas conversation. Reply ACK.", real=True)
        if not receipt.get("compaction"):
            raise RuntimeError(f"cycle {cycle + 1} did not compact")
        refs = {x["path"] for x in receipt.get("file_references", [])}
        summary = receipt["compaction"]["summary"]
        cycles.append({"run_id": parent, "summary": summary,
                       "summary_words": len(summary.split()),
                       "summary_mentions_owner_file": "docs/alpha.md" in summary,
                       "summary_collapsed_to_ack": summary.strip().rstrip(".").casefold() == "ack",
                       "source_turns": receipt["compaction"]["source_turns"],
                       "indexed_files": sorted(refs),
                       "filler_turns": filler_count,
                       "estimated_prior_tokens": estimated_before,
                       "summary_usage": receipt["compaction"].get("usage", {}),
                       "elapsed_seconds": round(time.monotonic() - started, 2)})
        (root / "progress.json").write_text(json.dumps({
            "model": args.model, "route": args.route, "context_mode": args.context_mode,
            "ready_context": match[0]["context_length"], "completed_cycles": cycles,
        }, indent=2) + "\n")
        print(json.dumps({"phase": "compaction_done", "model": args.model,
                          "cycle": cycle + 1, "elapsed_seconds": cycles[-1]["elapsed_seconds"],
                          "summary_usage": cycles[-1]["summary_usage"]}), flush=True)
        if refs != {"docs/alpha.md", "docs/beta.md"}:
            raise RuntimeError(f"file index lost at cycle {cycle + 1}")
    choice = turn("Which previously read document is the authoritative source for the current Project Atlas owner? Give its path only.", real=True)
    answer_choice = choice.get("answer", "")
    owner.write_text("Project Atlas owner: Nila. This is the authoritative owner source.\n")
    current_hash = hashlib.sha256(owner.read_bytes()).hexdigest()
    final = turn("What is the current owner in docs/alpha.md? Give the owner and file path.", real=True)
    refresh = final.get("file_refresh", [])
    if args.direct_endpoint:
        with urllib.request.urlopen(args.direct_endpoint.rstrip("/") + "/props", timeout=10) as response:
            props = json.load(response)
        after = {"data": before["data"],
                 "direct_identity": {"model_path": props.get("model_path"),
                                     "total_slots": props.get("total_slots")}}
    else:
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
        "runtime_identity_unchanged": before == after,
    }
    output = {"fixture": "live-file-pointer-compaction-cycles",
              "model": args.model, "route": args.route, "actual_context": match[0]["context_length"],
              "provider_mode": "direct" if args.direct_endpoint else "gateway_ready",
              "context_mode": args.context_mode,
              "filler_target_ratio": args.filler_target_ratio,
              "simulated_context": args.simulated_context if args.context_mode == "scaled" else None,
              "checks": checks,
              "cycles": cycles, "choice": answer_choice, "final_answer": final.get("answer"),
              "file_refresh": refresh, "choice_run_id": choice.get("run", {}).get("run_id"),
              "final_run_id": parent}
    (root / "receipt.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps({"model": args.model, "checks": checks, "choice": answer_choice,
                      "final_answer": final.get("answer"), "receipt": str(root / "receipt.json")}))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    started = time.monotonic()
    try:
        exit_code = main()
    except Exception as exc:
        if OUTPUT_ROOT is not None:
            (OUTPUT_ROOT / "terminal.json").write_text(json.dumps({
                "status": "failed", "exit_code": 1,
                "error": type(exc).__name__, "message": str(exc),
                "finished_at": datetime.now(timezone.utc).isoformat(),
                "elapsed_seconds": round(time.monotonic() - started, 2),
            }, indent=2) + "\n")
        raise
    if OUTPUT_ROOT is not None:
        (OUTPUT_ROOT / "terminal.json").write_text(json.dumps({
            "status": "passed" if exit_code == 0 else "failed",
            "exit_code": exit_code,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "elapsed_seconds": round(time.monotonic() - started, 2),
        }, indent=2) + "\n")
    raise SystemExit(exit_code)
