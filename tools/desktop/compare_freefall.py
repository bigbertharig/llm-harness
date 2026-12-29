"""Live model comparison on the private B1 fixture. Run only with explicit model authorization."""

import argparse
import asyncio
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve()
TOOLS = ["desktop_observe", "desktop_type", "desktop_click", "desktop_stop"]
TEXT = "Bertha 27"


def fixture(receipt, vision):
    import freefall_local as ff
    from PIL import Image, ImageDraw, ImageFont

    ff.verify_source()
    goal = "".join(secrets.choice("23456789") for _ in range(5)) if vision else TEXT
    instance = secrets.token_hex(5)
    start = time.monotonic()

    class ChallengeWindow(ff.Window):
        def render(self):
            base = Image.open(io.BytesIO(super().render()))
            out = Image.new("RGB", (320, 172), "white")
            out.paste(base)
            font = ImageFont.truetype(
                str(Path(os.environ["SystemRoot"]) / "Fonts" / "consolab.ttf"), 32
            )
            ImageDraw.Draw(out).text(
                (10, 112), "CODE: " + goal, font=font, fill="black"
            )
            buffer = io.BytesIO()
            out.save(buffer, format="PNG")
            return buffer.getvalue()

    class Recorded(ff.Session):
        async def call(self, name, args):
            entry = dict(
                instance=instance,
                tool=name,
                ms=round(1000 * (time.monotonic() - start)),
            )
            try:
                result = await super().call(name, args)
                entry.update(ok=True, revision=self.revision)
                if name == "desktop_observe":
                    entry.update(
                        match=result["text"] == goal, checked=result["checked"]
                    )
                return result
            except BaseException:
                entry["ok"] = False
                raise
            finally:
                with receipt.open("a", encoding="utf8") as stream:
                    print(json.dumps(entry), file=stream)

    ff.Window, ff.Session = ChallengeWindow, Recorded
    asyncio.run(ff.serve(vision))


def score(events):
    # Never join evidence across restarted processes. Require a final readback and explicit stop.
    if not events or len({e["instance"] for e in events}) != 1:
        return False
    rows = [e for e in events if e["ok"]]
    if (
        len(rows) < 5
        or rows[0]["tool"] != "desktop_observe"
        or rows[-1]["tool"] != "desktop_stop"
    ):
        return False
    final = rows[-2]
    return (
        final["tool"] == "desktop_observe"
        and final["match"]
        and final["checked"]
        and all(any(e["tool"] == tool for e in rows) for tool in TOOLS)
    )


def task_prompt(vision):
    return (
        "This is a local disposable form test. Use ONLY the fixture MCP tools. "
        "First use desktop_observe. "
        + (
            "Read the five digits after CODE in the returned PNG. Type just those digits into the field. "
            if vision
            else f'This is text-only. No image is expected. Use the structured observation. Type exactly "{TEXT}" into the field, without quotes. '
        )
        + "Click the confirmed checkbox once. Use the latest revision for each action. "
        "Observe again to verify the text and checked state, then call desktop_stop. "
        "Respond with PASS or FAIL only. Do not use shell, files, other tools or other agents. "
        + (
            "If the fixture or image is unavailable report FAIL."
            if vision
            else "If the fixture is unavailable report FAIL."
        )
    )


def pending(models, checkpoint):
    passed = set()
    if checkpoint:
        for row in json.loads(checkpoint.read_text(encoding="utf8")):
            if row["verified"] is True and row["exit_code"] == 0:
                passed.add(row["case"])
    return [
        (model, vision)
        for model in dict.fromkeys(models)
        for vision in (False, True)
        if model + ("-image" if vision else "-text") not in passed
    ]


