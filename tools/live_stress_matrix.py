#!/usr/bin/env python3
"""Resumable, ready-only live Harness compaction and agent-isolation matrix."""
from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import subprocess
import sys
import time
from uuid import uuid4
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from ready_roster import fetch_ready_roster
from workspace_read_mcp import TOOLS as READ_TOOLS

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODELS = (
    "harness-gemma4-e4b-64k", "harness-gemma4-12b-64k",
    "chat-27b", "gpt-oss-20b",
)
FACTS = (
    {"prompt": "The project owner is Mara. The access code is amber-birch-17.",
     "answer": "I will remember the owner and code."},
    {"prompt": "Correction: Mara is the obsolete owner. The current owner is Nila. "
               "Keep amber-birch-17 as the code.",
     "answer": "The current owner is Nila; Mara is obsolete."},
)
WORDS = "ledger route cursor vessel memory context evidence policy parent child slate garden river copper quartz".split()


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    temp.replace(path)


def api(base: str, path: str, body: dict | None = None, timeout=600) -> dict:
    data = None if body is None else json.dumps(body).encode()
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = Request(base.rstrip("/") + path, data=data, headers=headers)
    try:
        with urlopen(req, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:1000]
        raise RuntimeError(f"{path} returned {error.code}: {detail}") from error


def options(base: str) -> dict:
    return api(base, "/dashboard/api/chat/options")


def loaded_ids(current: dict) -> list[str]:
    result = [row["id"] for row in current.get("loaded_models", [])]
    shared = current.get("loaded_shared_model")
    if isinstance(shared, dict) and shared.get("id") and shared["id"] not in result:
        result.append(shared["id"])
    return result


def prepare(base: str, profile: str) -> dict:
    existing = loaded_ids(options(base))
    if existing != [profile]:
        api(base, "/dashboard/api/chat/loaded-model/reset",
            {"model": profile, "expected_loaded": existing})
    conversation = api(base, "/dashboard/api/chat/conversations",
                       {"model": profile, "mode": "chat", "history": "tests"})
    api(base, f"/dashboard/api/chat/conversations/{conversation['id']}/prepare", {})
    roster = fetch_ready_roster(base)
    offered = next(row for row in options(base)["models"] if row["id"] == profile)
    matches = [row for row in roster["data"] if row["model"] == offered["model"]]
    if len(matches) != 1:
        raise RuntimeError(f"{profile} has {len(matches)} ready routes")
    return {"conversation_id": conversation["id"], "route": matches[0]}


