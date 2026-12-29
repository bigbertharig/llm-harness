"""Local B1 qualification. Only the private controls created here can receive events."""

import argparse
import asyncio
import base64
import hashlib
import io
import json
import time
from importlib.metadata import version
from importlib.util import find_spec
from pathlib import Path

from freefall.act.executor import Executor
from freefall.clock import SessionClock
from freefall.commands import Command, parse_line, quote
from freefall.types import Frame
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import ImageContent, TextContent, Tool

PIN = "a85dec96ac00fbbd59b36a1f308a3b57c9a1c16a"
WIDTH, HEIGHT = 320, 112
LIMIT = 120


def verify_source():
    """Detect a same-version wheel from a different revision before serving."""
    root = Path(find_spec("freefall").origin).parent
    digest = hashlib.sha256()
    for file in sorted(root.rglob("*.py")):
        src = file.read_bytes().replace(b"\r\n", b"\n")
        digest.update(
            file.relative_to(root).as_posix().encode()
            + b"\0"
            + hashlib.sha256(src).digest()
        )
    if (
        version("freefall") != "0.3.1"
        or digest.hexdigest()
        != "abce0359816ed923ad337e01b761e7abb5ffa208349332b4598b45b4e90edcf6"
    ):
        raise RuntimeError(f"Install Freefall from {PIN}")


class Window:
    """Real native controls, never activated. No global SendInput, clipboard or screen access."""

    max_type_chars = LIMIT

    def __init__(self):
        import win32con as w
        import win32gui as gui

        self.gui, self.w = gui, w
        self.root = gui.CreateWindow(
            "Static", "Harness B1", w.WS_POPUP, 0, 0, WIDTH, HEIGHT, 0, 0, 0, None
        )
        try:
            child = w.WS_CHILD | w.WS_VISIBLE
            self.edit = gui.CreateWindow(
                "Edit",
                "",
                child | w.WS_BORDER | w.ES_AUTOHSCROLL,
                8,
                8,
                304,
                32,
                self.root,
                1,
                0,
                None,
            )
            self.box = gui.CreateWindow(
                "Button",
                "Confirmed",
                child | w.BS_AUTOCHECKBOX,
                8,
                56,
                160,
                36,
                self.root,
                2,
                0,
                None,
            )
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.root:
            self.gui.DestroyWindow(self.root)
            self.root = None

    def state(self):
        if not self.root or any(
            self.gui.GetParent(c) != self.root for c in (self.edit, self.box)
        ):
            raise RuntimeError("fixture closed")
        return {
            "text": self.gui.GetWindowText(self.edit),
            "checked": bool(self.gui.SendMessage(self.box, self.w.BM_GETCHECK, 0, 0)),
        }

    def render(self):
        """Ask just the two owned controls to paint. Never read desktop pixels."""
        import win32ui
        from PIL import Image

        self.state()
        canvas = Image.new("RGB", (WIDTH, HEIGHT), "white")
        for handle, pos, size in [
            (self.edit, (8, 8), (304, 32)),
            (self.box, (8, 56), (160, 36)),
        ]:
            dc_handle = self.gui.GetDC(handle)
            src = dc = bmp = old = None
            try:
                src = win32ui.CreateDCFromHandle(dc_handle)
                dc = src.CreateCompatibleDC()
                bmp = win32ui.CreateBitmap()
                bmp.CreateCompatibleBitmap(src, *size)
                old = dc.SelectObject(bmp)
                dc.FillSolidRect((0, 0, *size), 0xFFFFFF)
                self.gui.SendMessage(
                    handle,
                    self.w.WM_PRINT,
                    dc.GetSafeHdc(),
                    self.w.PRF_CLIENT | self.w.PRF_ERASEBKGND | self.w.PRF_NONCLIENT,
                )
                pixels = Image.frombytes(
                    "RGB", size, bmp.GetBitmapBits(True), "raw", "BGRX"
                )
                if pixels.getcolors(1):
                    raise RuntimeError("control did not render")
                canvas.paste(pixels, pos)
            finally:
                if old is not None:
                    dc.SelectObject(old)
                if dc is not None:
                    dc.DeleteDC()
                if bmp is not None:
                    self.gui.DeleteObject(bmp.GetHandle())
                self.gui.ReleaseDC(handle, dc_handle)
        out = io.BytesIO()
        canvas.save(out, "PNG")
        return out.getvalue()

    def post(self, event):
        self.state()
        if event.kind == "unicode":
            for ch in event.text:
                self.gui.SendMessage(self.edit, self.w.WM_CHAR, ord(ch), 0)
        elif event.kind in ("mouse_move", "mouse_down", "mouse_up"):
            if not (
                8 <= event.x < 168 and 56 <= event.y < 92 and event.button == "left"
            ):
                raise ValueError("outside fixture control")
            if event.kind == "mouse_up":
                self.gui.SendMessage(self.box, self.w.BM_CLICK, 0, 0)
        else:
            raise ValueError("unsupported event")


