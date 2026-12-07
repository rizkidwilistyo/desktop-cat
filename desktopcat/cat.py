"""The cat: animation player, physics and a small behaviour "brain".

Pure Python with no Windows calls of its own. Everything it needs to know about the
screen comes from the `nat` object (see win32.Native, or the fake one in the tests).
"""
import math
import random
import time
from collections import deque

SIT, STAND, LIE = 0, 1, 2
K_ANIM, K_WALK, K_JUMP, K_CHASE = 0, 1, 2, 3


def R(a, b):
    """Frame range a..b inclusive (counts down when b < a)."""
    return list(range(a, b + 1)) if b >= a else list(range(a, b - 1, -1))


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def sign(v):
    return (v > 0) - (v < 0)


class Step:
    __slots__ = ("kind", "anim", "fps", "seq", "loops", "duration", "pose", "target_x", "run",
                 "jump_x", "jump_y", "apex_y", "jump_plat", "sleeping", "climb")

    def __init__(self, kind, **kw):
        self.kind = kind
        self.anim = None; self.fps = 8.0; self.seq = None; self.loops = 1; self.duration = 0.0
        self.pose = SIT; self.target_x = 0.0; self.run = False
        self.jump_x = self.jump_y = self.apex_y = 0.0; self.jump_plat = None
        self.sleeping = False; self.climb = False
        for k, v in kw.items():
            setattr(self, k, v)


class Platform:
    """Something to stand on: a monitor's work-area bottom (top of the taskbar) or a window's top edge."""
    __slots__ = ("hwnd", "left", "right", "y")

    def __init__(self, hwnd=0, left=0, right=0, y=0):
        self.hwnd, self.left, self.right, self.y = hwnd, left, right, y

    @property
    def is_window(self):
        return self.hwnd != 0


# ---- the 27 animation sheets: speed + frame order (16 frames per sheet, 0-based) ----
ACTS = {
    "idle": (4, R(0, 15)),
    "blink": (8, R(0, 15)),
    "walk": (9, R(4, 15)),            # frames 1-4 carry the tail low, 5-16 are the steady stride
    "run": (15, R(0, 15)),
    "sit": (9, R(0, 7)),              # standing -> sitting
    "lie_down": (6, R(0, 15)),        # sitting -> curled up
    "sleep": (2, R(3, 15)),           # curled-up breathing (1-3 are the lying-down start)
    "sleep_2": (2, R(2, 15)),         # belly-up dreaming variant
    "wake_up": (5, R(3, 15)),         # from the curled frame to sitting with a lick
    "stretching": (5, R(0, 15)),
    "yawning": (5, R(0, 15)),
    "grooming": (5, R(0, 15)),
    "happy": (5, [0, 1, 2, 3, 4, 7, 8, 9, 10, 11, 12, 13, 14, 15]),
    "head_tilt": (5, R(0, 15)),
    "judging": (4, R(0, 15)),
    "angry": (7, R(0, 15)),
    "play": (7, R(0, 15)),
    "eat_drink": (4, R(0, 15)),
    "bite": (6, R(0, 15)),
    "hunting": (6, R(0, 15)),
    "catching_a_fly": (7, R(0, 15)),
    "catching_tail": (8, R(0, 15)),
    "hiding": (4, [0, 1, 2, 3, 4, 5, 6, 7, 7, 8, 9, 10, 11, 11, 14, 15, 15, 12, 13]),
    "rolling_1": (6, R(0, 15)),
    "rolling_2": (6, R(0, 15)),
}
CROUCH_SEQ = [0, 1, 2, 1]     # hunting: low crouch + butt wiggle
DANGLE_SEQ = [6, 7]           # climb sheet: legs dangling (picked up)
WALK_FPS, RUN_FPS = 9, 15     # calm stroll; running only at special moments
GRAVITY = 2600                # px/s^2 at scale 1

# jump roles -> frame of the jump sheet (1 sit, 2-3 crouch, 4 push off, 5-8 flight, 9-12 landing)
CROUCH, LAUNCH, RISE, APEX, FALL, FALL_LATE, LAND1, LAND2 = range(8)
JUMP_FRAMES = [2, 3, 4, 5, 6, 7, 8, 10]
CLIMB_FRAMES = [11, 6, 7, 8, 9, 10, 11, 11]   # climb sheet leap frames (no tree trunk in 7-13)

