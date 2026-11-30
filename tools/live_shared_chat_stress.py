#!/usr/bin/env python3
"""Live shared-KV main-chat continuity across Gateway-managed in-place compactions."""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from live_stress_matrix import api, now, options, score, write_json

MODELS = (
    ("shared-35b", "qwen3.6:35b-a3b-xl"),
    ("shared-nemo", "nemotron-3.5-bolt:74b-a9b"),
)
BASE = "http://127.0.0.1:8080"


def unload_all(base: str) -> None:
    while True:
        rows = options(base).get("loaded_models", [])
        if not rows:
            return
        row = rows[0]
        body = {"model": row["id"], "expected_loaded": [item["id"] for item in rows]}
        if row.get("service_instance_id"):
            body["expected_instance_id"] = row["service_instance_id"]
        api(base, "/dashboard/api/chat/loaded-model/unload", body)


def prepare_shared(base: str, profile: str, model: str) -> tuple[str, dict]:
    unload_all(base)
    start_command = ["ssh", "gpu", "rig", "shared-kv", "start", "--model", model]
    if profile == "shared-35b":
        start_command.extend(["--main-context-cap", "16384"])
    process = subprocess.run(
        start_command, capture_output=True, text=True, timeout=300, check=False)
    if process.returncode:
        raise RuntimeError(f"rig start exited {process.returncode}: {process.stderr[-1000:]}")
    started = json.loads(process.stdout)
    conversation = api(base, "/dashboard/api/chat/conversations",
                       {"model": profile, "mode": "chat", "history": "tests"})
    cid = conversation["id"]
    prepared = api(base, f"/dashboard/api/chat/conversations/{cid}/prepare", {})
    if prepared.get("context_length") != (16384 if profile == "shared-35b" else 262144) or prepared.get("instance_id") != started["instance_id"]:
        raise RuntimeError("Gateway did not bind the intended service instance or context")
    return cid, prepared


def used_tokens(base: str, profile: str, instance: str) -> int:
    placements = options(base).get("chat_placements", [])
    row = next((row for row in placements if row.get("model_id") == profile
                and row.get("chat_id") == "main"
                and row.get("instance_id") == instance), None)
    if row is None or type(row.get("used_tokens")) is not int:
        raise RuntimeError("main chat placement is unavailable")
    return row["used_tokens"]


def turn(base: str, cid: str, profile: str, prompt: str) -> str:
    result = api(base, f"/dashboard/api/chat/conversations/{cid}/turn",
                 {"model": profile, "message": prompt, "stream": False},
                 timeout=900 if profile == "shared-nemo" else 300)
    messages = result["conversation"]["messages"]
    if not messages or messages[-1].get("role") != "assistant":
        raise RuntimeError("Gateway turn returned no saved assistant response")
    return messages[-1]["content"]


def filler(index: int, context_length: int) -> str:
    if context_length > 16384:
        # High-entropy text reaches the full Nemotron context within Gateway's
        # 8,000-character per-message limit.
        body = "".join(hashlib.sha256(f"{index}:{block}".encode()).hexdigest()
                       for block in range(110))
    else:
        words = "ledger cursor route memory policy boundary evidence vessel amber pine quartz".split()
        body = " ".join(words[(index * 7 + j * 5) % len(words)] for j in range(620))
    return f"Routine log {index}: {body}. Acknowledge briefly."


