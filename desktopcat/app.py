"""The cat's window: a borderless, per-pixel-alpha, always-on-top, never-activated tool
window. Transparent pixels are click-through, so it never blocks your work."""
import ctypes
import math
import os
import time
import traceback
from ctypes import wintypes as W

from . import win32 as w
from .cat import Cat
from .render import compose
from .settings import SIZES, Settings, data_dir, get_autostart, set_autostart
from .sprites import SpriteBank

CLASS_NAME = "DesktopCatPyWindow"
WM_TRAY = w.WM_APP + 1
TIMER_ID = 1

CMD_COME, CMD_PLAY, CMD_NAP, CMD_CHASE, CMD_CLIMB, CMD_HIDEFULL, CMD_AUTOSTART, CMD_QUIT = range(1, 9)
CMD_SIZE0 = 20


def log_error(text):
    try:
        os.makedirs(data_dir(), exist_ok=True)
        with open(os.path.join(data_dir(), "error.log"), "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
    except OSError:
        pass


class PetWindow:
    def __init__(self, cfg, bank, script_path):
        self.cfg, self.bank, self.script = cfg, bank, script_path
        self.nat = w.Native()
        self.hwnd = 0
        self.mem_dc = self.dib = self.old_bmp = 0
        self.bits = None
        self.canvas = None
        self.cw = self.ch = 0
        self.cat = None
        self.tray_icon = 0
        self.taskbar_created = 0
        self.hidden = False
        self.t0 = time.perf_counter()
        self.last_t = self.slow_t = self.topmost_t = 0.0
        self.r_state = None       # last rendered (anim, frame, facing)
        self.r_pos = None
        self.down = self.dragging = False
        self.down_x = self.down_y = 0
        self._proc = w.WNDPROC(self._wndproc)    # keep a reference so it isn't collected

    # ------------------------------------------------------------ setup / loop
    def run(self):
        inst = w.GetModuleHandleW(None)
        wc = w.WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(w.WNDCLASSEXW)
        wc.style = w.CS_DBLCLKS
        wc.lpfnWndProc = self._proc
        wc.hInstance = inst
        wc.hCursor = w.LoadCursorW(None, ctypes.c_void_p(w.IDC_HAND))
        wc.lpszClassName = CLASS_NAME
        if not w.RegisterClassExW(ctypes.byref(wc)):
            raise OSError("RegisterClassEx failed: %d" % ctypes.get_last_error())
        self.hwnd = w.h(w.CreateWindowExW(w.WS_EX_LAYERED | w.WS_EX_TOOLWINDOW | w.WS_EX_TOPMOST | w.WS_EX_NOACTIVATE,
                                          CLASS_NAME, "Desktop Cat", w.WS_POPUP, 0, 0, 1, 1, None, None, inst, None))
        if not self.hwnd:
            raise OSError("CreateWindowEx failed: %d" % ctypes.get_last_error())
        self.nat.self_hwnd = self.hwnd

        self.apply_scale()
        self.cat = Cat(self.bank, self.cfg, self.nat)
        self.taskbar_created = w.RegisterWindowMessageW("TaskbarCreated")
        self.add_tray_icon()
        self.render(force=True)
        w.ShowWindow(self.hwnd, w.SW_SHOWNOACTIVATE)
        w.SetTimer(self.hwnd, TIMER_ID, 15, None)

        msg = W.MSG()
        while w.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            w.TranslateMessage(ctypes.byref(msg))
            w.DispatchMessageW(ctypes.byref(msg))
        self.remove_tray_icon()

    # ------------------------------------------------------------ scale / canvas
    def current_scale(self):
        dpi = w.GetDpiForWindow(self.hwnd) if (self.hwnd and w.GetDpiForWindow) else 96
        dpi = dpi or 96
        return round(self.cfg.size * dpi / 96.0 * 4) / 4      # quantise so we don't rescale constantly

    def apply_scale(self):
        s = self.current_scale()
        if abs(s - self.bank.scale) < 0.001 and self.dib:
            return
        self.bank.set_scale(s)
        pad = int(math.ceil(4 * s))
        self.cw = self.bank.max_w + pad * 2
        self.ch = self.bank.max_above + self.bank.max_below + pad
        if self.mem_dc:
            w.SelectObject(self.mem_dc, self.old_bmp)
            w.DeleteObject(self.dib)
            w.DeleteDC(self.mem_dc)
        screen = w.GetDC(None)
        self.mem_dc = w.h(w.CreateCompatibleDC(screen))
        w.ReleaseDC(None, screen)
        bi = w.BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(w.BITMAPINFOHEADER)
        bi.biWidth, bi.biHeight, bi.biPlanes, bi.biBitCount = self.cw, -self.ch, 1, 32
        bits = ctypes.c_void_p()
        self.dib = w.h(w.CreateDIBSection(self.mem_dc, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0))
        if not self.dib:
            raise OSError("CreateDIBSection failed")
        self.bits = bits.value
        self.canvas = memoryview((ctypes.c_ubyte * (self.cw * self.ch * 4)).from_address(self.bits)).cast("B")
        self.old_bmp = w.SelectObject(self.mem_dc, self.dib)
        self.r_state = None

    @property
    def anchor_x(self):
        return self.cw // 2

    @property
    def anchor_y(self):      # paw line inside the canvas
        return self.ch - self.bank.max_below - int(math.ceil(2 * self.bank.scale))

    # ------------------------------------------------------------ rendering
    def render(self, force=False):
        cat = self.cat
        if cat is None:
            return
        state = (cat.anim, cat.frame_index, cat.facing)
        pos = (int(round(cat.x)) - self.anchor_x, int(round(cat.y)) - self.anchor_y)
        changed = force or state != self.r_state
        if not changed and pos == self.r_pos:
            return
        if changed:
            ctypes.memset(self.bits, 0, self.cw * self.ch * 4)
            compose(self.canvas, self.cw, self.ch, cat.anim.frames[cat.frame_index],
                    self.anchor_x, self.anchor_y, cat.facing < 0)
        dst = W.POINT(*pos)
        size = W.SIZE(self.cw, self.ch)
        src = W.POINT(0, 0)
        blend = w.BLENDFUNCTION(w.AC_SRC_OVER, 0, 255, w.AC_SRC_ALPHA)
        w.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(dst), ctypes.byref(size), self.mem_dc,
                              ctypes.byref(src), 0, ctypes.byref(blend), w.ULW_ALPHA)
        self.r_state, self.r_pos = state, pos

    # ------------------------------------------------------------ main loop tick
    def tick(self):
        t = time.perf_counter() - self.t0
        dt = min(0.05, t - self.last_t)
        self.last_t = t
        cx, cy = self.nat.cursor_pos()
        if t - self.slow_t > 1.0:
            self.slow_t = t
            self.apply_scale()
            self.update_fullscreen_hiding()
        if t - self.topmost_t > 2.0:
            self.topmost_t = t
            if not self.hidden:
                w.SetWindowPos(self.hwnd, w.HWND_TOPMOST, 0, 0, 0, 0, w.SWP_NOMOVE | w.SWP_NOSIZE | w.SWP_NOACTIVATE)
        if self.dragging:
            self.cat.drag_to(cx, cy)
        self.cat.update(dt, cx, cy)
        if not self.hidden:
            self.render()

    def update_fullscreen_hiding(self):
        hide = False
        if self.cfg.hide_in_fullscreen:
            fg = w.h(w.GetForegroundWindow())
            if fg and fg != self.hwnd and fg != w.h(w.GetShellWindow()):
                cls = w.class_name(fg)
                r = W.RECT()
                if cls not in ("Progman", "WorkerW", "Shell_TrayWnd") and w.GetWindowRect(fg, ctypes.byref(r)):
                    mon, _ = w.monitor_at((r.left + r.right) // 2, (r.top + r.bottom) // 2)
                    hide = r.left <= mon[0] and r.top <= mon[1] and r.right >= mon[2] and r.bottom >= mon[3]
        if hide != self.hidden:
            self.hidden = hide
            w.ShowWindow(self.hwnd, w.SW_HIDE if hide else w.SW_SHOWNOACTIVATE)
            if not hide:
                self.render(force=True)

    # ------------------------------------------------------------ window procedure
    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            r = self.handle(hwnd, msg, wparam, lparam)
            if r is not None:
                return r
        except Exception:
            log_error(traceback.format_exc())
        return w.DefWindowProcW(hwnd, msg, wparam, lparam)

    def handle(self, hwnd, msg, wparam, lparam):
        if msg == w.WM_TIMER:
            self.tick()
            return 0
        if msg == w.WM_MOUSEACTIVATE:
            return w.MA_NOACTIVATE
        if msg == w.WM_SETCURSOR:
            w.SetCursor(w.LoadCursorW(None, ctypes.c_void_p(w.IDC_SIZEALL if self.dragging else w.IDC_HAND)))
            return 1
        if msg == w.WM_LBUTTONDOWN:
            x, y = self.nat.cursor_pos()
            self.down, self.dragging, self.down_x, self.down_y = True, False, x, y
            w.SetCapture(hwnd)
            return 0
        if msg == w.WM_MOUSEMOVE:
            x, y = self.nat.cursor_pos()
            if self.down:
                if not self.dragging and (abs(x - self.down_x) > 4 or abs(y - self.down_y) > 4):
                    self.dragging = True
                    self.cat.begin_drag(self.down_x, self.down_y)
            else:
                self.cat.on_pet(x)
            return 0
        if msg == w.WM_LBUTTONUP:
            was_drag, was_down = self.dragging, self.down
            self.down = self.dragging = False
            w.ReleaseCapture()
            if was_drag:
                self.cat.end_drag()
            elif was_down:
                self.cat.on_click()
            return 0
        if msg == w.WM_CAPTURECHANGED:
            if self.dragging:
                self.dragging = self.down = False
                self.cat.end_drag()
            return 0
        if msg == w.WM_LBUTTONDBLCLK:
            self.cat.on_double_click()
            return 0
        if msg == w.WM_RBUTTONUP:
            self.show_menu()
            return 0
        if msg == WM_TRAY:
            ev = (lparam or 0) & 0xFFFF
            if ev == w.WM_RBUTTONUP:
                self.show_menu()
            elif ev in (w.WM_LBUTTONUP, w.WM_LBUTTONDBLCLK):
                self.cat.come_here()
            return 0
        if msg in (w.WM_DISPLAYCHANGE, w.WM_DPICHANGED):
            self.apply_scale()
            self.render(force=True)
            return 0
        if msg == w.WM_DESTROY:
            w.PostQuitMessage(0)
            return 0
        if self.taskbar_created and msg == self.taskbar_created:
            self.add_tray_icon()
            return 0
        return None

    # ------------------------------------------------------------ tray icon + menu
    def _tray_data(self):
        d = w.NOTIFYICONDATAW()
        d.cbSize = ctypes.sizeof(w.NOTIFYICONDATAW)
        d.hWnd = self.hwnd
        d.uID = 1
        d.uCallbackMessage = WM_TRAY
        d.hIcon = self.tray_icon
        d.szTip = "Desktop Cat (right-click for options)"
        return d

    def add_tray_icon(self):
        if not self.tray_icon:
            self.tray_icon = self.make_icon()
        d = self._tray_data()
        d.uFlags = w.NIF_MESSAGE | w.NIF_ICON | w.NIF_TIP
        w.Shell_NotifyIconW(w.NIM_ADD, ctypes.byref(d))

    def remove_tray_icon(self):
        d = self._tray_data()
        w.Shell_NotifyIconW(w.NIM_DELETE, ctypes.byref(d))

    def make_icon(self):
        """32x32 icon: head and shoulders of the first idle frame, box-filtered."""
        N = 32
        f = self.bank.get("idle").frames[0]
        side = min(f.w, f.h)
        s = side / N
        off_x = f.w - side       # the face is on the right side of the sitting pose
        px = f.px
        out = bytearray(N * N * 4)
        for y in range(N):
            for x in range(N):
                acc = [0, 0, 0, 0]
                cnt = 0
                for sy in range(int(y * s), min(int((y + 1) * s), f.h)):
                    for sx in range(int(x * s) + off_x, min(int((x + 1) * s) + off_x, f.w)):
                        o = (sy * f.w + sx) * 4
                        acc[0] += px[o]; acc[1] += px[o + 1]; acc[2] += px[o + 2]; acc[3] += px[o + 3]
                        cnt += 1
                if cnt:
                    a = acc[3] / cnt
                    o = (y * N + x) * 4
                    if a > 0:      # icons want straight (not premultiplied) colour
                        for c in range(3):
                            out[o + c] = min(255, int(acc[c] / cnt * 255 / a + 0.5))
                    out[o + 3] = int(a + 0.5)
        bi = w.BITMAPINFOHEADER()
        bi.biSize = ctypes.sizeof(w.BITMAPINFOHEADER)
        bi.biWidth, bi.biHeight, bi.biPlanes, bi.biBitCount = N, -N, 1, 32
        screen = w.GetDC(None)
        bits = ctypes.c_void_p()
        color = w.CreateDIBSection(screen, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
        w.ReleaseDC(None, screen)
        ctypes.memmove(bits.value, bytes(out), len(out))
        mask = w.CreateBitmap(N, N, 1, 1, None)
        ii = w.ICONINFO(True, 0, 0, mask, color)
        icon = w.h(w.CreateIconIndirect(ctypes.byref(ii)))
        w.DeleteObject(color)
        w.DeleteObject(mask)
        return icon

    def show_menu(self):
        cfg = self.cfg
        m = w.CreatePopupMenu()
        add = w.AppendMenuW
        add(m, w.MF_STRING | w.MF_GRAYED, 0, "Desktop Cat")
        add(m, w.MF_SEPARATOR, 0, None)
        add(m, w.MF_STRING, CMD_COME, "Come here!")
        add(m, w.MF_STRING, CMD_PLAY, "Play with the ball")
        add(m, w.MF_STRING, CMD_NAP, "Take a nap")
        add(m, w.MF_SEPARATOR, 0, None)
        add(m, w.MF_STRING | (w.MF_CHECKED if cfg.chase_cursor else 0), CMD_CHASE, "Chase my mouse cursor")
        add(m, w.MF_STRING | (w.MF_CHECKED if cfg.climb_windows else 0), CMD_CLIMB, "Climb onto windows")
        add(m, w.MF_STRING | (w.MF_CHECKED if cfg.hide_in_fullscreen else 0), CMD_HIDEFULL,
            "Hide during full-screen apps")
        sub = w.CreatePopupMenu()
        for i, (label, val) in enumerate(SIZES):
            add(sub, w.MF_STRING | (w.MF_CHECKED if abs(cfg.size - val) < 1e-6 else 0), CMD_SIZE0 + i, label)
        add(m, w.MF_POPUP, sub, "Size")
        add(m, w.MF_STRING | (w.MF_CHECKED if get_autostart() else 0), CMD_AUTOSTART, "Start with Windows")
        add(m, w.MF_SEPARATOR, 0, None)
        add(m, w.MF_STRING, CMD_QUIT, "Quit")

        x, y = self.nat.cursor_pos()
        w.SetForegroundWindow(self.hwnd)      # required so the menu closes when clicking elsewhere
        cmd = w.TrackPopupMenu(m, w.TPM_RIGHTBUTTON | w.TPM_RETURNCMD | w.TPM_NONOTIFY, x, y, 0, self.hwnd, None)
        w.DestroyMenu(m)
        w.PostMessageW(self.hwnd, 0, 0, 0)

        if cmd == CMD_COME:
            self.cat.come_here()
        elif cmd == CMD_NAP:
            self.cat.nap()
        elif cmd == CMD_PLAY:
            self.cat.play_now()
        elif cmd == CMD_CHASE:
            cfg.chase_cursor = not cfg.chase_cursor; cfg.save()
        elif cmd == CMD_CLIMB:
            cfg.climb_windows = not cfg.climb_windows; cfg.save()
        elif cmd == CMD_HIDEFULL:
            cfg.hide_in_fullscreen = not cfg.hide_in_fullscreen; cfg.save()
        elif CMD_SIZE0 <= cmd < CMD_SIZE0 + len(SIZES):
            cfg.size = SIZES[cmd - CMD_SIZE0][1]; cfg.save()
            self.apply_scale()
            self.render(force=True)
        elif cmd == CMD_AUTOSTART:
            set_autostart(not get_autostart(), self.script)
        elif cmd == CMD_QUIT:
            w.DestroyWindow(self.hwnd)


def main(script_path):
    try:
        if w.SetProcessDpiAwarenessContext:
            w.SetProcessDpiAwarenessContext(ctypes.c_void_p(w.DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2))
        mutex = w.CreateMutexW(None, True, "Local\\DesktopCat.Py.SingleInstance")
        if ctypes.get_last_error() == w.ERROR_ALREADY_EXISTS:
            return           # already running: the tray icon has the menu
        root = os.path.dirname(os.path.abspath(script_path))
        bank = SpriteBank(os.path.join(root, "Sprites"), w.gdiplus_loader)
        PetWindow(Settings.load(), bank, script_path).run()
        del mutex
    except Exception:
        log_error(traceback.format_exc())
        try:
            ctypes.windll.user32.MessageBoxW(None, "Desktop Cat could not start.\n\nDetails were saved to:\n"
                                             + os.path.join(data_dir(), "error.log"), "Desktop Cat", 0x10)
        except Exception:
            pass