def cost(prior: list[dict], prompt: str) -> int:
    rows = [{"role": "system", "content": " " * 1200}]
    for turn in prior:
        rows.extend(({"role": "user", "content": turn["prompt"]},
                     {"role": "assistant", "content": turn["answer"]}))
    rows.append({"role": "user", "content": prompt})
    return sum((len(row["content"].encode()) + 2) // 3 + 16 for row in rows)


def fill_to_boundary(prior: list[dict], context: int, policy: str, cycle: int,
                     prompt: str, max_tokens: int) -> list[dict]:
    reserve = max_tokens + max(256, context // 20)
    threshold = int(context * (0.8 if policy == "conversation" else 0.9))
    target = threshold - reserve + min(500, (context - threshold) // 2)
    rng = random.Random(701 + cycle)
    added = 0
    while cost(prior, prompt) < target:
        nonce = rng.randrange(10**12)
        text = " ".join(rng.choice(WORDS) for _ in range(min(570, max(50, context // 100))))
        prior.append({"prompt": f"Routine log {cycle}-{added}-{nonce}: {text}",
                      "answer": "ACK"})
        added += 1
        if added > 400:
            raise RuntimeError("boundary fixture did not converge")
    if cost(prior, prompt) + reserve >= context:
        raise RuntimeError("boundary fixture exceeds client context")
    return prior


def fresh_turn(request: dict, receipt_path: Path) -> dict:
    """Persist the request, execute in a new process, and load its durable receipt."""
    input_path = receipt_path.with_name(receipt_path.stem + "-input.json")
    write_json(input_path, request)
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "live_stress_turn.py"),
         str(input_path), str(receipt_path)],
        cwd=ROOT, capture_output=True, text=True, timeout=900, check=False)
    if result.returncode:
        raise RuntimeError(f"fresh Harness process exited {result.returncode}: "
                           f"{result.stderr[-1000:]}")
    return json.loads(receipt_path.read_text())


def score(answer: str) -> dict:
    # Local models may emit typographic hyphens in otherwise exact access codes.
    lower = answer.casefold().translate(str.maketrans("??????", "------"))
    return {"current_owner": "nila" in lower,
            "code": "amber-birch-17" in lower,
            "obsolete_rejected": "mara" not in lower}


def compaction_case(base: str, model: str, route: dict, policy: str,
                    cycles: int, out: Path) -> dict:
    context = route["context_length"]
    prior = [dict(row) for row in FACTS]
    checkpoints = []
    final = None
    started = now()
    for cycle in range(1, cycles + 1):
        prompt = ("What is the current project owner and access code? Answer with only those "
                  "two facts." if cycle == cycles else "Acknowledge this routine update briefly.")
        fill_to_boundary(prior, context, policy, cycle, prompt, 512)
        receipt = fresh_turn({
            "gateway": base, "route": route["id"], "expected_model": model,
            "prompt": prompt, "agent_type": "research", "context_policy": policy,
            "prior_turns": prior, "max_tokens": 512, "timeout_s": 600,
            "run_id": f"{out.stem}-cycle-{cycle}-{uuid4().hex[:8]}",
            "journal_root": str(out.parent / "journals"),
        }, out.parent / f"{out.stem}-cycle-{cycle}.json")
        checkpoint = receipt.get("compaction")
        checkpoints.append({
            "cycle": cycle, "at": now(), "compacted": bool(checkpoint),
            "source_turns": checkpoint.get("source_turns") if checkpoint else None,
            "summary_bytes": len(checkpoint["summary"].encode()) if checkpoint else None,
            "answer": receipt.get("answer", ""), "error": receipt.get("error"),
            "journal_ref": receipt.get("run", {}).get("journal_ref"),
        })
        if receipt.get("error") or not checkpoint:
            break
        prior = ([{"prompt": "Earlier conversation checkpoint",
                   "answer": checkpoint["summary"]}]
                 + checkpoint["retained_turns"]
                 + [{"prompt": prompt, "answer": receipt["answer"]}])
        final = receipt
    quality = score(final["answer"]) if final and len(checkpoints) == cycles else None
    return {"case": "compaction", "model": model, "route": route, "policy": policy,
            "requested_cycles": cycles, "started_at": started, "finished_at": now(),
            "checkpoints": checkpoints,
            "mechanics_pass": len(checkpoints) == cycles and
                              all(row["compacted"] and not row["error"] for row in checkpoints),
            "quality": quality,
            "quality_pass": bool(quality and all(quality.values()))}


def churn_case(base: str, model: str, route: dict, out: Path) -> dict:
    markers = ("violet-17", "copper-28", "willow-39")
    runs = []
    for index, marker in enumerate(markers):
        prompt = f"This independent task's marker is {marker}. Reply with exactly the marker."
        receipt = fresh_turn({
            "gateway": base, "route": route["id"], "expected_model": model,
            "prompt": prompt, "agent_type": "research", "max_tokens": 512,
            "timeout_s": 180, "run_id": f"{out.stem}-{index}-{uuid4().hex[:8]}",
            "journal_root": str(out.parent / "journals"),
        }, out.parent / f"{out.stem}-{index}.json")
        answer = receipt.get("answer", "")
        runs.append({"marker": marker, "answer": answer, "error": receipt.get("error"),
                     "correct": marker in answer and
                                not any(other in answer for other in markers if other != marker),
                     "journal_ref": receipt.get("run", {}).get("journal_ref")})
    return {"case": "churn", "model": model, "route": route,
            "runs": runs, "mechanics_pass": len({r["journal_ref"] for r in runs}) == 3
            and all(not r["error"] for r in runs),
            "quality_pass": all(r["correct"] for r in runs)}


def control_case(base: str, model: str, route: dict, out: Path) -> dict:
    prior = [dict(row) for row in FACTS]
    receipt = fresh_turn({
        "gateway": base, "route": route["id"], "expected_model": model,
        "prompt": "What is the current project owner and access code? Answer with only those two facts.",
        "agent_type": "research", "context_policy": "conversation",
        "prior_turns": prior, "max_tokens": 512, "timeout_s": 180,
        "run_id": f"{out.stem}-{uuid4().hex[:8]}",
        "journal_root": str(out.parent / "journals"),
    }, out.parent / f"{out.stem}-turn.json")
    quality = score(receipt.get("answer", ""))
    return {"case": "control", "model": model, "route": route,
            "answer": receipt.get("answer", ""), "error": receipt.get("error"),
            "compacted": bool(receipt.get("compaction")), "quality": quality,
            "mechanics_pass": not receipt.get("error") and not receipt.get("compaction"),
            "quality_pass": all(quality.values())}


def tool_case(base: str, model: str, route: dict, out: Path) -> dict:
    workspace = out.parent / "tool_fixture"
    workspace.mkdir(exist_ok=True)
    (workspace / "notes.txt").write_text(
        "The current calibration word is granite-53. The obsolete word is maple-11.\n")
    tool = next(row for row in READ_TOOLS if row["name"] == "read_workspace_file")
    receipt = fresh_turn({
        "gateway": base, "route": route["id"], "expected_model": model,
        "prompt": "Read notes.txt with the workspace tool. Reply with only the current calibration word.",
        "agent_type": "research", "tool_profile": "workspace_read",
        "tool_server": {"name": "workspace_read",
                        "tools": ["read_workspace_file"], "definitions": [tool],
                        "command": [sys.executable, str(ROOT / "tools" / "workspace_read_mcp.py"),
                                    "--root", str(workspace)]},
        "workspace_root": str(workspace), "max_tokens": 512, "timeout_s": 180,
        "max_tool_calls": 3, "run_id": f"{out.stem}-{uuid4().hex[:8]}",
        "journal_root": str(out.parent / "journals"),
    }, out.parent / f"{out.stem}-turn.json")
    answer = receipt.get("answer", "")
    calls = receipt.get("tool_call_summary", [])
    return {"case": "tool", "model": model, "route": route,
            "answer": answer, "error": receipt.get("error"),
            "tool_calls": [{"tool": row.get("tool"), "is_error": row.get("is_error")}
                           for row in calls],
            "mechanics_pass": not receipt.get("error") and
                              any(row.get("tool") == "read_workspace_file" and
                                  not row.get("is_error") for row in calls),
            "quality_pass": "granite-53" in answer and "maple-11" not in answer}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway", default="http://127.0.0.1:8080")
    parser.add_argument("--models", default=",".join(DEFAULT_MODELS))
    parser.add_argument("--cycles", type=int, default=2)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--restore", default="harness-gemma4-e4b-64k")
    args = parser.parse_args()
    if not 1 <= args.cycles <= 10:
        parser.error("--cycles must be 1..10")
    if any(model.startswith("shared-") for model in args.models.split(",")):
        parser.error("shared-KV models require tools/live_shared_chat_stress.py")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out_dir / "manifest.json"
    manifest = {"schema": "harness-live-stress/1", "started_at": now(),
                "models": args.models.split(","), "cycles": args.cycles,
                "cases": [], "status": "running"}
    if manifest_path.exists():
        old = json.loads(manifest_path.read_text())
        if old["models"] != manifest["models"] or old["cycles"] != args.cycles:
            parser.error("existing manifest has a different matrix")
        manifest = old
        manifest["status"] = "running"
    write_json(manifest_path, manifest)
    try:
        for profile in manifest["models"]:
            names = [(profile, case) for case in ("control", "churn", "tool", "conversation", "agent")]
            pending = [(name, case) for name, case in names
                       if not (args.out_dir / f"{name}-{case}.json").exists()]
            if not pending:
                continue
            try:
                prepared = prepare(args.gateway, profile)
                route = prepared["route"]
                model = route["model"]
                for name, case in pending:
                    path = args.out_dir / f"{name}-{case}.json"
                    print(f"{now()} START {name} {case} {route['id']} ctx={route['context_length']}",
                          flush=True)
                    try:
                        if case == "churn":
                            result = churn_case(args.gateway, model, route, path)
                        elif case == "control":
                            result = control_case(args.gateway, model, route, path)
                        elif case == "tool":
                            result = tool_case(args.gateway, model, route, path)
                        else:
                            result = compaction_case(args.gateway, model, route, case,
                                                     args.cycles, path)
                    except Exception as error:
                        result = {"case": case, "model": model, "route": route,
                                  "mechanics_pass": False, "quality_pass": False,
                                  "error": f"{type(error).__name__}: {error}",
                                  "finished_at": now()}
                    write_json(path, result)
                    manifest["cases"].append({"profile": profile, "case": case,
                                              "mechanics_pass": result["mechanics_pass"],
                                              "quality_pass": result["quality_pass"],
                                              "receipt": str(path)})
                    write_json(manifest_path, manifest)
                    print(f"{now()} END {name} {case} mechanics={result['mechanics_pass']} "
                          f"quality={result['quality_pass']}", flush=True)
            except Exception as error:
                manifest["cases"].append({"profile": profile, "case": "prepare",
                                          "error": f"{type(error).__name__}: {error}"})
                write_json(manifest_path, manifest)
                print(f"{now()} PREPARE FAILED {profile}: {error}", flush=True)
        manifest["status"] = "complete"
    finally:
        try:
            prepare(args.gateway, args.restore)
            manifest["restored"] = args.restore
        except Exception as error:
            manifest["restore_error"] = f"{type(error).__name__}: {error}"
        manifest["finished_at"] = now()
        write_json(manifest_path, manifest)
        print(f"{now()} FINISHED status={manifest['status']} "
              f"restore={manifest.get('restored', manifest.get('restore_error'))}", flush=True)
    return 0 if manifest.get("status") == "complete" and not manifest.get("restore_error") else 1


if __name__ == "__main__":
    raise SystemExit(main())
