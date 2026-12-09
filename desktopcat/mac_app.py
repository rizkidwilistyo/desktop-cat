"""The cat's window on macOS: a borderless, transparent, non-activating panel that floats
above other windows on every Space. It ignores the mouse except while the pointer is over
the cat itself, so clicks around the cat go through to whatever is underneath. A menu-bar
icon takes the place of the Windows tray icon."""
import fcntl
import math
import os
import time
import traceback

import objc
import Quartz
from AppKit import (NSApplication, NSApplicationActivationPolicyAccessory, NSBackingStoreBuffered, NSColor,
                    NSImage, NSMenu, NSMenuItem, NSPanel, NSStatusBar, NSStatusWindowLevel, NSView,
                    NSVariableStatusItemLength, NSWindowStyleMaskBorderless, NSWindowStyleMaskNonactivatingPanel,
                    NSAlert)
from Foundation import (NSObject, NSMakeRect, NSMakeSize, NSNotificationCenter, NSRunLoop, NSRunLoopCommonModes,
                        NSTimer)

from . import macos
from .cat import Cat
from .render import compose
from .settings import SIZES, Settings, data_dir, get_autostart, set_autostart
from .sprites import SpriteBank

CMD_COME, CMD_PLAY, CMD_NAP, CMD_CHASE, CMD_CLIMB, CMD_HIDEFULL, CMD_AUTOSTART, CMD_QUIT = range(1, 9)
CMD_SIZE0 = 20

# NSWindowCollectionBehavior bits
CB_ALL_SPACES, CB_STATIONARY, CB_IGNORES_CYCLE, CB_FULLSCREEN_AUX = 1 << 0, 1 << 4, 1 << 6, 1 << 8
ON, OFF = 1, 0      # NSControlStateValueOn / Off