def run(out, model, vision):
    case = model + ("-image" if vision else "-text")
    receipt = out / (case + ".jsonl")
    if receipt.exists():
        raise FileExistsError(case)
    command = str(Path(sys.executable).resolve())
    args = [str(HERE), "--serve", str(receipt)] + (["--vision"] if vision else [])
    prompt = task_prompt(vision)
    is_gpt = model.startswith("gpt-")
    with tempfile.TemporaryDirectory(prefix="b1-model-") as folder:
        if is_gpt:
            cmd = [
                shutil.which("codex"),
                "exec",
                "--ignore-user-config",
                "--ephemeral",
                "--skip-git-repo-check",
                "--sandbox",
                "read-only",
                "--json",
                "-m",
                model,
                "-c",
                'model_reasoning_effort="low"',
                "-c",
                "features.shell_tool=false",
                "-c",
                "mcp_servers.fixture.command=" + json.dumps(command),
                "-c",
                "mcp_servers.fixture.args=" + json.dumps(args),
                "-c",
                'mcp_servers.fixture.default_tools_approval_mode="approve"',
                "-c",
                "mcp_servers.fixture.startup_timeout_sec=25",
                prompt,
            ]
        else:
            config = {"mcpServers": {"fixture": {"command": command, "args": args}}}
            cmd = [
                shutil.which("claude"),
                "-p",
                "--model",
                model,
                "--output-format",
                "json",
                "--no-session-persistence",
                "--strict-mcp-config",
                "--no-chrome",
                "--disable-slash-commands",
                "--setting-sources",
                "",
                "--permission-mode",
                "dontAsk",
                "--tools",
                "",
                "--allowedTools",
                ",".join("mcp__fixture__" + t for t in TOOLS),
                "--mcp-config",
                json.dumps(config),
                "--",
                prompt,
            ]
        t = time.monotonic()
        status = None
        diagnostics = []
        actual = None
        try:
            proc = subprocess.run(
                cmd,
                cwd=folder,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=145,
                encoding="utf8",
                errors="replace",
            )
            status = proc.returncode
            for line in proc.stdout.splitlines():
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(item, dict):
                    continue
                if item.get("modelUsage"):
                    actual = list(item["modelUsage"])
                if item.get("type") == "error" or item.get("is_error"):
                    diagnostics.append("provider_error")
            for word in [
                "rate limit",
                "not logged in",
                "not supported",
                "not found",
                "invalid config",
                "unauthorized",
                "permission denied",
                "usage limit",
                "failed to start",
                "timed out",
            ]:
                if word in (proc.stdout + " " + proc.stderr).lower():
                    diagnostics.append(word)
        except subprocess.TimeoutExpired:
            diagnostics.append("timeout")
        except OSError as exc:
            diagnostics.append(type(exc).__name__)
        elapsed = round(time.monotonic() - t, 2)
    events = (
        [json.loads(l) for l in receipt.read_text().splitlines()]
        if receipt.exists()
        else []
    )
    result = dict(
        case=case,
        reported_models=actual,
        elapsed_s=elapsed,
        exit_code=status,
        calls=[e["tool"] for e in events],
        refusals=sum(not e["ok"] for e in events),
        verified=score(events),
        warnings=diagnostics,
    )
    print(json.dumps(result), flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", type=Path)
    parser.add_argument("--vision", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--models", nargs="+")
    parser.add_argument(
        "--resume-from",
        type=Path,
        help="Skip verified cases in a previous summary.json",
    )
    opt = parser.parse_args()
    if opt.serve:
        fixture(opt.serve, opt.vision)
    elif opt.out and opt.models:
        out = opt.out.resolve()
        out.mkdir(parents=True, exist_ok=False)
        rows = []
        cases = pending(opt.models, opt.resume_from)
        for model in dict.fromkeys(opt.models):
            if model not in ("sonnet", "haiku", "gpt-6.2-sol", "gpt-6.3-astra"):
                parser.error("unknown model")
            for vision in (False, True):
                if (model, vision) not in cases:
                    continue
                row = run(out, model, vision)
                rows.append(row)
                (out / "summary.json").write_text(json.dumps(rows, indent=2))
                if not row["calls"] or row["exit_code"] != 0:
                    print(
                        "Holding remaining case for "
                        + model
                        + " after client failure or missing receipt.",
                        flush=True,
                    )
                    break
        print(
            f"Verified {sum(r['verified'] for r in rows)}/{len(rows)} attempted; {len(cases)} planned.",
            flush=True,
        )
        sys.exit(
            0
            if len(rows) == len(cases)
            and all(r["verified"] and r["exit_code"] == 0 for r in rows)
            else 1
        )
    else:
        parser.error("provide --out and --models")
