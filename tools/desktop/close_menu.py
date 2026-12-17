import win32gui,win32process,win32con,win32api,ctypes,ctypes.wintypes as wt
import sys
w=int(sys.argv[1])
if not (w==win32gui.GetForegroundWindow()): raise RuntimeError("Window changed")
tid,pid=win32process.GetWindowThreadProcessId(w)
if not (win32gui.GetWindowText(w)=='GeoLibre Desktop'): raise RuntimeError("Window changed")
class GI(ctypes.Structure):
 _fields_=[('size',wt.DWORD),('flags',wt.DWORD),('active',wt.HWND),('focus',wt.HWND),('rest',wt.HWND*4),('rc',wt.RECT)]
g=GI();g.size=ctypes.sizeof(GI)
if not (ctypes.windll.user32.GetGUIThreadInfo(tid,ctypes.byref(g))): raise RuntimeError("Window changed")
if not (win32gui.IsChild(w,g.focus) or w==g.focus): raise RuntimeError("Window changed")
win32gui.PostMessage(g.focus,win32con.WM_KEYDOWN,27,0x10001)
win32gui.PostMessage(g.focus,win32con.WM_KEYUP,27,0xc0010001)
