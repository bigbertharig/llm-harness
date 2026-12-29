"""Operator-selected screen coordinates. Capture only the granted rectangle."""

from contextlib import closing
import ctypes
import os


def rectangle(value):
    if (
        len(value) != 4
        or any(type(n) is not int for n in value)
        or min(value[2:]) <= 0
        or value[2] * value[3] > 64000000
    ):
        raise ValueError("Invalid physical pixel rectangle")
    return tuple(value)


def layout():
    import mss

    with mss.MSS() as display:
        return [
            [m[k] for k in ("left", "top", "width", "height")] for m in display.monitors
        ]


def contains(outer, inner):
    x, y, w, h = outer
    a, b, c, d = inner
    return x <= a and y <= b and a + c <= x + w and b + d <= y + h


def screen_scope(provider, region):
    monitors = layout()
    area = list(rectangle(monitors[0] if region is None else region))
    if not contains(monitors[0], area):
        raise ValueError("Region exceeds the virtual desktop")
    return dict(
        scope="desktop" if region is None else "region",
        area=area,
        monitors=monitors,
        backend=provider.name,
        display=os.getenv("DISPLAY", ""),
    )


def grab(area):
    import mss
    from PIL import Image

    with mss.MSS() as display:
        box = dict(zip(("left", "top", "width", "height"), area))
        raw = display.grab(box)
        return Image.frombytes("RGB", raw.size, raw.rgb)


def focus():
    from ctypes import wintypes as wt

    class Info(ctypes.Structure):
        _fields_ = (
            [("size", wt.DWORD), ("flags", wt.DWORD)]
            + [
                (key, wt.HWND)
                for key in ("active", "focus", "capture", "menu", "move", "caret")
            ]
            + [("rect", wt.RECT)]
        )

    info = Info()
    info.size = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetGUIThreadInfo(0, ctypes.byref(info)):
        return None
    return info.focus


class Screen:
    def __init__(self, provider, grant):
        self.name = provider.name
        self.grant = grant
        self.area = rectangle(grant["area"])
        self.size = self.area[2:]
        self.destination = None
        self.check()
        self.can_type = self.name == "windows" and grant["scope"] == "desktop"
        self.focus = focus() if self.can_type and grant["control"] else None
        self.can_type = bool(self.focus)

    def check(self):
        g = self.grant
        if (
            self.name != g["backend"]
            or g["display"] != os.getenv("DISPLAY", "")
            or layout() != g["monitors"]
            or not contains(g["monitors"][0], self.area)
        ):
            raise ValueError("Display layout changed")

    def close(self):
        pass

    def capture(self):
        picture = grab(self.area)
        self.check()
        if picture.size != self.size:
            raise ValueError("Unexpected capture dimensions")
        return picture

    def post(self, event):
        self.check()
        if event.kind == "unicode":
            if not self.can_type or not self.focus or focus() != self.focus:
                raise ValueError("Refusing keyboard input")
            import win32gui as gui

            for char in event.text:
                if focus() != self.focus:
                    raise ValueError("Focus changed")
                gui.PostMessage(self.focus, 258, ord(char), 0)
            return
        dx, dy = int(event.x), int(event.y)
        x, y = self.area[0] + dx, self.area[1] + dy
        point = (x, y, 1, 1)
        if not contains(self.area, point) or not any(
            contains(m, point) for m in self.grant["monitors"][1:]
        ):
            raise ValueError("Point outside display")
        if self.name == "windows":
            import win32gui as gui

            hwnd = gui.WindowFromPoint((x, y))
            if not hwnd or not gui.IsWindowEnabled(hwnd):
                raise ValueError("No input target")
            a, b = gui.ScreenToClient(hwnd, (x, y))
            if not contains(gui.GetClientRect(hwnd), (a, b, 1, 1)):
                raise ValueError("Outside client area")
            self.bind((hwnd, a, b))
            gui.PostMessage(
                hwnd,
                {"mouse_move": 512, "mouse_down": 513, "mouse_up": 514}[event.kind],
                int(event.kind == "mouse_down"),
                a | (b << 16),
            )
        else:
            self.x_event(x, y, event.kind)

    def bind(self, destination):
        if self.destination is not None and self.destination != destination:
            raise ValueError("Target changed")
        self.destination = destination

    def x_event(self, x, y, kind):
        from Xlib import display, X
        from Xlib.protocol import event

        with closing(display.Display()) as d:
            root = d.screen().root
            window = root
            for _ in range(32):
                p = window.translate_coords(root, x, y)
                if not p.child:
                    break
                window = p.child
            else:
                raise ValueError("Window nesting limit")
            if window == root:
                raise ValueError("No client window")
            self.bind((window.id, p.x, p.y))
            if kind == "mouse_move":
                return
            down = kind == "mouse_down"
            cls = event.ButtonPress if down else event.ButtonRelease
            window.send_event(
                cls(
                    time=X.CurrentTime,
                    root=root,
                    window=window,
                    child=X.NONE,
                    root_x=x,
                    root_y=y,
                    event_x=p.x,
                    event_y=p.y,
                    state=0 if down else X.Button1Mask,
                    detail=1,
                    same_screen=1,
                ),
                event_mask=X.ButtonPressMask if down else X.ButtonReleaseMask,
                propagate=False,
            )
            d.sync()
