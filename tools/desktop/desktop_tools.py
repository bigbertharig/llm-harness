"""Host-scoped stdio MCP tools. All targets come from the local launcher."""
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from inspections import inspect_3mf, inspect_layer, inspect_solidworks, inspect_processing


def launch(ctx):
    if ctx.started:
        p = ctx.started
        return {"pid": p.pid, "running": p.poll() is None, "already_requested": True}
    exe = ctx.launch.resolve(strict=True)
    if not exe.is_file() or exe.suffix.lower() != ".exe" or sys.platform != "win32":
        raise ValueError("A Windows application executable is required")
    ctx.started = subprocess.Popen([str(exe)], cwd=exe.parent, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"pid": ctx.started.pid, "already_requested": False, "ready": "unverified"}


def window_identity(hwnd):
    import win32gui
    import win32process
    import psutil
    if not hwnd or not win32gui.IsWindow(hwnd) or win32gui.GetParent(hwnd):
        raise ValueError("Select a top-level window")
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    return pid, psutil.Process(pid).create_time()


def artifact(ctx, image_bytes):
    ctx.artifacts.mkdir(parents=True, exist_ok=True)
    name = uuid4().hex + ".png"
    with (ctx.artifacts / name).open("xb") as out:
        out.write(image_bytes)
    if ctx.images:
        from PIL import Image
        with Image.open(io.BytesIO(image_bytes)) as image:
            image.thumbnail((1024, 1024))
            buf = io.BytesIO()
            image.convert("RGB").save(buf, format="JPEG", quality=80)
            ctx.previews.append({"type": "image", "mimeType": "image/jpeg",
                                 "data": base64.b64encode(buf.getvalue()).decode("ascii")})
    return {"file": name, "sha256": hashlib.sha256(image_bytes).hexdigest()}


def capture(ctx):
    from PIL import ImageGrab
    import win32gui

    def check():
        if (window_identity(ctx.window) != ctx.identity or win32gui.IsIconic(ctx.window)
                or not win32gui.IsWindowVisible(ctx.window)
                or win32gui.GetForegroundWindow() != ctx.window):
            raise ValueError("Window changed, hidden or not in front")
    check()
    image = ImageGrab.grab(window=ctx.window)
    check()
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return dict(artifact(ctx, buf.getvalue()), width=image.width, height=image.height,
                uniform=all(low == high for low, high in image.getextrema()))


def browser(ctx):
    from urllib.parse import urlsplit
    from playwright.sync_api import sync_playwright

    def origin(url):
        u = urlsplit(url)
        if u.scheme not in ("https", "http") or not u.hostname or u.username or u.password:
            raise ValueError("Expected a credential-free web address")
        return u.scheme, u.hostname, u.port or (443 if u.scheme == "https" else 80)

    target = origin(ctx.url)
    results = {}
    with sync_playwright() as pw:
        engine = pw.chromium.launch(channel=ctx.channel, headless=True)
        try:
            for label, width, height in (("desktop", 1350, 870), ("phone", 390, 844)):
                session = engine.new_context(viewport={"width": width, "height": height},
                                             service_workers="block", accept_downloads=False)
                errors = {"blocked": 0, "failed": 0, "http_errors": 0, "script_errors": 0}

                def intercept(route):
                    request = route.request
                    if (request.method in ("GET", "HEAD") and request.url.startswith(("http:", "https:"))
                            and origin(request.url) == target):
                        # Playwright's continue_ can follow redirects without a new route check.
                        response = route.fetch(max_redirects=0, timeout=10000)
                        if not 300 <= response.status < 400:
                            return route.fulfill(response=response)
                    errors["blocked"] += 1
                    route.abort()

                def inc(key):
                    errors[key] += 1

                session.route("**/*", intercept)
                session.route_web_socket("**/*", lambda socket: socket.close())
                page = session.new_page()
                page.on("pageerror", lambda _: inc("script_errors"))
                page.on("requestfailed", lambda _: inc("failed"))
                page.on("response", lambda r: inc("http_errors") if r.status >= 400 else None)
                page.set_default_timeout(12000)
                response = page.goto(ctx.url, wait_until="load")
                if not response or origin(page.url) != target:
                    raise ValueError("Unexpected page destination")
                overflow = page.evaluate("Math.max(0, document.documentElement.scrollWidth-innerWidth)")
                visible = {key: page.get_by_role("button", name=key, exact=True).first.is_visible()
                           for key in ctx.button}
                shot = page.screenshot(animations="disabled", timeout=6000)
                results[label] = dict(width=width, http=response.status, overflow_px=overflow,
                                      buttons=visible, errors=errors, image=artifact(ctx, shot))
                session.close()
        finally:
            engine.close()
    results["lost_on_phone"] = [k for k in ctx.button if results["desktop"]["buttons"][k]
                                and not results["phone"]["buttons"][k]]
    return results


