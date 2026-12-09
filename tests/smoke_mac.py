# Imports the macOS layer on Linux with fake PyObjC modules, then drives PetWindow through
# startup, ticks, clicks, a drag, hover petting, every menu command and a screen change.
# This checks the Python logic only; the real Cocoa calls are checked by the macOS CI job.
import os
import sys
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


class Fake:
    """Accepts any attribute access or call."""
    def __init__(self, *a, **k): pass
    def __getattr__(self, n): return Fake()
    def __call__(self, *a, **k): return Fake()
    def __or__(self, o): return 0
    __ror__ = __or__
    def __bool__(self): return True


class FakeObjC:
    """Base for NSObject / NSView / NSPanel subclasses."""
    def __init_subclass__(cls, **kw): pass
    @classmethod
    def alloc(cls): return cls()
    def init(self): return self
    def initWithFrame_(self, r): return self
    def __getattr__(self, n): return Fake()


class P:
    def __init__(self, x, y): self.x, self.y = x, y


class Rect:
    def __init__(self, x, y, w, h): self.origin, self.size = P(x, y), types.SimpleNamespace(width=w, height=h)


class Screen:
    def __init__(self, frame, visible, b): self._f, self._v, self._b = frame, visible, b
    def frame(self): return self._f
    def visibleFrame(self): return self._v
    def backingScaleFactor(self): return self._b


state = {"mouse": P(700, 300), "b": 2.0, "ignores": []}
SCREENS = lambda: [Screen(Rect(0, 0, 1440, 900), Rect(0, 70, 1440, 805), state["b"])]   # Dock 70 pt, menu bar 25 pt


def mod(name, **attrs):
    m = types.ModuleType(name)
    m.__getattr__ = lambda n: Fake()
    for k, v in attrs.items():
        setattr(m, k, v)
    sys.modules[name] = m
    return m


class Panel(FakeObjC):
    def initWithContentRect_styleMask_backing_defer_(self, *a): return self
    def setIgnoresMouseEvents_(self, v): state["ignores"].append(v)
    def frame(self): return "frame"


mod("objc", protocolNamed=lambda n: object, super=super)
mod("Quartz", kCGWindowListOptionOnScreenOnly=1, kCGWindowListExcludeDesktopElements=16,
    kCGImageAlphaPremultipliedFirst=2, kCGBitmapByteOrder32Little=8192,
    CGWindowListCopyWindowInfo=lambda o, w: [
        {"kCGWindowOwnerPID": 123, "kCGWindowLayer": 0, "kCGWindowNumber": 77, "kCGWindowAlpha": 1.0,
         "kCGWindowBounds": {"X": 200, "Y": 300, "Width": 900, "Height": 500}}],
    CGEventSourceSecondsSinceLastEventType=lambda a, b: 1.5)
mod("AppKit", NSScreen=types.SimpleNamespace(screens=lambda: SCREENS()),
    NSEvent=types.SimpleNamespace(mouseLocation=lambda: state["mouse"]),
    NSWorkspace=types.SimpleNamespace(sharedWorkspace=lambda: types.SimpleNamespace(
        frontmostApplication=lambda: types.SimpleNamespace(processIdentifier=lambda: 123))),
    NSView=FakeObjC, NSPanel=Panel, NSWindowStyleMaskBorderless=0, NSWindowStyleMaskNonactivatingPanel=128)
mod("Foundation", NSObject=FakeObjC, NSMakeRect=lambda *a: a, NSMakeSize=lambda *a: a)
helper = mod("PyObjCTools.AppHelper")
mod("PyObjCTools", AppHelper=helper)

from desktopcat import macos, mac_app, settings  # noqa: E402
from desktopcat.sprites import SpriteBank, pillow_loader  # noqa: E402

settings.Settings.save = lambda self: None
mac_app.get_autostart = lambda: False
mac_app.set_autostart = lambda on, s: print("autostart ->", on)

nat = macos.Native()
print("B", nat.B, "screens", nat.screens)
assert nat.screens[0] == ((0, 0, 2880, 1800), (0, 50, 2880, 1660)), nat.screens
assert nat.cursor_pos() == (1400, 1200)
assert nat.foreground_root() == 77 and nat.window_frame(77) == (400, 600, 2200, 1600)
assert nat.monitor_at(5000, 100)[0] == (0, 0, 2880, 1800)
assert nat.idle_ms() == 1500

bank = SpriteBank(os.path.join(ROOT, "Sprites"), pillow_loader)
pet = mac_app.PetWindow(settings.Settings(), bank, "/x/DesktopCat.pyw")
pet.start()
print("scale", bank.scale, "canvas", pet.cw, pet.ch, "cat", round(pet.cat.x), round(pet.cat.y))
assert bank.scale == 4.0 and pet.cat.y == 1660        # Medium (2.0) x Retina, standing on the Dock
for i in range(600):
    pet.tick()
# hover over the cat: mouse events switch on, wiggling pets it
cx, cy = int(pet.cat.x), int(pet.cat.y) - 60
state["mouse"] = P(cx / 2, 900 - cy / 2)
pet.tick()
print("over cat:", pet.over_cat(cx, cy), "ignores history", state["ignores"])
assert state["ignores"][0] is True and state["ignores"][-1] is False
for k in range(8):
    state["mouse"] = P(cx / 2 + (8 if k % 2 else -8), 900 - cy / 2)
    pet.tick()
pet.on_mouse_down(1); pet.on_mouse_up()
pet.on_mouse_down(2); pet.on_mouse_up()
pet.on_mouse_down(1)
state["mouse"] = P(cx / 2 + 100, 900 - cy / 2 - 100)
for i in range(30):
    pet.tick()
assert pet.dragging and pet.cat.is_dragged
pet.on_mouse_up()
for i in range(200):
    pet.tick()
for c in [mac_app.CMD_COME, mac_app.CMD_PLAY, mac_app.CMD_NAP, mac_app.CMD_CHASE, mac_app.CMD_CLIMB,
          mac_app.CMD_HIDEFULL, mac_app.CMD_SIZE0, mac_app.CMD_SIZE0 + 1, mac_app.CMD_SIZE0 + 3, mac_app.CMD_AUTOSTART]:
    pet.command(c)
    for i in range(20):
        pet.tick()
pet.fill_menu(Fake())
pet.show_menu(None, None)
state["b"] = 1.0                       # moved to a non-Retina screen
x_before = pet.cat.x
pet.screens_changed()
for i in range(300):
    pet.tick()
print("after screen change: B", pet.B, "scale", bank.scale, "x", round(x_before), "->", round(pet.cat.x))
assert pet.B == 1.0 and bank.scale == 3.0
print("frames rendered", pet.stats["frames"], "anims", sorted(pet.stats["anims"]))
log = os.path.join(settings.data_dir(), "error.log")
print("error log:", open(log).read() if os.path.exists(log) else "none")
print("OK")
