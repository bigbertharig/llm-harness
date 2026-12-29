"""Contract tests use a fake window and no screen, real app or provider."""

import json
import sys
import time
from pathlib import Path


import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
from llm_harness.desktop import Desktop, TOOLS
from llm_harness import window_backends


class Window:
    name = "windows"
    identity = [10, 123, "test"]
    size = (32, 32)
    color = "red"
    events = []

    def __init__(self, handle):
        assert handle == 42

    def capture(self):
        from PIL import Image

        return Image.new("RGB", self.size, self.color)

    def post(self, event):
        self.events.append(event.kind)

    def close(self):
        pass


def test_projection_and_platforms(tmp_path, monkeypatch):
    schemas = json.loads((ROOT / "tools/mcp_schemas.json").read_text())
    assert schemas["servers"]["harness_tools"] == {
        t["name"]: t["inputSchema"] for t in TOOLS
    }
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    with pytest.raises(ValueError):
        window_backends.backend()
    monkeypatch.setenv("DISPLAY", ":99")
    assert window_backends.backend() is window_backends.X11
    assert (
        "window_type"
        not in Desktop(tmp_path, window_backends.X11).capabilities()["tools"]
    )
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    with pytest.raises(ValueError):
        window_backends.backend()


def test_grant_frame_and_revoke(tmp_path, monkeypatch):
    pytest.importorskip("freefall")
    pytest.importorskip("PIL")
    d = Desktop(tmp_path, Window)
    monkeypatch.setattr(Window, "events", [])
    grant = dict(
        id="a",
        handle=42,
        identity=Window.identity,
        expires=time.time() + 100,
        control=False,
    )

    def update(**kw):
        grant.update(kw)
        d.path.write_text(json.dumps(grant))

    def call(name, **kwargs):
        return d.call(dict(name="window_" + name, arguments=kwargs))

    def observe():
        return call("observe")["frame"]

    with pytest.raises(OSError):
        observe()
    update()
    with pytest.raises(ValueError):
        call("click", frame=observe(), x=2, y=2)
    update(control=True)
    previous = observe()
    monkeypatch.setattr(Window, "color", "blue")
    with pytest.raises(ValueError):
        call("click", frame=previous, x=2, y=2)
    with pytest.raises(ValueError):
        call("click", frame=observe(), x=32, y=2)
    with pytest.raises(ValueError):
        call("observe", handle=76)
    assert not Window.events
    frame = observe()
    assert call("click", frame=frame, x=1, y=1) == dict(sent=True, verified=False)
    with pytest.raises(ValueError):
        call("click", frame=frame, x=1, y=1)
    assert Window.events.count("mouse_up") == 1
    update(identity=[0])
    with pytest.raises(ValueError):
        observe()
    update(identity=Window.identity, expires=time.time() - 1)
    with pytest.raises(ValueError):
        observe()
    assert call("stop")["stopped"]
    assert not d.path.exists()


def test_service_auth_and_scope(tmp_path):
    import threading
    from http.server import ThreadingHTTPServer
    from llm_harness.service import handler
    from llm_harness.tool_client import connect

    with ThreadingHTTPServer(
        ("127.0.0.1", 0), handler(None, "test", Desktop(tmp_path, Window))
    ) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            cfg = dict(token="test", port=server.server_port)
            assert connect(cfg, "capabilities")["operations"] == ["tools"]
            assert connect(cfg, "tools/list")["tools"] == TOOLS
            with pytest.raises(ValueError):
                connect(dict(cfg, token="wrong"), "capabilities")
            with pytest.raises(ValueError):
                connect(cfg, "runs", dict(schema="harness-control/1"))
        finally:
            server.shutdown()
            thread.join()
