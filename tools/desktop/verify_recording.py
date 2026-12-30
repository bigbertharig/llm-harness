"""Windows smoke test. Use a disposable Edge window and real stdio MCP calls."""

import json
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import win32gui
from playwright.sync_api import sync_playwright
from llm_harness.tool_client import connect


def demo(output, root, browser):
    marker = secrets.token_hex(5)
    pages = []
    context = browser.new_context(no_viewport=True, offline=True)
    for number, title in enumerate(["Dataset review", "Map request"], 1):
        page = context.new_page()
        page.set_content(f"""<title>{title} | {marker}</title>
        <style>
        body {{margin:10% 12%; background:#101e33; color:white; font:24px Segoe UI}}
        small {{color:#60dfc8; letter-spacing:3px}}
        h1 {{font-size:52px;margin:18px 0 42px}}
        textarea {{box-sizing:border-box;width:100%;padding:24px;border-radius:14px;
        background:#1e334d;color:white;border:2px solid #60dfc8;outline:none;
        font:26px/1.5 Segoe UI;resize:none;caret-color:transparent}}
        p {{color:#adc1da;font-size:18px}}
        </style><small>HARNESS &nbsp; / &nbsp; MCP TEST &nbsp; 0{number}</small>
        <h1>{title}</h1><textarea rows=3 placeholder="Enter a test prompt"></textarea>
        <p>Local test &nbsp; &middot; &nbsp; Draft only</p>""")
        page.locator("textarea").focus()
        pages.append(page)
    pages[0].bring_to_front()
    time.sleep(0.7)
    handles = []
    win32gui.EnumWindows(
        lambda h, _: (
            handles.append(h)
            if marker in win32gui.GetWindowText(h) and win32gui.IsWindowVisible(h)
            else None
        ),
        None,
    )
    (handle,) = handles
    if win32gui.GetForegroundWindow() != handle:
        import win32api
        import win32con as wc

        flags = wc.SWP_NOMOVE | wc.SWP_NOSIZE
        win32gui.SetWindowPos(handle, wc.HWND_TOPMOST, 0, 0, 0, 0, flags)
        cursor = win32gui.GetCursorPos()
        try:
            time.sleep(0.3)
            x, y, right, bottom = win32gui.GetWindowRect(handle)
            point = ((x + right) // 2, bottom - 75)
            win32api.SetCursorPos(point)
            if win32gui.GetAncestor(win32gui.WindowFromPoint(point), 2) != handle:
                raise RuntimeError("Test window covered")
            win32api.mouse_event(wc.MOUSEEVENTF_LEFTDOWN, 0, 0)
            win32api.mouse_event(wc.MOUSEEVENTF_LEFTUP, 0, 0)
        finally:
            win32api.SetCursorPos(cursor)
            win32gui.SetWindowPos(handle, wc.HWND_NOTOPMOST, 0, 0, 0, 0, flags)
        time.sleep(0.5)
        if win32gui.GetForegroundWindow() != handle:
            raise RuntimeError("Test window could not receive focus")
    pages[0].locator("textarea").focus()
    config = root / "connection.json"
    cli = [sys.executable, "-m", "llm_harness.desktop", "--config", str(config)]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    subprocess.run([*cli, "init", "--port", str(port)], check=True)
    subprocess.run(
        [
            *cli,
            "grant",
            "--window",
            str(handle),
            "--control",
            "--browser-input",
            "--record-dir",
            str(output),
        ],
        check=True,
    )
    service = subprocess.Popen([*cli, "serve"])
    try:
        cfg = json.loads(config.read_text())
        for _ in range(40):
            if service.poll() is not None:
                raise RuntimeError("Desktop service exited")
            try:
                connect(cfg, "capabilities")
                break
            except OSError:
                time.sleep(0.1)
        with subprocess.Popen(
            [sys.executable, "-m", "llm_harness.tool_client", "--config", str(config)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as client:
            seq = 0
            trace = []

            def request(method, **params):
                nonlocal seq
                seq += 1
                print(
                    json.dumps(
                        dict(jsonrpc="2.0", id=seq, method=method, params=params)
                    ),
                    file=client.stdin,
                    flush=True,
                )
                return json.loads(client.stdout.readline())["result"]

            def call(name, **args):
                result = request("tools/call", name="window_" + name, arguments=args)
                if result["isError"]:
                    raise RuntimeError(name + " refused")
                data = result["structuredContent"]
                trace.append(dict(id=seq, tool="window_" + name, arguments=args, result=data))
                print(name, data, flush=True)
                return data

            def act(name, **args):
                return call(name, frame=call("observe")["frame"], **args)

            request("initialize")
            request("tools/list")
            act("record_start")
            time.sleep(1)
            for i, prompt in enumerate(
                [
                    "Check the wildfire coordinates for missing values.",
                    "Map the valid points by county \u2014 include a legend.",
                ]
            ):
                if i:
                    act("tab", direction="next")
                    time.sleep(1)
                act("prompt", text=prompt)
                time.sleep(1.6)
                assert pages[i].locator("textarea").input_value() == prompt
            act("tab", direction="previous")
            time.sleep(1.2)
            assert pages[0].evaluate("document.visibilityState") == "visible"
            result = call("record_stop")
            call("stop")
            video = output / result["file"]
            video.with_suffix(".json").write_text(json.dumps(trace, indent=2))
            print(video)
    finally:
        service.terminate()
        service.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        edge = pw.chromium.launch(
            channel="msedge",
            headless=False,
            args=["--window-size=1280,800", "--disable-features=msEdgeSidebarV2"],
        )
        try:
            demo(Path(sys.argv[1]).resolve(), Path(tmp), edge)
        finally:
            edge.close()
