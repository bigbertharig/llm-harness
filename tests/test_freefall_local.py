"""Exercise the native fixture through a real MCP subprocess. No model credentials."""

import asyncio
import base64
import hashlib
import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "tools" / "desktop" / "freefall_local.py"
sys.path.insert(0, str(SERVER.parent))


class Registry(unittest.TestCase):
    def test_prompt_modes_and_checkpoint(self):
        import compare_freefall as runner
        import tempfile

        self.assertIn("No image is expected", runner.task_prompt(False))
        self.assertNotIn("or image is unavailable", runner.task_prompt(False))
        self.assertIn("or image is unavailable", runner.task_prompt(True))
        models = ["sonnet", "haiku", "gpt-6.2-sol"]
        cases = runner.pending(models, None)
        self.assertEqual(len(cases), 6)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "summary.json"
            rows = [
                dict(
                    case=m + ("-image" if v else "-text"),
                    exit_code=0,
                    verified=(m, v) != ("gpt-6.2-sol", False),
                )
                for m, v in cases
            ]
            path.write_text(json.dumps(rows))
            self.assertEqual(runner.pending(models, path), [("gpt-6.2-sol", False)])
            rows[0]["exit_code"] = 1
            path.write_text(json.dumps(rows))
            self.assertEqual(len(runner.pending(models, path)), 2)

    def test_candidate_only(self):
        tools = ROOT / "tools"
        registry = json.loads((tools / "tool_registry.json").read_text())
        self.assertEqual(registry["surfaces"]["freefall_local"]["status"], "candidate")
        catalog = json.loads((tools / "dashboard_tool_catalog.json").read_text())
        self.assertNotIn("freefall_local", catalog["servers"])


@unittest.skipUnless(sys.platform == "win32", "Windows fixture")
class Qualification(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        import importlib.util

        if not importlib.util.find_spec("freefall"):
            self.skipTest("Install the pinned optional Freefall environment")

    async def test_real_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        params = StdioServerParameters(
            command=sys.executable, args=[str(SERVER), "--fixture"]
        )
        async with (
            asyncio.timeout(25),
            stdio_client(params) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()
            tools = (await client.list_tools()).tools
            registry = json.loads((ROOT / "tools/tool_registry.json").read_text())
            self.assertEqual(
                [x.name for x in tools],
                [x["name"] for x in registry["surfaces"]["freefall_local"]["tools"]],
            )

            async def ok(name, **args):
                result = await client.call_tool("desktop_" + name, args)
                self.assertFalse(result.isError, result.content)
                self.assertEqual([part.type for part in result.content], ["text"])
                return result.structuredContent

            async def deny(name, **args):
                self.assertTrue(
                    (await client.call_tool("desktop_" + name, args)).isError
                )

            self.assertEqual((await ok("observe"))["text"], "")
            for key in (
                "provider",
                "decider",
                "model",
                "mode",
                "hwnd",
                "command",
                "url",
            ):
                await deny("type", revision=0, text="no", **{key: "override"})
            await deny("type", revision=0, text="foo\nclick 88 74")
            await deny("type", revision=True, text="no")
            await deny("type", revision=0, text="x" * 121)
            await deny("click", revision=0, target="other")
            await deny("act", lines=["click 88 74"])
            self.assertEqual((await ok("observe"))["revision"], 0)
            value = 'B1 "local" \\ ok'
            typed = await ok("type", revision=0, text=value)
            self.assertEqual(typed["after"]["text"], value)
            await deny("click", revision=0, target="confirmed")
            click = await ok("click", revision=1, target="confirmed")
            self.assertTrue(click["verified"] and click["after"]["checked"])
            self.assertFalse(click["before"]["checked"])
            self.assertEqual(click["events"], ["mouse_move", "mouse_down", "mouse_up"])
            self.assertEqual((await ok("observe"))["revision"], 2)
            self.assertTrue((await ok("stop"))["stopped"])
            await deny("type", revision=2, text="after stop")
            await deny("observe")

    async def test_vision_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from PIL import Image

        params = StdioServerParameters(
            command=sys.executable, args=[str(SERVER), "--fixture", "--images"]
        )
        async with (
            asyncio.timeout(25),
            stdio_client(params) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()

            async def observe():
                reply = await client.call_tool("desktop_observe", {})
                self.assertFalse(reply.isError, reply.content)
                image = reply.content[1]
                self.assertEqual(image.mimeType, "image/png")
                raw = base64.b64decode(image.data, validate=True)
                self.assertEqual(
                    hashlib.sha256(raw).hexdigest(),
                    reply.structuredContent["image_sha256"],
                )
                with Image.open(io.BytesIO(raw)) as frame:
                    self.assertEqual(frame.size, (320, 112))
                    return frame.convert("RGB")

            before = await observe()
            await client.call_tool(
                "desktop_type", {"revision": 0, "text": "Harness B1"}
            )
            typed = await observe()
            await client.call_tool(
                "desktop_click", {"revision": 1, "target": "confirmed"}
            )
            clicked = await observe()
            self.assertNotEqual(
                before.crop((8, 8, 312, 40)).tobytes(),
                typed.crop((8, 8, 312, 40)).tobytes(),
            )
            self.assertNotEqual(
                typed.crop((8, 56, 168, 92)).tobytes(),
                clicked.crop((8, 56, 168, 92)).tobytes(),
            )

    async def test_deadline_and_stop(self):
        import freefall_local as f

        f.verify_source()
        w = f.Window()
        self.addCleanup(w.close)
        t = [0]
        session = f.Session(w, seconds=1, now=lambda: t[0])
        t[0] = 1
        with self.assertRaises(RuntimeError):
            await session.call("desktop_type", {"revision": 0, "text": "late"})
        self.assertEqual(w.state()["text"], "")
        session = f.Session(w)
        task = asyncio.create_task(
            session.call("desktop_click", {"revision": 0, "target": "confirmed"})
        )
        await asyncio.sleep(0)
        await session.call("desktop_stop", {})
        with self.assertRaises(RuntimeError):
            await task
        self.assertFalse(w.state()["checked"])

    async def test_missing_readback_stops(self):
        import freefall_local as f

        w = f.Window()
        self.addCleanup(w.close)
        w.post = lambda event: None
        session = f.Session(w)
        with self.assertRaises(RuntimeError):
            await session.call("desktop_type", {"revision": 0, "text": "lost"})
        self.assertTrue(session.executor.killswitch.stopped)


if __name__ == "__main__":
    unittest.main()
