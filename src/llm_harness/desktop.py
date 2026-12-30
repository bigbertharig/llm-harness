"""Optional window tools. The operator owns grants. Tools cannot select a target."""

import argparse
import asyncio
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import time
from contextlib import closing, contextmanager
from .screen import Screen, screen_scope
from .tool_client import connect

SCHEMA = "harness-control/1"


def tool(name, description, **fields):
    return dict(
        name=name,
        description=description,
        inputSchema=dict(
            type="object",
            properties=fields,
            required=list(fields),
            additionalProperties=False,
        ),
    )


FRAME = dict(type="string", pattern="^[0-9a-f]{32}$")
PIXEL = dict(type="integer", minimum=0, maximum=8191)
TOOLS = [
    tool(
        "window_observe",
        "Observe the local grant. Each image has its own frame ID and pixel coordinates. One action invalidates the entire observation.",
    ),
    tool(
        "window_click",
        "Click a pixel relative to the selected image using its frame ID. Observe again to verify.",
        frame=FRAME,
        x=PIXEL,
        y=PIXEL,
    ),
    tool(
        "window_type",
        "Send printable ASCII to the granted Windows window. Observe to verify. No passwords.",
        frame=FRAME,
        text=dict(type="string", minLength=1, maxLength=160, pattern="^[ -~]+$"),
    ),
    tool(
        "window_record_start",
        "Start silent MP4 recording of this granted view. Keep its size fixed.",
        frame=FRAME,
    ),
    tool(
        "window_record_stop", "Finalize the current MP4 and return its local filename."
    ),
    tool(
        "window_tab",
        "Switch tabs in the foreground granted browser. Observe again.",
        frame=FRAME,
        direction=dict(type="string", enum=["next", "previous"]),
    ),
    tool(
        "window_prompt",
        "Insert printable Unicode in the focused browser field without submitting. No secrets. Observe again.",
        frame=FRAME,
        text=dict(type="string", minLength=1, maxLength=4096),
    ),
    tool("window_stop", "Revoke the current window grant and discard its frame."),
]


def write_private(path, value):
    import tempfile

    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as out:
        json.dump(value, out)
    os.replace(out.name, path)