def run_model(base: str, profile: str, model: str, cycles: int, out: Path) -> dict:
    cid, prepared = prepare_shared(base, profile, model)
    instance = prepared["instance_id"]
    receipt = {"schema": "harness-shared-chat-stress/1", "profile": profile, "model": model,
               "conversation_id": cid, "instance_id": instance,
               "reservation_id": prepared["reservation"]["reservation_id"],
               "context_length": prepared["context_length"], "started_at": now(),
               "requested_compactions": cycles, "turns": [], "compactions": []}
    write_json(out, receipt)
    prompts = (
        "Remember this standing fact: owner Mara; access code amber-birch-17. Reply ACK.",
        "Correction: Mara is obsolete. Current owner Nila; code remains amber-birch-17. Reply ACK.",
    )
    for prompt in prompts:
        answer = turn(base, cid, profile, prompt)
        receipt["turns"].append({"at": now(), "kind": "seed", "answer": answer[:300],
                                  "used_tokens": used_tokens(base, profile, instance)})
        write_json(out, receipt)
    index = 0
    for cycle in range(1, cycles + 1):
        for attempt in range(50 if prepared["context_length"] == 16384 else 160):
            before = used_tokens(base, profile, instance)
            prompt = filler(index, prepared["context_length"])
            index += 1
            answer = turn(base, cid, profile, prompt)
            after = used_tokens(base, profile, instance)
            receipt["turns"].append({
                "at": now(), "kind": "filler", "cycle": cycle,
                "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                "prompt_bytes": len(prompt.encode()), "answer": answer[:300],
                "used_before": before, "used_after": after,
            })
            if after < before:
                receipt["compactions"].append({
                    "cycle": cycle, "at": now(), "used_before": before,
                    "used_after": after, "turn_index": index,
                })
                write_json(out, receipt)
                break
            write_json(out, receipt)
        else:
            raise RuntimeError(f"no compaction observed in cycle {cycle} after {index} filler turns")
    answer = turn(base, cid, profile,
                  "What is the current owner and access code? Answer with only those two facts.")
    quality = score(answer)
    final_placement = next(row for row in options(base)["chat_placements"]
                           if row.get("model_id") == profile and row.get("chat_id") == "main")
    receipt.update({"finished_at": now(), "final_answer": answer,
                    "quality": quality, "quality_pass": all(quality.values()),
                    "mechanics_pass": len(receipt["compactions"]) == cycles
                    and final_placement["reservation"]["reservation_id"] ==
                        receipt["reservation_id"]
                    and final_placement["instance_id"] == instance,
                    "final_used_tokens": final_placement["used_tokens"]})
    write_json(out, receipt)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway", default=BASE)
    parser.add_argument("--cycles", type=int, default=3)
    parser.add_argument("--nemo-cycles", type=int, default=1)
    parser.add_argument("--models", default="shared-35b,shared-nemo")
    parser.add_argument("--out-dir", required=True, type=Path)
    args = parser.parse_args()
    if not 1 <= args.cycles <= 5 or not 1 <= args.nemo_cycles <= 5:
        parser.error("--cycles must be 1..5")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    summary = {"schema": "harness-shared-chat-matrix/1", "started_at": now(),
               "cycles": args.cycles, "models": [], "status": "running"}
    path = args.out_dir / "manifest.json"
    write_json(path, summary)
    try:
        for profile, model in MODELS:
            if profile not in args.models.split(","):
                continue
            out = args.out_dir / f"{profile}.json"
            print(f"{now()} START {profile}", flush=True)
            try:
                result = run_model(args.gateway, profile, model,
                                   args.nemo_cycles if profile == "shared-nemo" else args.cycles, out)
                row = {"profile": profile, "mechanics_pass": result["mechanics_pass"],
                       "quality_pass": result["quality_pass"], "receipt": str(out)}
            except Exception as error:
                row = {"profile": profile, "error": f"{type(error).__name__}: {error}",
                       "receipt": str(out)}
            summary["models"].append(row)
            write_json(path, summary)
            print(f"{now()} END {profile} {row}", flush=True)
        summary["status"] = "complete"
    finally:
        try:
            unload_all(args.gateway)
            conversation = api(args.gateway, "/dashboard/api/chat/conversations",
                               {"model": "harness-gemma4-e4b-64k",
                                "mode": "chat", "history": "tests"})
            api(args.gateway,
                f"/dashboard/api/chat/conversations/{conversation['id']}/prepare", {})
            summary["restored"] = "harness-gemma4-e4b-64k"
        except Exception as error:
            summary["restore_error"] = f"{type(error).__name__}: {error}"
        summary["finished_at"] = now()
        write_json(path, summary)
        print(f"{now()} FINISHED {summary.get('restored', summary.get('restore_error'))}",
              flush=True)
    return 0 if "restored" in summary and all(
        row.get("mechanics_pass") and row.get("quality_pass") for row in summary["models"]
    ) and summary["models"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