def log_error(text):
    try:
        os.makedirs(data_dir(), exist_ok=True)
        with open(os.path.join(data_dir(), "error.log"), "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
    except OSError:
        pass


def guarded(fn):
    """Cocoa callbacks must not raise: log instead."""
    def wrapper(*a):
        try:
            return fn(*a)
        except Exception:
            log_error(traceback.format_exc())
    return wrapper


class CatView(NSView):
    """Shows the canvas through its layer and forwards mouse clicks to the PetWindow."""

    def isFlipped(self):
        return True

    def acceptsFirstMouse_(self, event):
        return True

    def mouseDown_(self, event):
        self.pet.on_mouse_down(int(event.clickCount()))

    def mouseDragged_(self, event):
        pass                 # the tick follows the pointer while the button is held

    def mouseUp_(self, event):
        self.pet.on_mouse_up()

    def rightMouseDown_(self, event):
        self.pet.show_menu(event, self)


try:
    _MENU_DELEGATE = [objc.protocolNamed("NSMenuDelegate")]
except Exception:
    _MENU_DELEGATE = []


class Bridge(NSObject, protocols=_MENU_DELEGATE):
    """Target for the timer, menu items and notifications."""

    def tick_(self, timer):
        guarded(self.pet.tick)()

    def menuAction_(self, sender):
        guarded(self.pet.command)(int(sender.tag()))

    def menuNeedsUpdate_(self, menu):
        guarded(self.pet.fill_menu)(menu)

    def screensChanged_(self, note):
        guarded(self.pet.screens_changed)()


class PetWindow:
    def __init__(self, cfg, bank, script_path):
        self.cfg, self.bank, self.script = cfg, bank, script_path
        self.nat = macos.Native()
        self.B = self.nat.B
        self.canvas = None
        self.cw = self.ch = 0
        self.cat = None
        self.win = self.view = self.status_item = self.timer = None
        self.t0 = time.perf_counter()
        self.last_t = self.slow_t = 0.0
        self.r_state = self.r_pos = self.r_size = None
        self.down = self.dragging = False
        self.down_x = self.down_y = 0
        self.mouse_on = False
        self.last_cursor = (0, 0)
        self.stats = {"ticks": 0, "frames": 0, "anims": set()}
        self.bridge = Bridge.alloc().init()
        self.bridge.pet = self

    # ------------------------------------------------------------ setup
    def start(self):
        style = NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel
        win = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 10, 10), style, NSBackingStoreBuffered, False)
        win.setOpaque_(False)
        win.setBackgroundColor_(NSColor.clearColor())
        win.setHasShadow_(False)
        win.setLevel_(NSStatusWindowLevel)
        win.setHidesOnDeactivate_(False)
        win.setFloatingPanel_(True)
        win.setBecomesKeyOnlyIfNeeded_(True)
        win.setReleasedWhenClosed_(False)
        win.setIgnoresMouseEvents_(True)
        self.win = win
        self.apply_spaces()
        view = CatView.alloc().initWithFrame_(NSMakeRect(0, 0, 10, 10))
        view.pet = self
        view.setWantsLayer_(True)
        layer = view.layer()
        layer.setMagnificationFilter_(Quartz.kCAFilterNearest)
        layer.setContentsGravity_(Quartz.kCAGravityResize)
        win.setContentView_(view)
        self.view = view

        self.apply_scale()
        self.cat = Cat(self.bank, self.cfg, self.nat)
        self.render(force=True)
        win.orderFrontRegardless()
        self.add_status_item()

        self.timer = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
            1 / 60.0, self.bridge, "tick:", None, True)
        NSRunLoop.currentRunLoop().addTimer_forMode_(self.timer, NSRunLoopCommonModes)
        NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
            self.bridge, "screensChanged:", "NSApplicationDidChangeScreenParametersNotification", None)

    def apply_spaces(self):
        """Show on every Space; only over full-screen apps if the user wants that."""
        cb = CB_ALL_SPACES | CB_STATIONARY | CB_IGNORES_CYCLE
        if not self.cfg.hide_in_fullscreen:
            cb |= CB_FULLSCREEN_AUX
        self.win.setCollectionBehavior_(cb)

    # ------------------------------------------------------------ scale / canvas
    def apply_scale(self):
        s = round(self.cfg.size * self.B * 4) / 4
        if abs(s - self.bank.scale) < 0.001 and self.canvas is not None:
            return
        self.bank.set_scale(s)
        pad = int(math.ceil(4 * s))
        self.cw = self.bank.max_w + pad * 2
        self.ch = self.bank.max_above + self.bank.max_below + pad
        self.canvas = bytearray(self.cw * self.ch * 4)
        self.blank = bytes(len(self.canvas))
        self.r_state = None

    def screens_changed(self):
        old = self.B
        self.nat.refresh_screens()
        self.B = self.nat.B
        cat = self.cat
        if cat is not None and abs(old - self.B) > 0.01:
            k = self.B / old
            cat.x *= k
            cat.y *= k
            self.apply_scale()
        if cat is not None and not cat.is_dragged:
            cat.plat = cat._ground_at(cat.x, cat.y)
            cat._start_fall(0, 0)          # drop onto whatever is under it now
        self.render(force=True)

    @property
    def anchor_x(self):
        return self.cw // 2

    @property
    def anchor_y(self):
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
            self.canvas[:] = self.blank
            compose(memoryview(self.canvas), self.cw, self.ch, cat.anim.frames[cat.frame_index],
                    self.anchor_x, self.anchor_y, cat.facing < 0)
            img = macos.make_cgimage(bytes(self.canvas), self.cw, self.ch)
            Quartz.CATransaction.begin()
            Quartz.CATransaction.setDisableActions_(True)
            self.view.layer().setContents_(img)
            Quartz.CATransaction.commit()
            self.stats["frames"] += 1
            self.stats["anims"].add(cat.anim.name)
        B, size = self.B, (self.cw, self.ch)
        w_pt, h_pt = self.cw / B, self.ch / B
        x_pt = pos[0] / B
        y_pt = self.nat.primary_h - pos[1] / B - h_pt          # Cocoa: bottom-left origin
        if size != self.r_size:
            self.win.setFrame_display_(NSMakeRect(x_pt, y_pt, w_pt, h_pt), False)
            self.r_size = size
        else:
            self.win.setFrameOrigin_((x_pt, y_pt))
        self.r_state, self.r_pos = state, pos

    # ------------------------------------------------------------ main loop tick
    def tick(self):
        t = time.perf_counter() - self.t0
        dt = min(0.05, t - self.last_t)
        self.last_t = t
        self.stats["ticks"] += 1
        cx, cy = self.nat.cursor_pos()
        if t - self.slow_t > 2.0:
            self.slow_t = t
            if abs(macos.backing_factor() - self.B) > 0.01:
                self.screens_changed()
        if self.dragging:
            self.cat.drag_to(cx, cy)
        elif self.down and (abs(cx - self.down_x) > 4 * self.B or abs(cy - self.down_y) > 4 * self.B):
            self.dragging = True
            self.cat.begin_drag(self.down_x, self.down_y)
        self.cat.update(dt, cx, cy)
        self.render()
        self.update_mouse(cx, cy)

    def over_cat(self, cx, cy):
        if self.r_pos is None:
            return False
        ix, iy = cx - self.r_pos[0], cy - self.r_pos[1]
        if not (0 <= ix < self.cw and 0 <= iy < self.ch):
            return False
        return self.canvas[(iy * self.cw + ix) * 4 + 3] > 8

    def update_mouse(self, cx, cy):
        """Take mouse events only while the pointer is on the cat (or a click is in progress)."""
        hit = self.down or self.over_cat(cx, cy)
        if hit != self.mouse_on:
            self.mouse_on = hit
            self.win.setIgnoresMouseEvents_(not hit)
        if hit and not self.down and (cx, cy) != self.last_cursor:
            self.cat.on_pet(cx)               # moving the pointer over the cat pets it
        self.last_cursor = (cx, cy)

    # ------------------------------------------------------------ mouse
    def on_mouse_down(self, clicks):
        x, y = self.nat.cursor_pos()
        if clicks >= 2:
            self.down = False
            self.cat.on_double_click()
            return
        self.down, self.dragging, self.down_x, self.down_y = True, False, x, y

    def on_mouse_up(self):
        was_drag, was_down = self.dragging, self.down
        self.down = self.dragging = False
        if was_drag:
            self.cat.end_drag()
        elif was_down:
            self.cat.on_click()

    # ------------------------------------------------------------ menu-bar icon + menu
    def add_status_item(self):
        self.status_item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        button = self.status_item.button()
        icon = self.make_icon()
        if icon is not None:
            button.setImage_(icon)
        else:
            button.setTitle_("Cat")
        button.setToolTip_("Desktop Cat")
        menu = NSMenu.alloc().init()
        menu.setDelegate_(self.bridge)
        self.fill_menu(menu)
        self.status_item.setMenu_(menu)
        self.status_menu = menu

    def make_icon(self):
        """Head and shoulders of the first idle frame, 18 points tall."""
        try:
            f = self.bank.get("idle").frames[0]
            side = min(f.w, f.h)
            off_x = f.w - side          # the face is on the right side of the sitting pose
            rows = [f.px[(y * f.w + off_x) * 4:(y * f.w + off_x + side) * 4] for y in range(side)]
            img = macos.make_cgimage(b"".join(rows), side, side)
            return NSImage.alloc().initWithCGImage_size_(img, NSMakeSize(18, 18))
        except Exception:
            log_error(traceback.format_exc())
            return None

    def _item(self, menu, title, cmd=0, checked=False):
        it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, "menuAction:" if cmd else None, "")
        if cmd:
            it.setTarget_(self.bridge)
            it.setTag_(cmd)
        else:
            it.setEnabled_(False)
        it.setState_(ON if checked else OFF)
        menu.addItem_(it)
        return it

    def fill_menu(self, menu):
        cfg = self.cfg
        menu.removeAllItems()
        menu.setAutoenablesItems_(False)
        self._item(menu, "Desktop Cat")
        menu.addItem_(NSMenuItem.separatorItem())
        self._item(menu, "Come here!", CMD_COME)
        self._item(menu, "Play with the ball", CMD_PLAY)
        self._item(menu, "Take a nap", CMD_NAP)
        menu.addItem_(NSMenuItem.separatorItem())
        self._item(menu, "Chase my mouse cursor", CMD_CHASE, cfg.chase_cursor)
        self._item(menu, "Climb onto windows", CMD_CLIMB, cfg.climb_windows)
        self._item(menu, "Hide during full-screen apps", CMD_HIDEFULL, cfg.hide_in_fullscreen)
        sub = NSMenu.alloc().init()
        sub.setAutoenablesItems_(False)
        for i, (label, val) in enumerate(SIZES):
            self._item(sub, label, CMD_SIZE0 + i, abs(cfg.size - val) < 1e-6)
        size_item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_("Size", None, "")
        size_item.setSubmenu_(sub)
        menu.addItem_(size_item)
        self._item(menu, "Start at login", CMD_AUTOSTART, get_autostart())
        menu.addItem_(NSMenuItem.separatorItem())
        self._item(menu, "Quit", CMD_QUIT)

    def show_menu(self, event, view):
        menu = NSMenu.alloc().init()
        self.fill_menu(menu)
        NSMenu.popUpContextMenu_withEvent_forView_(menu, event, view)

    def command(self, cmd):
        cfg = self.cfg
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
            self.apply_spaces()
        elif CMD_SIZE0 <= cmd < CMD_SIZE0 + len(SIZES):
            cfg.size = SIZES[cmd - CMD_SIZE0][1]; cfg.save()
            self.apply_scale()
            self.render(force=True)
        elif cmd == CMD_AUTOSTART:
            set_autostart(not get_autostart(), self.script)
        elif cmd == CMD_QUIT:
            NSApplication.sharedApplication().terminate_(None)


