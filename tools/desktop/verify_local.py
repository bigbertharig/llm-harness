"""Optional desktop smoke tests on disposable targets. No production applications required."""
import json
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys

import desktop_tools as tools


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"""<style>body{margin:0}main{width:700px;background:#9ed9ea}
            @media(max-width:500px){button{display:none}}</style>
            <main>Inspection fixture<button>Export</button><img src="/missing.png"></main>""")

    def log_message(self, *args):
        pass


def check_browser(tmp):
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            ctx = tools.configure(["--url", f"http://127.0.0.1:{server.server_port}/",
                                   "--button", "Export", "--artifacts", tmp])
            r = tools.dispatch(ctx, "compare_browser_views", {})
            assert r["lost_on_phone"] == ["Export"]
            assert r["phone"]["overflow_px"] == 310 and r["desktop"]["overflow_px"] == 0
            for view in ("phone", "desktop"):
                assert r[view]["errors"]["http_errors"] >= 1
                assert (Path(tmp) / r[view]["image"]["file"]).is_file()
            print(json.dumps(r))
        finally:
            server.shutdown()


def check_window(tmp):
    import tkinter as tk
    import win32gui
    root = tk.Tk()
    try:
        root.title("Local capture test")
        tk.Label(root, text="Synthetic window", bg="navy", fg="white", padx=40, pady=40).pack()
        root.update()
        root.after(250, root.quit)
        root.mainloop()
        win = win32gui.GetAncestor(root.winfo_id(), 2)
        ctx = tools.configure(["--window", str(win), "--artifacts", tmp])
        from unittest.mock import patch
        if win32gui.GetForegroundWindow() == win:
            result = tools.dispatch(ctx, "capture_bound_window", {})
        else:
            try:
                tools.dispatch(ctx, "capture_bound_window", {})
            except ValueError:
                print("Background window refused. Simulating focus only for this synthetic window.")
            else:
                raise AssertionError("Background window accepted")
            with patch.object(win32gui, "GetForegroundWindow", return_value=win):
                result = tools.dispatch(ctx, "capture_bound_window", {})
        assert not result["uniform"] and (Path(tmp) / result["file"]).is_file()
        print(json.dumps(result))
        root.withdraw()
        root.update()
        try:
            tools.dispatch(ctx, "capture_bound_window", {})
        except ValueError:
            print("Hidden window refused")
        else:
            raise AssertionError("Hidden window accepted")
    finally:
        root.destroy()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check_browser(folder)
        if sys.platform == "win32":
            check_window(folder)
