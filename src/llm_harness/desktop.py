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
from contextlib import closing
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
        "Read the locally granted window image and get a single-use frame ID.",
    ),
    tool(
        "window_click",
        "Click a client pixel in the observed window. Observe again to verify.",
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
        self.lock = threading.Lock()
        self.frame = None

    def grant(self):
        g = json.loads(self.path.read_text())
        if not 0 < g["expires"] - time.time() <= 600:
            raise ValueError("Grant expired")
        return g

    def definitions(self):
        return [
            t
            for t in TOOLS
            if self.backend.name == "windows" or t["name"] != "window_type"
        ]

    def capabilities(self):
        try:
            self.grant()
            armed = True
        except (OSError, ValueError, KeyError, TypeError):
            armed = False
        names = [
            t["name"]
            for t in TOOLS
            if self.backend.name == "windows" or t["name"] != "window_type"
        ]
        return dict(
            schema=SCHEMA,
            operations=["tools"],
            backend=self.backend.name,
            tools=names,
            window_granted=armed,
        )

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
                self.frame = None
                return dict(stopped=True)
            g = self.grant()
            with closing(self.backend(g["handle"])) as target:
                if target.identity != g["identity"]:
                    raise ValueError("Window owner changed")
                picture = target.capture()
                width, height = target.size
                digest = hashlib.sha256(picture.tobytes()).digest()
                if self.grant() != g:
                    raise ValueError("Grant changed")
                if name == "window_observe":
                    buffer = io.BytesIO()
                    picture.save(buffer, format="PNG")
                    if buffer.tell() > 4000000:
                        raise ValueError("Window too large")
                    frame = secrets.token_hex(16)
                    self.frame = (frame, g["id"], target.size, digest)
                    return dict(
                        frame=frame,
                        width=width,
                        height=height,
                        backend=target.name,
                        png=base64.b64encode(buffer.getvalue()).decode("ascii"),
                    )
                saved, self.frame = self.frame, None
                if saved != (args["frame"], g["id"], target.size, digest):
                    raise ValueError("Observe again before acting")
                if not g["control"]:
                    raise ValueError("Read-only grant")
                if name == "window_click":
                    x, y = args["x"], args["y"]
                    if type(x) != int or type(y) != int or x >= width or y >= height:
                        raise ValueError("Outside window")
                    line = f"click {x} {y}"
                elif target.name == "windows" and args["text"].isprintable():
                    line = "type " + quote(args["text"])
                else:
                    raise ValueError("Unsupported input")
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
    parser.add_argument("--window", type=lambda s: int(s, 0))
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

        ctypes.windll.user32.SetProcessDPIAware()
    provider = backend()
    if args.action == "grant":
        if not args.window or not 1 <= args.seconds <= 600:
            parser.error("Choose a window and 1..600 seconds")
        with closing(provider(args.window)) as target:
            write_private(
                path.parent / "window-grant.json",
                dict(
                    id=secrets.token_hex(16),
                    identity=target.identity,
                    handle=args.window,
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
