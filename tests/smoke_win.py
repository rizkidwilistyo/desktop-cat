# Imports the Windows layer on Linux with fake DLLs, then drives PetWindow through
# startup, ticks, mouse messages, the tray and every menu command.
import sys, ctypes, types
import os; ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT)
class FakeFn:
    def __init__(s, name): s.name = name; s.restype = None; s.argtypes = None
    def __call__(s, *a): return 0
class FakeDLL:
    def __init__(s, name, **kw): s._n = name
    def __getattr__(s, n): f = FakeFn(n); setattr(s, n, f); return f
ctypes.WinDLL = FakeDLL
ctypes.WINFUNCTYPE = ctypes.CFUNCTYPE
ctypes.windll = types.SimpleNamespace(user32=FakeDLL("u"))
ctypes.get_last_error = lambda: 0
from desktopcat import win32 as w
from desktopcat import app, settings
from desktopcat.sprites import SpriteBank, pillow_loader
keep = []
def dib(dc, bi, usage, pbits, sec, off):
    b = bi._obj; n = b.biWidth * abs(b.biHeight) * 4
    buf = (ctypes.c_ubyte * n)(); keep.append(buf)
    pbits._obj.value = ctypes.addressof(buf); return 77
def cursor(p): p._obj.x, p._obj.y = 800, 700; return 1
def mi(hm, p): o = p._obj; o.rcMonitor.right, o.rcMonitor.bottom = 1920, 1080; o.rcWork.right, o.rcWork.bottom = 1920, 1032; return 1
menu_cmd = [0]
w.CreateDIBSection = dib; w.GetCursorPos = cursor; w.GetMonitorInfoW = mi
w.RegisterClassExW = lambda wc: 1; w.CreateWindowExW = lambda *a: 1234
w.GetDpiForWindow = lambda hwnd: 120
w.CreateCompatibleDC = lambda dc: 5; w.CreateIconIndirect = lambda ii: 9
w.TrackPopupMenu = lambda *a: menu_cmd[0]
w.GetMessageW = lambda *a: 0
w.IsWindow = w.IsWindowVisible = lambda h: 1
ulw = [0]
def ULW(*a): ulw[0] += 1; return 1
w.UpdateLayeredWindow = ULW
settings.get_autostart = lambda: False
app.get_autostart = lambda: False
app.set_autostart = lambda on, s: print("autostart ->", on)
settings.Settings.save = lambda self: None
bank = SpriteBank(os.path.join(ROOT, "Sprites"), pillow_loader)
pw = app.PetWindow(settings.Settings(), bank, "/x/DesktopCat.pyw")
pw.run()
print("scale", bank.scale, "canvas", pw.cw, pw.ch)
P = pw._wndproc
import time
for i in range(400):
    P(1234, w.WM_TIMER, 1, 0)
P(1234, w.WM_MOUSEMOVE, 0, 0); P(1234, w.WM_LBUTTONDOWN, 0, 0); P(1234, w.WM_LBUTTONUP, 0, 0)
P(1234, w.WM_LBUTTONDBLCLK, 0, 0); P(1234, w.WM_SETCURSOR, 0, 0)
P(1234, app.WM_TRAY, 1, w.WM_LBUTTONUP)
for c in [app.CMD_COME, app.CMD_PLAY, app.CMD_NAP, app.CMD_CHASE, app.CMD_CLIMB, app.CMD_HIDEFULL,
          app.CMD_SIZE0, app.CMD_SIZE0 + 1, app.CMD_SIZE0 + 3, app.CMD_AUTOSTART, app.CMD_QUIT]:
    menu_cmd[0] = c; P(1234, w.WM_RBUTTONUP, 0, 0)
    for i in range(20): P(1234, w.WM_TIMER, 1, 0)
print("size now", pw.cfg.size, "scale", bank.scale, "layered updates", ulw[0])
import os
log = os.path.join(settings.data_dir(), "error.log")
print("error log:", open(log).read() if os.path.exists(log) else "none")