def tool(name, description, **fields):
    return Tool(
        name=name,
        description=description,
        inputSchema={
            "type": "object",
            "properties": fields,
            "required": list(fields),
            "additionalProperties": False,
        },
    )


REV = {"type": "integer", "minimum": 0}
TOOLS = [
    tool(
        "desktop_observe",
        "Read the disposable form. Use its current revision for each action.",
    ),
    tool(
        "desktop_type",
        "Append printable ASCII to the disposable text field, 120 characters total.",
        revision=REV,
        text={
            "type": "string",
            "minLength": 1,
            "maxLength": LIMIT,
            "pattern": "^[ -~]+$",
        },
    ),
    tool(
        "desktop_click",
        "Toggle Confirmed in the disposable form.",
        revision=REV,
        target={"type": "string", "enum": ["confirmed"]},
    ),
    tool(
        "desktop_stop",
        "Permanently stop this session. Restart the local process to reset.",
    ),
]


class Session:
    def __init__(self, window, seconds=180, now=time.monotonic):
        self.window = window
        self.now = now
        self.deadline = now() + seconds
        self.executor = Executor(window, SessionClock(), live=True)
        self.revision = 0
        self.lock = asyncio.Lock()

    def stop(self, reason):
        self.executor.killswitch.trigger(reason)

    def check(self):
        if self.now() >= self.deadline:
            self.stop("expired")
        if self.executor.killswitch.stopped:
            raise RuntimeError("session stopped")

    async def call(self, name, args):
        spec = next((t for t in TOOLS if t.name == name), None)
        if (
            not spec
            or type(args) is not dict
            or set(args) != set(spec.inputSchema["properties"])
        ):
            raise ValueError("invalid arguments")
        if name == "desktop_stop":
            self.stop("requested")
            return {"stopped": True}
        async with self.lock:
            self.check()
            before = self.window.state()
            if name == "desktop_observe":
                return {
                    "revision": self.revision,
                    "target": "disposable-form",
                    **before,
                }
            if type(args["revision"]) is not int or args["revision"] != self.revision:
                raise ValueError("stale revision")
            if self.revision >= 32:
                self.stop("action limit")
                raise RuntimeError("action limit")
            expected = dict(before)
            if name == "desktop_type":
                text = args["text"]
                if (
                    not isinstance(text, str)
                    or not text
                    or not text.isascii()
                    or not text.isprintable()
                ):
                    raise ValueError("invalid text")
                expected["text"] += text
                if len(expected["text"]) > LIMIT:
                    raise ValueError("text too long")
                line = "type " + quote(text)
            else:
                if args["target"] != "confirmed":
                    raise ValueError("invalid target")
                expected["checked"] = not expected["checked"]
                line = "click 88 74"
            cmd = parse_line(line, width=WIDTH, height=HEIGHT)
            if not isinstance(cmd, Command) or cmd.verb != name.removeprefix(
                "desktop_"
            ):
                raise ValueError("unsupported command")
            if cmd.verb == "type" and cmd.args["text"] != text:
                raise ValueError("text did not round trip")
            self.check()
            frame = Frame(b"", WIDTH, HEIGHT, 0, seq=self.revision)
            try:
                async with asyncio.timeout(min(2, self.deadline - self.now())):
                    result = await self.executor.execute(cmd, frame)
                self.check()
                after = self.window.state()
                if result.error or not result.events or after != expected:
                    raise RuntimeError("unverified action")
            except BaseException:
                self.stop("outcome uncertain")
                raise
            self.revision += 1
            return {
                "revision": self.revision,
                "verified": True,
                "events": [e.kind for e in result.events],
                "before": before,
                "after": after,
            }


async def serve(images):
    server = Server("harness-freefall-local")
    window = Window()
    session = Session(window)

    @server.list_tools()
    async def tools():
        return TOOLS

    @server.call_tool()
    async def call(name, arguments):
        try:
            result = await session.call(name, arguments)
            if images and name == "desktop_observe":
                raw = window.render()
                result["image_sha256"] = hashlib.sha256(raw).hexdigest()
                return (
                    [
                        TextContent(type="text", text=json.dumps(result)),
                        ImageContent(
                            type="image",
                            mimeType="image/png",
                            data=base64.b64encode(raw).decode(),
                        ),
                    ],
                    result,
                )
            return result
        except Exception:
            raise ValueError(
                "Action refused or unverified. Observe again or restart the fixture."
            ) from None

    try:
        async with stdio_server() as streams:
            await server.run(*streams, server.create_initialization_options())
    finally:
        session.stop("disconnected")
        window.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", action="store_true", required=True)
    parser.add_argument(
        "--images", action="store_true", help="Include fixture-only PNGs"
    )
    options = parser.parse_args()
    verify_source()
    asyncio.run(serve(options.images))
