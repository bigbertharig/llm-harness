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


def test_multiple_windows(tmp_path):
    pytest.importorskip("freefall")
    events = []

    class Pair(Window):
        def __init__(self, handle):
            self.handle = handle
            self.identity = [handle]
            self.color = "blue" if handle == 2 else "red"

        def post(self, event):
            events.append((self.handle, event.kind))

    d = Desktop(tmp_path, Pair)
    g = dict(
        id="pair",
        scope="windows",
        windows=[dict(handle=i, identity=[i]) for i in (1, 2)],
        expires=time.time() + 60,
        control=True,
    )
    d.path.write_text(json.dumps(g))
    a, b = d.observe(g)["views"]
    assert a["png"] != b["png"] and a["frame"] != b["frame"]

    def click(view):
        return d.call(
            dict(name="window_click", arguments=dict(frame=view["frame"], x=5, y=3))
        )

    assert click(b)["sent"]
    assert (2, "mouse_up") in events and all(i == 2 for i, _ in events)
    with pytest.raises(ValueError):
        click(a)
    g["windows"][1]["identity"] = [123]
    d.path.write_text(json.dumps(g))
    with pytest.raises(ValueError):
        d.observe(g)
    assert not d.frames


@pytest.mark.parametrize("region", [None, [-19, 2, 15, 12]])
def test_screen_grants(tmp_path, monkeypatch, region):
    pytest.importorskip("freefall")
    from llm_harness import screen
    from PIL import Image
    from types import SimpleNamespace

    monitors = [[-20, 0, 40, 20], [-20, 0, 20, 20], [0, 0, 20, 20]]
    monkeypatch.setattr(screen, "layout", lambda: monitors)
    monkeypatch.setattr(screen, "focus", lambda: 12)
    areas = []
    events = []

    def capture(area):
        areas.append(list(area))
        return Image.new("RGB", area[2:], "blue")

    monkeypatch.setattr(screen, "grab", capture)
    monkeypatch.setitem(
        sys.modules,
        "win32gui",
        SimpleNamespace(
            WindowFromPoint=lambda p: 12,
            IsWindowEnabled=lambda h: True,
            ScreenToClient=lambda h, p: (p[0] + 20, p[1]),
            GetClientRect=lambda h: (0, 0, 40, 20),
            PostMessage=lambda *args: events.append(args),
        ),
    )
    d = Desktop(tmp_path, Window)
    g = dict(
        screen.screen_scope(Window, region),
        id="screen",
        expires=time.time() + 60,
        control=True,
    )
    d.path.write_text(json.dumps(g))
    assert d.capabilities()["active_scope"] == g["scope"]
    view = d.observe(g)
    assert areas == [region or monitors[0]]
    assert view["can_type"] == (region is None)

    def action(view, name="click", **kwargs):
        return d.call(
            dict(name="window_" + name, arguments=dict(frame=view["frame"], **kwargs))
        )

    assert action(view, x=1, y=2)["sent"]
    assert events[-1] == (12, 514, 0, 2 + (4 << 16) if region else 1 + (2 << 16))
    if region:
        with pytest.raises(ValueError):
            action(d.observe(g), "type", text="x")
    else:
        assert action(d.observe(g), "type", text="x")["sent"]
        assert events[-1] == (12, 258, 120, 0)
        frame = d.observe(g)
        monkeypatch.setattr(screen, "focus", lambda: 13)
        with pytest.raises(ValueError):
            action(frame, "type", text="x")
    for bad in [[0, 0, 0, 1], [-21, 0, 2, 2], [19, 0, 2, 2]]:
        with pytest.raises(ValueError):
            screen.screen_scope(Window, bad)
    view = d.observe(g)
    monkeypatch.setattr(screen, "layout", lambda: monitors[:2])
    with pytest.raises(ValueError):
        action(view, x=1, y=1)


def test_browser_grant_and_recording(tmp_path, monkeypatch):
    pytest.importorskip("freefall")
    pytest.importorskip("imageio_ffmpeg")
    from imageio_ffmpeg import read_frames
    from contextlib import closing

    desktop = Desktop(tmp_path, Window)
    grant = dict(
        id="demo",
        handle=42,
        identity=Window.identity,
        expires=time.time() + 60,
        control=True,
    )

    def update(**fields):
        grant.update(fields)
        desktop.path.write_text(json.dumps(grant))

    def call(name, **args):
        return desktop.call(dict(name="window_" + name, arguments=args))

    def frame():
        return call("observe")["frame"]

    sent = []
    monkeypatch.setattr(window_backends, "browser_focus", lambda target: 123)
    monkeypatch.setattr(
        window_backends, "browser_input", lambda target, args: sent.append(args)
    )
    update()
    for name, args in [
        ("tab", dict(direction="next")),
        ("prompt", dict(text="hello")),
        ("record_start", {}),
    ]:
        with pytest.raises(ValueError):
            call(name, frame=frame(), **args)
    update(browser_input=True, record_dir=str(tmp_path))
    old = frame()
    call("prompt", frame=old, text="\u00e9" * 400)
    with pytest.raises(ValueError):
        call("tab", frame=old, direction="next")
    with pytest.raises(ValueError):
        call("tab", frame=frame(), direction="enter")
    before = frame()
    monkeypatch.setattr(window_backends, "browser_focus", lambda target: 456)
    with pytest.raises(ValueError):
        call("tab", frame=before, direction="previous")
    assert len(sent) == 1

    started = call("record_start", frame=frame())
    with pytest.raises(ValueError):
        call("record_start", frame=frame())
    result = call("record_stop")
    assert started["file"] == result["file"]
    with closing(read_frames(str(tmp_path / result["file"]))) as frames:
        assert next(frames)["size"] == Window.size
        assert next(frames)
    call("record_start", frame=frame())
    update(id="replacement")
    desktop.recording.thread.join(3)
    assert not desktop.recording.thread.is_alive()
    with pytest.raises(ValueError):
        call("record_stop")