# Bindings are host choices. No tool accepts command text, arbitrary paths or arbitrary URLs.
OPERATIONS = {
    "launch_approved_app": ("launch", launch, "Start the bound Windows application once. Reports process creation, not readiness."),
    "capture_bound_window": ("window", capture, "Capture only the bound foreground window as a local PNG with dimensions and checksum."),
    "compare_browser_views": ("url", browser, "Compare phone and desktop overflow, expected buttons, request failures and screenshots on the bound page."),
    "inspect_solidworks": ("solidworks", inspect_solidworks, "Read active CAD state, unsaved flag and assembly counts including nested and suppressed instances."),
    "inspect_geolibre_menu": ("geolibre", inspect_processing, "Open the Processing menu, list available categories and verify restoration in GeoLibre Desktop."),
    "check_vector_layer": ("layer", inspect_layer, "Compute named longitude/latitude centroids and bounds on approved WGS84 polygons. Cross-check with QGIS when configured."),
    "inspect_3mf": ("model", inspect_3mf, "Read 3MF model units, mesh counts, build items, transforms and local object references without extraction."),
}


def advertised(ctx):
    return [{"name": name, "description": description,
             "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False}}
            for name, (flag, _, description) in OPERATIONS.items() if getattr(ctx, flag)]


def dispatch(ctx, name, args):
    ctx.previews = []
    if not isinstance(name, str) or name not in {t["name"] for t in advertised(ctx)} or args != {}:
        raise ValueError("Operation or arguments outside the host selection")
    return OPERATIONS[name][1](ctx)


def respond(ctx, req):
    method = req.get("method")
    if method == "initialize":
        return {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                "serverInfo": {"name": "local-desktop-tools", "version": "0.2.0"}}
    if method == "tools/list":
        return {"tools": advertised(ctx)}
    if method == "ping":
        return {}
    if method != "tools/call":
        raise KeyError(method)
    try:
        params = req["params"]
        result = dispatch(ctx, params["name"], params.get("arguments", {}))
        return {"structuredContent": result, "content": [{"type": "text", "text": json.dumps(result)}, *ctx.previews],
                "isError": False}
    except Exception as exc:
        # Do not surface private paths, partial document data or command diagnostics.
        return {"isError": True, "content": [{"type": "text",
                "text": f"{type(exc).__name__}: check selected target, scope and prerequisites"}]}


def configure(args=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--launch", type=Path)
    p.add_argument("--window", type=int)
    p.add_argument("--url")
    p.add_argument("--button", action="append", default=[])
    p.add_argument("--channel", default="msedge")
    p.add_argument("--artifacts", type=Path)
    p.add_argument("--images", action="store_true", help="Return reduced previews to the caller")
    p.add_argument("--solidworks", action="store_true")
    p.add_argument("--geolibre", action="store_true")
    p.add_argument("--layer", type=Path)
    p.add_argument("--qgis-python", type=Path)
    p.add_argument("--model", type=Path)
    ctx = p.parse_args(args)
    if (ctx.window or ctx.url) and not ctx.artifacts:
        p.error("capture and browser checks require --artifacts")
    if ctx.window:
        ctx.identity = window_identity(ctx.window)
    ctx.started = None
    return ctx


if __name__ == "__main__":
    context = configure()
    for line in sys.stdin:
        ident = None
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise ValueError()
            if "id" not in request:
                continue
            ident = request["id"]
            packet = {"result": respond(context, request)}
        except (KeyError, ValueError):
            packet = {"error": {"code": -32600, "message": "Invalid request"}}
        print(json.dumps({"jsonrpc": "2.0", "id": ident, **packet}), flush=True)