# ---------------------------------------------------------------- self-test (used by CI)
def self_test(pet, seconds):
    """Runs the real app for a while, pokes every input path, writes a report and quits."""
    from PyObjCTools import AppHelper
    report = os.environ.get("DESKTOPCAT_SELFTEST_REPORT") or os.path.join(data_dir(), "selftest.txt")

    def step(i):
        try:
            if i == 1:
                pet.cat.come_here()
            elif i == 2:
                pet.on_mouse_down(1); pet.on_mouse_up()            # click
                pet.on_mouse_down(2); pet.on_mouse_up()            # double-click
            elif i == 3:
                for c in (CMD_PLAY, CMD_NAP, CMD_CHASE, CMD_CHASE, CMD_CLIMB, CMD_CLIMB,
                          CMD_HIDEFULL, CMD_HIDEFULL, CMD_SIZE0, CMD_SIZE0 + 3, CMD_SIZE0 + 2):
                    pet.command(c)
                pet.fill_menu(NSMenu.alloc().init())
                pet.screens_changed()
            elif i == 4:
                x, y = pet.nat.cursor_pos()
                pet.down, pet.down_x, pet.down_y = True, x, y      # start a drag
                pet.dragging = True; pet.cat.begin_drag(x, y)
            elif i == 5:
                pet.on_mouse_up()
        except Exception:
            log_error("self-test step %d\n%s" % (i, traceback.format_exc()))
        if i < 5:
            AppHelper.callLater(seconds / 6.0, step, i + 1)

    def finish():
        nat = pet.nat
        lines = ["ticks=%d" % pet.stats["ticks"], "frames=%d" % pet.stats["frames"],
                 "anims=%s" % ",".join(sorted(pet.stats["anims"])),
                 "B=%s primary_h=%s screens=%r" % (nat.B, nat.primary_h, nat.screens),
                 "canvas=%dx%d scale=%s" % (pet.cw, pet.ch, pet.bank.scale),
                 "cat=(%.0f,%.0f) anim=%s" % (pet.cat.x, pet.cat.y, pet.cat.anim.name),
                 "window_frame=%r" % (pet.win.frame(),),
                 "front_window=%r frame=%r" % (nat.foreground_root(), nat.window_frame(nat.foreground_root())),
                 "idle_ms=%d cursor=%r" % (nat.idle_ms(), nat.cursor_pos())]
        log = os.path.join(data_dir(), "error.log")
        lines.append("errors=" + (open(log, encoding="utf-8").read() if os.path.exists(log) else "none"))
        with open(report, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        NSApplication.sharedApplication().terminate_(None)

    AppHelper.callLater(seconds / 6.0, step, 1)
    AppHelper.callLater(seconds, finish)


def main(script_path):
    lock = None
    try:
        os.makedirs(data_dir(), exist_ok=True)
        lock = open(os.path.join(data_dir(), "running.lock"), "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return           # already running: the menu-bar icon has the menu
        app = NSApplication.sharedApplication()
        app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
        root = os.path.dirname(os.path.abspath(script_path))
        bank = SpriteBank(os.path.join(root, "Sprites"), macos.quartz_loader)
        pet = PetWindow(Settings.load(), bank, script_path)
        pet.start()
        secs = float(os.environ.get("DESKTOPCAT_SELFTEST") or 0)
        if secs > 0:
            self_test(pet, secs)
        from PyObjCTools import AppHelper
        AppHelper.runEventLoop()
    except Exception:
        log_error(traceback.format_exc())
        try:
            alert = NSAlert.alloc().init()
            alert.setMessageText_("Desktop Cat could not start.")
            alert.setInformativeText_("Details were saved to:\n" + os.path.join(data_dir(), "error.log"))
            alert.runModal()
        except Exception:
            pass
        if os.environ.get("DESKTOPCAT_SELFTEST"):
            raise
    finally:
        if lock is not None:
            lock.close()