A_NONE, A_CROUCH, A_FLYING, A_LANDING, A_FALLING, A_DRAGGED = range(6)


def _act(name, loops=1, duration=0.0, pose=SIT):
    fps, seq = ACTS[name]
    return Step(K_ANIM, anim=name, fps=fps, seq=seq, loops=loops, duration=duration, pose=pose)


def _anim_step(anim, fps, seq=None, loops=1, duration=0.0, pose=SIT):
    return Step(K_ANIM, anim=anim, fps=fps, seq=seq, loops=loops, duration=duration, pose=pose)


def _walk_step(x, run):
    return Step(K_WALK, target_x=x, run=run, pose=STAND)


class Cat:
    def __init__(self, bank, cfg, nat, rng=None):
        self.bank, self.cfg, self.nat = bank, cfg, nat
        self.rng = rng or random.Random()
        # public state read by the window
        self.x = self.y = 0.0
        self.facing = 1
        self.anim = None
        self.frame_index = 0
        # animation player
        self._anim_t = 0.0; self._seq = None; self._fps = 1.0; self._loop = True
        # behaviour
        self._plan = deque()
        self._cur = None; self._step_t = 0.0
        self._pose = SIT
        self._energy = 0.8
        self._chase_cooldown, self._climb_cooldown = 60.0, 90.0
        self._click_times = []
        self._now = 0.0
        # airborne
        self._air = A_NONE
        self._vx = self._vy = self._air_t = self._flight_t = self._vy0 = 0.0
        self._climbing = False
        self._climb_lo = self._climb_hi = 0
        # dragging
        self._grab_dx = self._grab_dy = 0.0
        self._drag_trail = deque()
        # petting / cursor
        self._pet_amount = 0; self._last_pet_t = -10.0; self._last_pet_dir = 0; self._last_pet_x = 0
        self._cursor_speed = 0.0

        cx, cy = nat.cursor_pos()
        _, work = nat.monitor_at(cx, cy)
        self.x = work[0] + (work[2] - work[0]) * (0.3 + 0.4 * self.rng.random())
        self.y = work[3]
        self.plat = self._ground_at(self.x, self.y)
        self._last_cursor = (cx, cy)
        # arrives curled up, wakes and stretches (the wake-up is inserted as a pose transition)
        self._play("sleep", 2, R(3, 15))
        self._pose = LIE
        self._enqueue(_act("stretching"))

    @property
    def S(self):
        return self.bank.scale

    @property
    def is_sleeping(self):
        return self._cur is not None and self._cur.sleeping

    @property
    def is_dragged(self):
        return self._air == A_DRAGGED

    # ============================================================ animation
    def _play(self, name, fps, seq=None, loop=True):
        self.anim = self.bank.get(name)
        self._seq, self._fps, self._loop, self._anim_t = seq, fps, loop, 0.0
        self.frame_index = self._seq_at(0)

    def _seq_len(self):
        return len(self._seq) if self._seq is not None else self.anim.count

    def _seq_at(self, i):
        v = self._seq[i] if self._seq is not None else i
        return clamp(v, 0, self.anim.count - 1)

    def _anim_finished(self):
        return not self._loop and self._anim_t * self._fps >= self._seq_len()

    def _anim_cycles(self):
        return int(self._anim_t * self._fps / self._seq_len())

    def _tick_anim(self, dt):
        self._anim_t += dt
        i = int(self._anim_t * self._fps)
        n = self._seq_len()
        i = i % n if self._loop else min(i, n - 1)
        self.frame_index = self._seq_at(i)

    def _show_frame(self, name, frame):
        self.anim = self.bank.get(name)
        self._seq = None
        self.frame_index = clamp(frame, 0, self.anim.count - 1)

    def _jump_frame(self, role):
        if self._climbing:
            self._show_frame("climb", CLIMB_FRAMES[role])
        else:
            self._show_frame("jump", JUMP_FRAMES[role])

    # ============================================================ steps / plans
    def _enqueue(self, s):
        self._plan.append(s)

    def _interrupt(self):
        self._plan.clear()
        self._cur = None

    def _start_next_step(self):
        if not self._plan:
            self._plan_something()
        nxt = self._plan[0]
        trans = self._transition(self._pose, nxt.pose)
        if trans is not None:
            self._cur = trans
        else:
            self._cur = self._plan.popleft()
        self._begin_step(self._cur)

    def _transition(self, frm, to):
        if frm == to:
            return None
        if frm == STAND:
            s = _act("sit"); s.pose = SIT                                  # sit down
        elif frm == SIT and to == STAND:
            s = _anim_step("sit", 14, R(7, 0)); s.pose = STAND             # get up
        elif frm == SIT and to == LIE:
            s = _act("lie_down"); s.pose = LIE
        else:
            s = _act("wake_up"); s.pose = SIT                              # lying -> anything
        return s

    def _begin_step(self, s):
        self._step_t = 0.0
        if s.kind == K_ANIM:
            self._play(s.anim, s.fps, s.seq, loop=s.duration > 0 or s.loops > 1)
        elif s.kind == K_WALK:
            self.facing = 1 if s.target_x >= self.x else -1
            if s.run:
                self._play("run", RUN_FPS, ACTS["run"][1])
            else:
                self._play("walk", WALK_FPS, ACTS["walk"][1])
        elif s.kind == K_JUMP:
            self._air = A_CROUCH; self._air_t = 0.0
            if s.jump_x > self.x:
                self.facing = 1
            elif s.jump_x < self.x:
                self.facing = -1
            self._climbing = s.climb
            self._jump_frame(CROUCH)
        elif s.kind == K_CHASE:
            self._play("run", RUN_FPS, ACTS["run"][1])

    def _finish_step(self):
        s, self._cur = self._cur, None
        if s is None:
            return
        self._pose = s.pose if s.kind == K_ANIM else STAND

    # ============================================================ brain
    def _plan_something(self):
        user_idle_min = self.nat.idle_ms() / 60000.0
        hour = time.localtime().tm_hour
        night = hour >= 23 or hour < 6
        mealtime = hour in (7, 8, 12, 13, 18, 19)
        e = self._energy
        rnd = self.rng
        q = self._enqueue
        options = [
            (14, lambda: q(_walk_step(self._random_x(), False))),
            (1.2 * e, lambda: q(_walk_step(self._random_x(), True))),
            (22, lambda: q(_act("idle", duration=12 + rnd.random() * 25))),       # just sits and watches
            (10, self._plan_loaf),                                                # lies down a while, awake
            (9, lambda: q(_act("grooming", loops=1 + rnd.randrange(2)))),
            (4 + 6 * (1 - e), lambda: q(_act("yawning"))),
            (4, lambda: q(_act("stretching"))),
            (3 * e, lambda: q(_act("play"))),
            (1.2 * e, lambda: q(_act("catching_tail"))),
            (1.2 * e, lambda: q(_act("catching_a_fly"))),
            (1.2 * e, lambda: q(_act("bite"))),
            (1.2 * e, lambda: q(_act("hunting", pose=STAND))),
            (1.2, lambda: q(_act("rolling_1" if rnd.randrange(2) == 0 else "rolling_2"))),
            (1.5, lambda: q(_act("hiding"))),
            (3, lambda: q(_act("head_tilt"))),
            (2, lambda: q(_act("judging"))),
            (10 if mealtime else 2.5, lambda: q(_act("eat_drink", loops=1 + rnd.randrange(2)))),
            ((1 - e) * 22 + (30 if user_idle_min > 3 else 0) + (20 if night else 0), self._plan_sleep),
        ]
        if self.plat.is_window:
            options.append((8, self._plan_jump_down))
        elif self.cfg.climb_windows and self._climb_cooldown <= 0:
            wp = self._find_window_platform()
            if wp is not None:
                options.append((2.5, lambda: self._plan_climb(wp)))
        if self.cfg.chase_cursor and self._chase_cooldown <= 0:
            options.append((1.5 * e, lambda: self._plan_chase(False)))

        total = sum(max(0.0, w) for w, _ in options)
        r = rnd.random() * total
        for w, a in options:
            r -= max(0.0, w)
            if r <= 0:
                a()
                break
        if not self._plan:
            q(_walk_step(self._random_x(), False))
        # short rest between activities
        rest = 8 + rnd.random() * 14
        if rnd.random() < 0.6:
            q(_act("idle", duration=rest * 0.5))
            q(_act("blink"))
            q(_act("idle", duration=rest * 0.5))
        else:
            q(_act("idle", duration=rest))

    def _plan_loaf(self):
        # lies down and rests (curled breathing pose, not counted as sleep)
        self._enqueue(_act("sleep", duration=20 + self.rng.random() * 40, pose=LIE))

    def _plan_sleep(self):
        rnd = self.rng
        total = 45 + rnd.random() * 150
        s = _act("sleep", duration=total * (0.4 + 0.3 * rnd.random()), pose=LIE); s.sleeping = True
        self._enqueue(s)
        if rnd.random() < 0.6:
            # rolls onto its back for a while, then curls up again
            d = _act("sleep_2", duration=total * 0.3, pose=LIE); d.sleeping = True; self._enqueue(d)
            c = _act("sleep", duration=total * 0.3, pose=LIE); c.sleeping = True; self._enqueue(c)
        # wake-up is inserted automatically when the next step needs the cat sitting
        if rnd.random() < 0.6:
            self._enqueue(_act("stretching"))
        if rnd.random() < 0.5:
            self._enqueue(_act("yawning"))

    def _plan_climb(self, wp):
        S = self.S
        self._climb_cooldown = 180 + self.rng.random() * 240
        tx = clamp(self.x, self._climb_lo + 40 * S, self._climb_hi - 40 * S)
        # walk to just beside the spot under the target, then crouch and leap
        stand_x = clamp(tx + (-90 if self.x < tx else 90) * S, self.plat.left + 30 * S, self.plat.right - 30 * S)
        if abs(stand_x - self.x) > 10 * S:
            self._enqueue(_walk_step(stand_x, False))
        self._enqueue(_anim_step("hunting", 6, CROUCH_SEQ, loops=2, pose=STAND))
        j = self._jump_step(tx, wp.y, wp); j.climb = True
        self._enqueue(j)
        self._enqueue(_act("grooming"))

    def _plan_jump_down(self):
        S = self.S
        g = self._ground_at(self.x, self.plat.y + 5)
        tx = clamp(self.x + self.facing * (60 + self.rng.randrange(80)) * S, g.left + 30 * S, g.right - 30 * S)
        self._enqueue(_anim_step("hunting", 6, CROUCH_SEQ, loops=1, pose=STAND))
        self._enqueue(self._jump_step(tx, g.y, g))

    def _jump_step(self, x, y, plat, apex=None):
        return Step(K_JUMP, jump_x=x, jump_y=y, jump_plat=plat, pose=STAND,
                    apex_y=apex if apex is not None else min(self.y, y) - 45 * self.S)

    def _plan_chase(self, summoned):
        self._chase_cooldown = 120 + self.rng.random() * 180
        if not summoned:
            self._enqueue(_anim_step("head_tilt", 8, R(0, 8)))
        self._enqueue(Step(K_CHASE, pose=STAND, run=summoned,
                           duration=6 if summoned else 10 + self.rng.random() * 6))

    def _walk_bounds(self, margin):
        lo, hi = self.plat.left, self.plat.right
        if self.plat.is_window:
            _, work = self.nat.monitor_at(int(self.x), self.plat.y + 2)
            lo, hi = max(lo, work[0]), min(hi, work[2])
        return lo + margin, hi - margin

    def _random_x(self):
        lo, hi = self._walk_bounds(50 * self.S)
        if hi <= lo:
            return self.x
        rnd = self.rng
        # prefer short strolls; occasionally a longer trip
        dist = (0.45 if rnd.random() < 0.1 else 0.12) * (hi - lo) * (0.4 + rnd.random())
        x = self.x + (-dist if rnd.randrange(2) == 0 else dist)
        if x < lo or x > hi:
            x = self.x - (x - self.x)
        return clamp(x, lo, hi)

    # ============================================================ world
    def _ground_at(self, x, y):
        _, work = self.nat.monitor_at(int(x), int(y) - 2)
        return Platform(0, work[0], work[2], work[3])

    def _find_window_platform(self):
        h = self.nat.foreground_root()
        r = self.nat.window_frame(h)
        if r is None:
            return None
        S = self.S
        _, work = self.nat.monitor_at((r[0] + r[2]) // 2, r[1] + 5)
        left, right = max(r[0], work[0]), min(r[2], work[2])
        if right - left < 160 * S:
            return None
        if r[1] < work[1] + self.bank.max_above + 10:          # no room above it
            return None
        if r[1] > self.y - 60 * S or self.y - r[1] > 650 * S:   # must be above, within leap range
            return None
        self._climb_lo, self._climb_hi = left, right
        return Platform(h, r[0], r[2], r[1])

    def _validate_platform(self):
        """Keep the cat glued to its window (moves with it, falls if it goes away)."""
        S = self.S
        p = self.plat
        if p.is_window:
            r = self.nat.window_frame(p.hwnd)
            if r is None:
                self._start_fall(0, 0)
                return
            dy, dl = r[1] - p.y, r[0] - p.left
            if dy or dl:
                # window was dragged: ride along
                self.x += dl; self.y += dy
            p.left, p.right, p.y = r[0], r[2], r[1]
            if self.x < r[0] or self.x > r[2]:
                self._start_fall(0, 0)
        else:
            g = self._ground_at(self.x, self.y)
            if abs(g.y - p.y) > 1 or g.left != p.left or g.right != p.right:
                # taskbar moved / auto-hid / monitor changed
                if g.y > self.y + 2:
                    self.plat = g
                    self._start_fall(0, 0)
                    return
                self.plat = g
                self.y = g.y
            self.x = clamp(self.x, self.plat.left + 20 * S, self.plat.right - 20 * S)

    # ============================================================ input from the window
    def on_click(self):
        if self._air != A_NONE:
            return
        self._click_times.append(self._now)
        self._click_times = [t for t in self._click_times if self._now - t <= 3]
        self._interrupt()
        if self.is_sleeping or self._pose == LIE:
            # woken up (wake-up anim is inserted as the pose transition), grumpy for a second
            self._enqueue(_act("judging"))
            self._energy = max(self._energy, 0.35)
            return
        if len(self._click_times) >= 4:
            # too much poking: run off
            self._click_times.clear()
            self._enqueue(_act("angry"))
            lo, hi = self._walk_bounds(80 * self.S)
            self._enqueue(_walk_step(hi if self.x < (lo + hi) / 2 else lo, True))
            self._enqueue(_act("grooming"))
            return
        k = self.rng.randrange(5)
        name = "happy" if k < 2 else "head_tilt" if k == 2 else "rolling_1" if k == 3 else "rolling_2"
        self._enqueue(_act(name))

    def on_double_click(self):
        if self._air != A_NONE:
            return
        self._interrupt()
        self._enqueue(_act("play", loops=2))
        self._enqueue(_act("happy"))

    def on_pet(self, cursor_x):
        if self._air != A_NONE or self.is_sleeping:
            return
        d = sign(cursor_x - self._last_pet_x)
        self._last_pet_x = cursor_x
        if self._now - self._last_pet_t > 1.5:
            self._pet_amount = 0
        self._last_pet_t = self._now
        if d != 0 and d != self._last_pet_dir:
            self._pet_amount += 1      # count back-and-forth strokes
        if d != 0:
            self._last_pet_dir = d
        if self._pet_amount >= 6 and (self._cur is None or self._cur.anim != "happy"):
            self._pet_amount = 0
            self._interrupt()
            self._enqueue(_act("happy"))
            self._energy = min(1.0, self._energy + 0.05)

    def begin_drag(self, cx, cy):
        self._interrupt()
        self._air = A_DRAGGED
        self._grab_dx, self._grab_dy = self.x - cx, self.y - cy
        self._drag_trail.clear()
        self._play("climb", 3, DANGLE_SEQ)

    def drag_to(self, cx, cy):
        if self._air != A_DRAGGED:
            return
        nx = cx + self._grab_dx
        if abs(nx - self.x) > 1:
            self.facing = 1 if nx > self.x else -1
        self.x, self.y = nx, cy + self._grab_dy
        self._drag_trail.append((self._now, cx, cy))
        while self._drag_trail and self._now - self._drag_trail[0][0] > 0.12:
            self._drag_trail.popleft()

    def end_drag(self):
        if self._air != A_DRAGGED:
            return
        vx = vy = 0.0
        if len(self._drag_trail) >= 2:
            a, b = self._drag_trail[0], self._drag_trail[-1]
            dt = max(0.016, b[0] - a[0])
            vx, vy = (b[1] - a[1]) / dt, (b[2] - a[2]) / dt
        cap = 1800 * self.S
        self._start_fall(clamp(vx, -cap, cap), clamp(vy, -cap, cap))

    def come_here(self):
        if self._air != A_NONE:
            return
        self._interrupt()
        if self.plat.is_window:
            self._plan_jump_down()
        self._plan_chase(True)
        self._enqueue(_act("happy"))

    def nap(self):
        if self._air != A_NONE:
            return
        self._interrupt()
        self._plan_sleep()

    def play_now(self):
        if self._air != A_NONE:
            return
        self._interrupt()
        self._enqueue(_act("play", loops=2))

    # ============================================================ per-frame update
    def update(self, dt, cursor_x, cursor_y):
        S = self.S
        self._now += dt
        self._chase_cooldown -= dt
        self._climb_cooldown -= dt
        cdx, cdy = cursor_x - self._last_cursor[0], cursor_y - self._last_cursor[1]
        self._cursor_speed = self._cursor_speed * 0.8 + 0.2 * math.hypot(cdx, cdy) / max(dt, 0.001)
        self._last_cursor = (cursor_x, cursor_y)

        if self._air != A_NONE:
            self._update_air(dt)
            return

        self._validate_platform()
        if self._air != A_NONE:
            return

        cur = self._cur
        active = cur is not None and (cur.kind != K_ANIM or cur.anim not in ("idle", "sleep")) and not self.is_sleeping
        rate = 1 / 90.0 if self.is_sleeping else (-1 / 1500.0 if active else -1 / 4000.0)
        self._energy = clamp(self._energy + dt * rate, 0.0, 1.0)

        # a fast-moving cursor near the cat catches its attention
        if (self.cfg.chase_cursor and self._chase_cooldown <= 0 and not self.is_sleeping
                and (cur is None or cur.kind not in (K_CHASE, K_JUMP))
                and self._cursor_speed > 1400 * S and abs(cursor_x - self.x) < 350 * S
                and cursor_y < self.y and self.y - cursor_y < 400 * S):
            self._interrupt()
            self._plan_chase(False)

        if self._cur is None:
            self._start_next_step()
        if self._air != A_NONE:
            return      # a jump step just started its crouch
        self._step_t += dt
        s = self._cur
        if s.kind == K_ANIM:
            self._tick_anim(dt)
            if s.duration > 0:
                done = self._step_t >= s.duration
            elif s.loops > 1:
                done = self._anim_cycles() >= s.loops
            else:
                done = self._anim_finished()
            if done:
                self._finish_step()
        elif s.kind == K_WALK:
            speed = (160 if s.run else 40) * S
            dx = s.target_x - self.x
            self.facing = 1 if dx >= 0 else -1
            step = speed * dt
            if abs(dx) <= step:
                self.x = s.target_x
                self._finish_step()
            else:
                self.x += sign(dx) * step
                self._tick_anim(dt)
        elif s.kind == K_CHASE:
            self._update_chase(dt, s, cursor_x, cursor_y)
        # K_JUMP is handled by _update_air

    def _update_chase(self, dt, s, cx, cy):
        S = self.S
        if self._step_t > s.duration:
            self._finish_step()
            return
        blo, bhi = self._walk_bounds(30 * S)
        tx = clamp(cx, blo, bhi)
        dx = tx - self.x
        reach = 380 * S
        cursor_above = cy < self.y - 5
        in_reach = cursor_above and self.y - cy < reach
        if abs(dx) > 40 * S:
            run = s.run or abs(dx) > 160 * S
            speed = (170 if run else 55) * S
            self.facing = 1 if dx > 0 else -1
            want = "run" if run else "walk"
            if self.anim.name != want:
                self._play(want, RUN_FPS if run else WALK_FPS * 1.2, ACTS[want][1])
            self.x += sign(dx) * min(abs(dx), speed * dt)
            self._tick_anim(dt)
            return
        # close to the cursor
        if in_reach and self.y - cy > 25 * S and not s.run:
            # wiggle, then pounce at it
            self._cur = None; self._pose = STAND
            self._interrupt()
            self._enqueue(_anim_step("hunting", 7, CROUCH_SEQ, loops=2, pose=STAND))
            land = clamp(cx + self.facing * 30 * S, blo, bhi)
            self._enqueue(self._jump_step(land, self.plat.y, self.plat, apex=max(cy + 25 * S, self.y - reach)))
            self._enqueue(_act("play") if self.rng.random() < 0.5 else _act("happy"))
            return
        # cursor is out of reach (or we were summoned): sit and look at it
        if s.run:
            self._finish_step()
            return
        if self.anim.name != "head_tilt":
            self._play("head_tilt", 5, R(0, 15))
        self.facing = 1 if cx >= self.x else -1
        self._tick_anim(dt)

    # ============================================================ airborne physics
    def _start_fall(self, vx, vy):
        self._interrupt()
        self._air = A_FALLING
        self._vx, self._vy, self._air_t = vx, vy, 0.0
        self._climbing = False
        self._jump_frame(FALL)

    def _update_air(self, dt):
        S = self.S
        self._air_t += dt
        g = GRAVITY * S
        air = self._air
        if air == A_DRAGGED:
            self._tick_anim(dt)
        elif air == A_CROUCH:
            self._jump_frame(CROUCH)
            if self._air_t < 0.18:
                return
            s = self._cur
            # ballistic arc through the apex to the target
            apex = min(s.apex_y, min(self.y, s.jump_y) - 10 * S)
            self._vy0 = -math.sqrt(2 * g * (self.y - apex))
            t_up = -self._vy0 / g
            t_down = math.sqrt(2 * (s.jump_y - apex) / g)
            self._flight_t = t_up + t_down
            self._vx = (s.jump_x - self.x) / self._flight_t
            self._vy = self._vy0
            self._air = A_FLYING; self._air_t = 0.0
        elif air == A_FLYING:
            s = self._cur
            self.x += self._vx * dt; self.y += self._vy * dt; self._vy += g * dt
            k = self._vy / -self._vy0     # 1 at launch, 0 at apex, negative falling
            self._jump_frame(LAUNCH if k > 0.55 else RISE if k > 0.15 else APEX if k > -0.2
                             else FALL if k > -0.6 else FALL_LATE)
            if self._air_t >= self._flight_t:
                self.x, self.y = s.jump_x, s.jump_y
                self.plat = s.jump_plat or self._ground_at(self.x, self.y)
                if self.plat.is_window and self.nat.window_frame(self.plat.hwnd) is None:
                    self.plat = self._ground_at(self.x, self.y)
                self._air = A_LANDING; self._air_t = 0.0
        elif air == A_FALLING:
            prev_y = self.y
            self.x += self._vx * dt; self.y += self._vy * dt; self._vy += g * dt
            self._vx *= 0.6 ** dt
            self._jump_frame(RISE if self._vy < 0 else FALL)
            # stay on screen horizontally
            mon, work = self.nat.monitor_at(int(self.x), int(max(prev_y, self.y)) - 2)
            min_x, max_x = work[0] + 20 * S, work[2] - 20 * S
            if self.x < min_x:
                self.x = min_x; self._vx = -self._vx * 0.4; self.facing = 1
            if self.x > max_x:
                self.x = max_x; self._vx = -self._vx * 0.4; self.facing = -1
            if self.y < mon[1] + 10 and self._vy < 0:
                self._vy = 0.0
            # land on the active window's top edge if we cross it, else on the ground
            if self._vy > 0 and self.cfg.climb_windows:
                h = self.nat.foreground_root()
                r = self.nat.window_frame(h)
                if r is not None and prev_y <= r[1] <= self.y and r[0] + 10 < self.x < r[2] - 10:
                    self.y = r[1]
                    self.plat = Platform(h, r[0], r[2], r[1])
                    self._air = A_LANDING; self._air_t = 0.0
                    return
            ground = self._ground_at(self.x, prev_y)
            if self.y >= ground.y:
                self.y = ground.y
                self.plat = ground
                self._air = A_LANDING; self._air_t = 0.0
        elif air == A_LANDING:
            self._jump_frame(LAND1 if self._air_t < 0.1 else LAND2)
            if self._air_t >= 0.22:
                self._air = A_NONE
                self._pose = STAND
                if self._cur is not None and self._cur.kind == K_JUMP:
                    self._finish_step()
                else:
                    self._cur = None
