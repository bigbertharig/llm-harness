"""Freefall adapters. Input goes only to the granted window, never the global cursor."""

import ctypes
import os
import sys


def backend():
    if sys.platform == "win32":
        return Windows
    if (
        sys.platform == "linux"
        and os.getenv("DISPLAY")
        and not os.getenv("WAYLAND_DISPLAY")
    ):
        return X11
    raise ValueError("Requires an interactive Windows or X11 session")


def identity(pid):
    import psutil

    p = psutil.Process(pid)
    return [pid, p.create_time(), p.exe()]


def bounds(width, height):
    if not (0 < width <= 8192 and 0 < height <= 8192 and width * height <= 12000000):
        raise ValueError("Unsupported window size")
    return width, height


class Windows:
    name = "windows"

    def __init__(self, handle):
        import win32gui as gui
        import win32process

        if (
            not gui.IsWindow(handle)
            or gui.GetParent(handle)
            or gui.IsIconic(handle)
            or not gui.IsWindowVisible(handle)
            or not gui.IsWindowEnabled(handle)
        ):
            raise ValueError("Select an enabled, visible top-level window")
        self.handle = handle
        self.identity = identity(win32process.GetWindowThreadProcessId(handle)[1]) + [
            gui.GetClassName(handle)
        ]
        self.size = bounds(*gui.GetClientRect(handle)[2:])

    def capture(self):
        import win32gui as gui
        import win32ui
        from PIL import Image

        raw = gui.GetDC(self.handle)
        src = win32ui.CreateDCFromHandle(raw)
        dc = src.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        try:
            bmp.CreateCompatibleBitmap(src, *self.size)
            old = dc.SelectObject(bmp)
            try:
                # On Windows the first render after switching HWNDs can use
                # different font smoothing. Compare only settled renders.
                for _ in range(2):
                    if not ctypes.windll.user32.PrintWindow(
                        ctypes.c_void_p(self.handle),
                        ctypes.c_void_p(dc.GetSafeHdc()),
                        3,
                    ):
                        raise ValueError("Capture failed")
                image = Image.frombytes(
                    "RGB", self.size, bmp.GetBitmapBits(True), "raw", "BGRX"
                )
                if image.getcolors(1):
                    raise ValueError("Window did not render")
                return image
            finally:
                dc.SelectObject(old)
        finally:
            dc.DeleteDC()
            src.DeleteDC()
            gui.DeleteObject(bmp.GetHandle())
            gui.ReleaseDC(self.handle, raw)

    def post(self, event):
        import win32gui as gui

        fresh = Windows(self.handle)
        if fresh.identity != self.identity or fresh.size != self.size:
            raise ValueError("Target changed")
        if event.kind == "unicode":
            for ch in event.text:
                gui.PostMessage(self.handle, 258, ord(ch), 0)
            return
        msg = {"mouse_move": 512, "mouse_down": 513, "mouse_up": 514}[event.kind]
        gui.PostMessage(
            self.handle, msg, int(msg == 513), int(event.x) | (int(event.y) << 16)
        )

    def close(self):
        pass


class X11:
    name = "x11"

    def __init__(self, handle):
        from Xlib import display, X

        self.display = display.Display()
        try:
            self.window = self.display.create_resource_object("window", handle)
            self.root = self.display.screen().root

            def prop(window, name):
                return window.get_full_property(
                    self.display.intern_atom(name), X.AnyPropertyType
                ).value

            if (
                handle not in prop(self.root, "_NET_CLIENT_LIST")
                or self.window.get_attributes().map_state != X.IsViewable
            ):
                raise ValueError("Select a mapped client window")
            self.identity = identity(int(prop(self.window, "_NET_WM_PID")[0])) + [
                os.environ["DISPLAY"]
            ]
            g = self.window.get_geometry()
            self.size = bounds(g.width, g.height)
            if g.depth != 24 or sys.byteorder != "little":
                raise ValueError("Requires little-endian 24-bit X11")
        except BaseException:
            self.close()
            raise

    def capture(self):
        from Xlib import X
        from PIL import Image

        raw = self.window.get_image(0, 0, *self.size, X.ZPixmap, 0xFFFFFFFF)
        if not raw or len(raw.data) != self.size[0] * self.size[1] * 4:
            raise ValueError("Unsupported X11 pixel format")
        return Image.frombytes("RGB", self.size, raw.data, "raw", "BGRX")

    def post(self, event):
        from Xlib import X, protocol

        if event.kind == "mouse_move":
            return
        down = event.kind == "mouse_down"
        cls = {
            "mouse_down": protocol.event.ButtonPress,
            "mouse_up": protocol.event.ButtonRelease,
        }[event.kind]
        self.window.send_event(
            cls(
                time=X.CurrentTime,
                root=self.root,
                window=self.window,
                child=X.NONE,
                root_x=0,
                root_y=0,
                event_x=int(event.x),
                event_y=int(event.y),
                state=0 if down else X.Button1Mask,
                detail=1,
                same_screen=1,
            ),
            event_mask=X.ButtonPressMask if down else X.ButtonReleaseMask,
            propagate=False,
        )
        self.display.sync()

    def close(self):
        self.display.close()


def browser_focus(target):
    import win32gui as gui
    from .screen import focus

    hwnd = focus()
    if (
        not hwnd
        or gui.GetForegroundWindow() != target.handle
        or gui.GetAncestor(hwnd, 2) != target.handle
        or target.identity[-1] not in ("Chrome_WidgetWin_1", "MozillaWindowClass")
        or os.path.basename(target.identity[2]).lower()
        not in ("chrome.exe", "msedge.exe", "firefox.exe")
    ):
        raise ValueError("Focus the granted browser")
    return hwnd


def browser_input(target, args):
    """One Win32 input batch. No clipboard, Enter, or arbitrary key chords."""
    from ctypes import wintypes as wt

    class Keyboard(ctypes.Structure):
        _fields_ = [
            ("key", wt.WORD),
            ("scan", wt.WORD),
            ("flags", wt.DWORD),
            ("time", wt.DWORD),
            ("extra", ctypes.c_size_t),
        ]

    class Input(ctypes.Structure):
        # INPUT's union must accommodate MOUSEINPUT on both architectures.
        _fields_ = [
            ("kind", wt.DWORD),
            ("keyboard", Keyboard),
            ("padding", ctypes.c_byte * 8),
        ]

    events = []
    if "text" in args:
        if not args["text"].isprintable():
            raise ValueError("Single-line printable prompt required")
        raw = args["text"].encode("utf-16-le")
        for unit in (wt.WORD * (len(raw) // 2)).from_buffer_copy(raw):
            events.extend([Input(1, Keyboard(0, unit, flag)) for flag in (4, 6)])
    else:
        keys = [17, 9] if args["direction"] == "next" else [17, 16, 9]
        events.extend(Input(1, Keyboard(key)) for key in keys)
        events.extend(Input(1, Keyboard(key, 0, 2)) for key in reversed(keys))
    batch = (Input * len(events))(*events)
    user = ctypes.windll.user32
    if any(user.GetAsyncKeyState(k) & 0x8000 for k in (16, 17, 18, 91, 92)):
        raise ValueError("Release modifier keys")
    if browser_focus(target) != target.focus:
        raise ValueError("Focus changed")
    if user.SendInput(len(batch), batch, ctypes.sizeof(Input)) != len(batch):
        raise ValueError("Input incomplete")
