"""macOS layer over PyObjC (Cocoa + Quartz).

The cat logic works in a top-left-origin pixel space like Windows does. Cocoa uses
bottom-left-origin points, so this module converts: px = points * B, where B is the
largest backing scale factor of the attached screens (2 on Retina).
"""
import os
import time

import Quartz
from AppKit import NSScreen, NSEvent, NSWorkspace
from Foundation import NSURL

ANY_INPUT = getattr(Quartz, "kCGAnyInputEventType", 0xFFFFFFFF)


def backing_factor():
    try:
        return max(float(s.backingScaleFactor()) for s in NSScreen.screens()) or 1.0
    except ValueError:
        return 1.0


class Native:
    """What the cat needs to know about the desktop (same interface as win32.Native)."""

    def __init__(self):
        self.B = 1.0
        self.primary_h = 0.0
        self.screens = []        # [(monitor_rect_px, work_rect_px)]
        self._win_t = -1.0
        self._windows = {}       # window number -> (l, t, r, b) px
        self._front = 0
        self._own_pid = os.getpid()
        self.refresh_screens()

    # ---------------------------------------------------------------- screens
    def refresh_screens(self):
        self.B = backing_factor()
        scr = list(NSScreen.screens())
        if not scr:
            return
        self.primary_h = float(scr[0].frame().size.height)
        self.screens = [(self._rect_px(s.frame()), self._rect_px(s.visibleFrame())) for s in scr]

    def _rect_px(self, f):
        """Cocoa rect (bottom-left origin, points) -> (left, top, right, bottom) in px, top-left origin."""
        B, H = self.B, self.primary_h
        x, y, w, h = f.origin.x, f.origin.y, f.size.width, f.size.height
        return (int(round(x * B)), int(round((H - y - h) * B)), int(round((x + w) * B)), int(round((H - y) * B)))

    def monitor_at(self, x, y):
        best, best_d = None, None
        for mon, work in self.screens:
            if mon[0] <= x < mon[2] and mon[1] <= y < mon[3]:
                return mon, work
            dx = max(mon[0] - x, 0, x - mon[2] + 1)
            dy = max(mon[1] - y, 0, y - mon[3] + 1)
            d = dx * dx + dy * dy
            if best_d is None or d < best_d:
                best, best_d = (mon, work), d
        if best is None:
            return (0, 0, 1920, 1080), (0, 0, 1920, 1080)
        return best

    # ---------------------------------------------------------------- input
    def cursor_pos(self):
        p = NSEvent.mouseLocation()
        return int(round(p.x * self.B)), int(round((self.primary_h - p.y) * self.B))

    def idle_ms(self):
        try:
            s = Quartz.CGEventSourceSecondsSinceLastEventType(Quartz.kCGEventSourceStateCombinedSessionState, ANY_INPUT)
            return int(s * 1000)
        except Exception:
            return 0

    # ---------------------------------------------------------------- other apps' windows
    def _refresh_windows(self):
        now = time.monotonic()
        if now - self._win_t < 0.25:
            return
        self._win_t = now
        opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
        info = Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
        front_pid = int(app.processIdentifier()) if app is not None else -1
        B = self.B
        wins, front = {}, 0
        for d in info:           # front to back
            pid = int(d.get("kCGWindowOwnerPID", 0))
            if pid == self._own_pid or int(d.get("kCGWindowLayer", 1)) != 0:
                continue
            if float(d.get("kCGWindowAlpha", 1.0)) < 0.1:
                continue
            b = d.get("kCGWindowBounds")
            if not b:
                continue
            x, y, w, h = float(b["X"]), float(b["Y"]), float(b["Width"]), float(b["Height"])
            num = int(d.get("kCGWindowNumber", 0))
            wins[num] = (int(round(x * B)), int(round(y * B)), int(round((x + w) * B)), int(round((y + h) * B)))
            if not front and pid == front_pid:
                front = num
        self._windows, self._front = wins, front

    def foreground_root(self):
        self._refresh_windows()
        return self._front

    def window_frame(self, num):
        """A window's rect in px if the cat may stand on it (visible, normal level, big enough)."""
        if not num:
            return None
        self._refresh_windows()
        r = self._windows.get(num)
        if r is None:
            return None
        if r[2] - r[0] <= 200 * self.B or r[3] - r[1] <= 120 * self.B:
            return None
        mon, work = self.monitor_at((r[0] + r[2]) // 2, r[1] + 5)
        if r[0] <= work[0] and r[2] >= work[2] and r[1] <= work[1] + 2:     # zoomed to fill the screen
            return None
        return r


# ---------------------------------------------------------------- Quartz sprite loader
_SRGB = None
BGRA_PREMUL = Quartz.kCGImageAlphaPremultipliedFirst | Quartz.kCGBitmapByteOrder32Little


def srgb():
    global _SRGB
    if _SRGB is None:
        _SRGB = Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceSRGB)
    return _SRGB


def image_bytes(img, w, h):
    """Tightly packed rows of a 32-bit CGImage."""
    data = bytes(Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(img)))
    bpr = Quartz.CGImageGetBytesPerRow(img)
    if bpr == w * 4:
        return data[:w * h * 4]
    return b"".join(data[y * bpr:y * bpr + w * 4] for y in range(h))


def quartz_loader(path, cell_w, cell_h, frames, k):
    """Decode a strip and resample each cell to scale k. Returns [(w, h, premultiplied BGRA bytes)]."""
    from .sprites import scaled_size
    src = Quartz.CGImageSourceCreateWithURL(NSURL.fileURLWithPath_(path), None)
    strip = Quartz.CGImageSourceCreateImageAtIndex(src, 0, None) if src is not None else None
    if strip is None:
        raise OSError("Could not load " + path)
    w, h = scaled_size(cell_w, cell_h, k)
    out = []
    for i in range(frames):
        cell = Quartz.CGImageCreateWithImageInRect(strip, Quartz.CGRectMake(i * cell_w, 0, cell_w, cell_h))
        ctx = Quartz.CGBitmapContextCreate(None, w, h, 8, w * 4, srgb(), BGRA_PREMUL)
        Quartz.CGContextSetInterpolationQuality(ctx, Quartz.kCGInterpolationHigh)
        Quartz.CGContextSetBlendMode(ctx, Quartz.kCGBlendModeCopy)
        Quartz.CGContextDrawImage(ctx, Quartz.CGRectMake(0, 0, w, h), cell)
        out.append((w, h, image_bytes(Quartz.CGBitmapContextCreateImage(ctx), w, h)))
    return out


def make_cgimage(buf, w, h):
    """CGImage over premultiplied BGRA bytes (top row first)."""
    from Foundation import NSData
    provider = Quartz.CGDataProviderCreateWithCFData(NSData.dataWithBytes_length_(buf, len(buf)))
    return Quartz.CGImageCreate(w, h, 8, 32, w * 4, srgb(), BGRA_PREMUL, provider, None, False,
                                Quartz.kCGRenderingIntentDefault)