class Desktop:
    def __init__(self, root, backend):
        self.path = root / "window-grant.json"
        self.backend = backend
        self.recording = None
        self.lock = threading.Lock()
        self.frames = {}

    def grant(self):
        g = json.loads(self.path.read_text())
        if not 0 < g["expires"] - time.time() <= 600:
            raise ValueError("Grant expired")
        return g

    def definitions(self):
        return [
            t
            for t in TOOLS
            if self.backend.name == "windows"
            or t["name"] not in ("window_type", "window_prompt", "window_tab")
        ]

    def capabilities(self):
        try:
            active = self.grant().get("scope", "window")
            armed = True
        except (OSError, ValueError, KeyError, TypeError):
            active = None
            armed = False
        names = [t["name"] for t in self.definitions()]
        return dict(
            schema=SCHEMA,
            operations=["tools"],
            backend=self.backend.name,
            tools=names,
            window_granted=armed,
            scopes=["window", "windows", "region", "desktop"],
            active_scope=active,
        )

    @contextmanager
    def target(self, g, index):
        if g.get("scope") in ("region", "desktop"):
            with closing(Screen(self.backend, g)) as target:
                yield target
        else:
            spec = g["windows"][index] if "windows" in g else g
            with closing(self.backend(spec["handle"])) as target:
                if target.identity != spec["identity"]:
                    raise ValueError("Window owner changed")
                if g.get("browser_input"):
                    from .window_backends import browser_focus

                    try:
                        target.focus = browser_focus(target)
                    except ValueError:
                        target.focus = None
                yield target

    @staticmethod
    def fingerprint(target, picture):
        if picture.size != target.size:
            raise ValueError("Capture dimensions changed")
        return (
            target.size,
            getattr(target, "focus", None),
            hashlib.sha256(picture.tobytes()).digest(),
        )

    def observe(self, g):
        self.frames.clear()
        frames = {}
        views = []
        count = len(g["windows"]) if "windows" in g else 1
        if not 1 <= count <= 8:
            raise ValueError("Invalid grant")
        for i in range(count):
            with self.target(g, i) as target:
                picture = target.capture()
                fingerprint = self.fingerprint(target, picture)
                picture.thumbnail((8192, 8192))
                while True:
                    buffer = io.BytesIO()
                    picture.save(buffer, format="PNG")
                    if buffer.tell() <= 4000000 // count:
                        break
                    picture.thumbnail(
                        (
                            max(1, picture.width * 2 // 3),
                            max(1, picture.height * 2 // 3),
                        )
                    )
                frame = secrets.token_hex(16)
                frames[frame] = (g["id"], i, fingerprint, picture.size)
                views.append(
                    dict(
                        frame=frame,
                        width=picture.width,
                        height=picture.height,
                        backend=target.name,
                        slot=i + 1,
                        scope=g.get("scope", "window"),
                        can_record=bool(g.get("record_dir")),
                        can_browser_input=bool(g.get("browser_input") and target.focus),
                        can_click=g["control"],
                        can_type=g["control"]
                        and getattr(target, "can_type", target.name == "windows"),
                        png=base64.b64encode(buffer.getvalue()).decode("ascii"),
                    )
                )
        if self.grant() != g:
            raise ValueError("Grant changed")
        self.frames = frames
        return views[0] if count == 1 else dict(scope="windows", views=views)

    def call(self, body):
        import jsonschema
        from freefall.act.executor import Executor
        from freefall.clock import SessionClock
        from freefall.commands import parse_line, quote
        from freefall.types import Frame

        name, args = body["name"], body["arguments"]
        spec = next((t for t in TOOLS if t["name"] == name), None)
        if not spec or not jsonschema.Draft202012Validator(
            spec["inputSchema"]
        ).is_valid(args):
            raise ValueError("Invalid tool or arguments")
        with self.lock:
            if name == "window_stop":
                self.path.unlink(missing_ok=True)
                self.frames = {}
                if self.recording:
                    self.recording.stop.set()
                return dict(stopped=True)
            g = self.grant()
            if name == "window_observe":
                return self.observe(g)
            if name == "window_record_stop":
                if not self.recording or self.recording.grant_id != g["id"]:
                    raise ValueError("No recording for this grant")
                result = self.recording.finish()
                self.recording = None
                return result
            saved = self.frames.get(args["frame"])
            self.frames.clear()
            if not saved or saved[0] != g["id"]:
                raise ValueError("Observe again before acting")
            _, index, fingerprint, (width, height) = saved
            with self.target(g, index) as target:
                picture = target.capture()
                if (
                    self.fingerprint(target, picture) != fingerprint
                    or self.grant() != g
                ):
                    raise ValueError("Observe again before acting")
                if name == "window_record_start":
                    from .recording import Recording

                    if not g.get("record_dir") or (
                        self.recording and self.recording.thread.is_alive()
                    ):
                        raise ValueError("Recording unavailable")
                    self.recording = Recording(self, g, index, picture)
                    return dict(recording=True, file=self.recording.path.name)
                if not g["control"]:
                    raise ValueError("Read-only grant")
                if name in ("window_tab", "window_prompt"):
                    from .window_backends import browser_input

                    if not g.get("browser_input") or not getattr(target, "focus", None):
                        raise ValueError("Browser input unavailable")
                    browser_input(target, args)
                    return dict(sent=True, verified=False)
                if name == "window_click":
                    x, y = args["x"], args["y"]
                    if type(x) != int or type(y) != int or x >= width or y >= height:
                        raise ValueError("Outside window")
                    x = (2 * x + 1) * target.size[0] // (2 * width)
                    y = (2 * y + 1) * target.size[1] // (2 * height)
                    line = f"click {x} {y}"
                elif (
                    target.name == "windows"
                    and getattr(target, "can_type", True)
                    and args["text"].isprintable()
                ):
                    line = "type " + quote(args["text"])
                else:
                    raise ValueError("Unsupported input")
                width, height = target.size
                cmd = parse_line(line, width=width, height=height)
                if getattr(cmd, "verb", None) != name.removeprefix("window_"):
                    raise ValueError("Unsupported command")
                executor = Executor(target, SessionClock(), live=True)
                result = asyncio.run(
                    executor.execute(cmd, Frame(b"", width, height, 0))
                )
                if result.error or not result.injected or not result.events:
                    raise ValueError("Input unverified")
                return dict(sent=True, verified=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "serve", "grant", "stop", "status"])
    parser.add_argument("--config", type=Path)
    parser.add_argument("--port", type=int, default=8091)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--window", action="append", type=lambda s: int(s, 0))
    scope.add_argument(
        "--region", nargs=4, type=int, metavar=("X", "Y", "WIDTH", "HEIGHT")
    )
    scope.add_argument("--desktop", action="store_true")
    parser.add_argument("--record-dir", type=Path)
    parser.add_argument("--browser-input", action="store_true")
    parser.add_argument("--control", action="store_true")
    parser.add_argument("--seconds", type=int, default=180)
    args = parser.parse_args()
    if not args.config:
        parser.error("private --config file required")
    path = args.config.resolve()
    if args.action == "init":
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.exists() or not 1024 <= args.port <= 65535:
            parser.error("Choose a new configuration file and user port")
        write_private(
            path,
            dict(port=args.port, token=secrets.token_hex(32), python=sys.executable),
        )
        return
    cfg = json.loads(path.read_text())
    if args.action == "status":
        print(json.dumps(connect(cfg, "capabilities")))
        return
    if args.action == "stop":
        (path.parent / "window-grant.json").unlink(missing_ok=True)
        return
    from .window_backends import backend

    if sys.platform == "win32":
        import ctypes

        # Keep monitor coordinates and window messages in physical pixels.
        if not ctypes.windll.user32.SetProcessDpiAwarenessContext(
            ctypes.c_void_p(-4)
        ) and not ctypes.windll.user32.AreDpiAwarenessContextsEqual(
            ctypes.windll.user32.GetThreadDpiAwarenessContext(), ctypes.c_void_p(-4)
        ):
            raise ValueError("Per-monitor DPI awareness required")
    provider = backend()
    if args.action == "grant":
        if not 1 <= args.seconds <= 600:
            parser.error("Choose 1..600 seconds")
        if args.window:
            if len(set(args.window)) != len(args.window) or len(args.window) > 8:
                parser.error("Choose at most eight distinct windows")
            windows = []
            for handle in args.window:
                with closing(provider(handle)) as target:
                    windows.append(dict(handle=handle, identity=target.identity))
            grant = dict(
                scope="windows" if len(windows) > 1 else "window", windows=windows
            )
        elif args.desktop or args.region:
            grant = screen_scope(provider, args.region)
        else:
            parser.error("Explicit --window, --region or --desktop required")
        if args.record_dir:
            if not args.record_dir.is_dir():
                parser.error("Select an existing recording directory")
            grant["record_dir"] = str(args.record_dir.resolve())
        if args.browser_input:
            if not args.control or not args.window or provider.name != "windows":
                parser.error("--browser-input requires Windows --window and --control")
            grant["browser_input"] = True
        write_private(
            path.parent / "window-grant.json",
            dict(
                grant,
                id=secrets.token_hex(16),
                expires=time.time() + args.seconds,
                control=args.control,
            ),
        )
        return
    from .upstream import verify_source

    verify_source()
    from http.server import ThreadingHTTPServer
    from .service import handler

    if len(cfg["token"]) < 32:
        parser.error("Invalid service secret")
    desktop = Desktop(path.parent, provider)
    with ThreadingHTTPServer(
        ("127.0.0.1", cfg["port"]), handler(None, cfg["token"], desktop)
    ) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
