using System;
using System.Collections.Generic;
using static DesktopCat.Native;

namespace DesktopCat;

enum Posture { Sit, Stand, Lie }
enum StepKind { Anim, Walk, Jump, Chase }

sealed class Step
{
    public StepKind Kind;
    public string Anim; public double Fps = 8; public int[] Seq; public int Loops = 1; public double Duration; // Anim
    public Posture Pose = Posture.Sit;
    public double TargetX; public bool Run;                                                                    // Walk
    public double JumpX, JumpY, ApexY; public Platform JumpPlat;                                              // Jump
    public bool Sleeping;
    public bool Climb;
}

// Something the cat can stand on: the bottom of a monitor's work area
// (= top of the taskbar) or the top edge of a window.
sealed class Platform
{
    public IntPtr Hwnd;      // Zero = ground (taskbar / screen bottom)
    public int Left, Right, Y;
    public bool IsWindow => Hwnd != IntPtr.Zero;
}

/// <summary>The cat: animation player, physics and a small behaviour "brain".</summary>
sealed class Cat
{
    // ---- public state read by the window ----
    public double X, Y;               // paw position on screen (physical px)
    public int Facing = 1;            // +1 right, -1 left
    public Anim Anim;
    public int FrameIndex;

    readonly SpriteBank _bank;
    readonly Settings _cfg;
    readonly Random _rng = new();
    readonly IntPtr _self;
    double S => _bank.Scale;          // speeds are defined at scale 1

    // animation player
    double _animT; int[] _seq; double _fps; bool _loop;

    // behaviour
    readonly Queue<Step> _plan = new();
    Step _cur; double _stepT;
    Posture _pose = Posture.Sit;
    public Platform Plat;
    double _energy = 0.8;
    double _chaseCooldown = 60, _climbCooldown = 90;
    readonly List<double> _clickTimes = new();
    double _now;

    // airborne
    enum Air { None, Crouch, Flying, Landing, Falling, Dragged }
    Air _air = Air.None;
    double _vx, _vy, _airT, _flightT, _vy0;
    const double Gravity = 2600;      // px/s² at scale 1

    // dragging
    double _grabDX, _grabDY;
    readonly Queue<(double t, int x, int y)> _dragTrail = new();

    // petting
    double _petAmount, _lastPetT, _lastPetDir;
    int _lastCursorX, _lastCursorY; double _cursorSpeed;

    public Cat(SpriteBank bank, Settings cfg, IntPtr self)
    {
        _bank = bank; _cfg = cfg; _self = self;
        GetCursorPos(out var p);
        var mi = MonitorAt(p.X, p.Y);
        X = mi.rcWork.Left + mi.rcWork.Width * (0.3 + 0.4 * _rng.NextDouble());
        Y = mi.rcWork.Bottom;
        Plat = GroundAt(X, Y);
        _lastCursorX = p.X; _lastCursorY = p.Y;
        Play("sleep", 2, R(3, 15));
        // arrives curled up, wakes and stretches (the wake-up is inserted as a pose transition)
        _pose = Posture.Lie;
        Enqueue(Act("stretching"));
    }

    // ---- the 27 animation sheets: frame order + speed for each (16 frames per sheet, 0-based) ----
    static int[] R(int a, int b) { var r = new int[Math.Abs(b - a) + 1]; for (int i = 0; i < r.Length; i++) r[i] = a + (b >= a ? i : -i); return r; }
    static readonly Dictionary<string, (double fps, int[] seq)> Acts = new()
    {
        ["idle"] = (4, R(0, 15)),
        ["blink"] = (8, R(0, 15)),
        ["walk"] = (9, R(4, 15)),          // frames 1-4 carry the tail low, 5-16 are the steady stride
        ["run"] = (15, R(0, 15)),
        ["sit"] = (9, R(0, 7)),            // standing -> sitting
        ["lie_down"] = (6, R(0, 15)),       // sitting -> curled up
        ["sleep"] = (2, R(3, 15)),          // curled-up breathing (1-3 are the lying-down start)
        ["sleep_2"] = (2, R(2, 15)),        // belly-up dreaming variant
        ["wake_up"] = (5, R(3, 15)),        // from the curled frame to sitting with a lick
        ["stretching"] = (5, R(0, 15)),
        ["yawning"] = (5, R(0, 15)),
        ["grooming"] = (5, R(0, 15)),
        ["happy"] = (5, new[] { 0, 1, 2, 3, 4, 7, 8, 9, 10, 11, 12, 13, 14, 15 }),
        ["head_tilt"] = (5, R(0, 15)),
        ["judging"] = (4, R(0, 15)),
        ["angry"] = (7, R(0, 15)),
        ["play"] = (7, R(0, 15)),
        ["eat_drink"] = (4, R(0, 15)),
        ["bite"] = (6, R(0, 15)),
        ["hunting"] = (6, R(0, 15)),
        ["catching_a_fly"] = (7, R(0, 15)),
        ["catching_tail"] = (8, R(0, 15)),
        ["hiding"] = (4, new[] { 0, 1, 2, 3, 4, 5, 6, 7, 7, 8, 9, 10, 11, 11, 14, 15, 15, 12, 13 }),
        ["rolling_1"] = (6, R(0, 15)),
        ["rolling_2"] = (6, R(0, 15)),
    };
    static readonly int[] CrouchSeq = { 0, 1, 2, 1 };          // hunting: low crouch + butt wiggle
    static readonly int[] DangleSeq = { 6, 7 };                // climb sheet: legs dangling (picked up)
    Step Act(string name, int loops = 1, double duration = 0, Posture pose = Posture.Sit)
    {
        var (fps, seq) = Acts[name];
        return AnimStep(name, fps, seq, loops, duration, pose);
    }

    // jump roles -> frame of the jump sheet (1 sit, 2-3 crouch, 4 push off, 5-8 flight, 9-12 landing)
    enum JF { Crouch, Launch, Rise, Apex, Fall, FallLate, Land1, Land2 }
    static int J(JF r) => r switch
    {
        JF.Crouch => 2, JF.Launch => 3, JF.Rise => 4, JF.Apex => 5, JF.Fall => 6, JF.FallLate => 7, JF.Land1 => 8, _ => 10
    };
    // climbing up to a window uses the climb sheet's leap frames (no tree trunk in 7-13)
    static int C(JF r) => r switch
    {
        JF.Crouch => 11, JF.Launch => 6, JF.Rise => 7, JF.Apex => 8, JF.Fall => 9, JF.FallLate => 10, JF.Land1 => 11, _ => 11
    };
    bool _climbing;
    void JumpFrame(JF r) { if (_climbing) ShowFrame("climb", C(r)); else ShowFrame("jump", J(r)); }

    // speeds tuned to the stride of the 16-frame walk/run cycles
    const double WalkFps = 9, RunFps = 15;   // calm stroll; running only at special moments
    public bool IsSleeping => _cur != null && _cur.Sleeping;
    public bool IsDragged => _air == Air.Dragged;

    // ================================================================ animation
    void Play(string name, double fps, int[] seq = null, bool loop = true)
    {
        Anim = _bank.Get(name);
        _seq = seq; _fps = fps; _loop = loop; _animT = 0;
        FrameIndex = SeqAt(0);
    }
    int SeqLen => _seq?.Length ?? Anim.Count;
    int SeqAt(int i) => Math.Clamp(_seq != null ? _seq[i] : i, 0, Anim.Count - 1);
    bool AnimFinished => !_loop && _animT * _fps >= SeqLen;
    int AnimCycles => (int)(_animT * _fps / SeqLen);
    void TickAnim(double dt)
    {
        _animT += dt;
        int i = (int)(_animT * _fps);
        i = _loop ? i % SeqLen : Math.Min(i, SeqLen - 1);
        FrameIndex = SeqAt(i);
    }
    void ShowFrame(string name, int frame) { Anim = _bank.Get(name); _seq = null; FrameIndex = Math.Clamp(frame, 0, Anim.Count - 1); }

    // ================================================================ steps / plans
    static Step AnimStep(string anim, double fps, int[] seq = null, int loops = 1, double duration = 0, Posture pose = Posture.Sit)
        => new() { Kind = StepKind.Anim, Anim = anim, Fps = fps, Seq = seq, Loops = loops, Duration = duration, Pose = pose };
    static Step WalkStep(double x, bool run) => new() { Kind = StepKind.Walk, TargetX = x, Run = run, Pose = Posture.Stand };
    void Enqueue(Step s) => _plan.Enqueue(s);

    void Interrupt()
    {
        _plan.Clear();
        _cur = null;
    }

    void StartNextStep()
    {
        if (_plan.Count == 0) PlanSomething();
        var next = _plan.Peek();
        // insert posture transitions so poses blend instead of popping
        var trans = Transition(_pose, next.Pose);
        if (trans != null) { _cur = trans; }
        else { _cur = _plan.Dequeue(); }
        BeginStep(_cur);
    }

    Step Transition(Posture from, Posture to)
    {
        if (from == to) return null;
        Step s = (from, to) switch
        {
            // new 256px art has no in-between frames, so those transitions are short holds
            (Posture.Stand, _) => Act("sit"),                                        // sit down
            (Posture.Sit, Posture.Stand) => AnimStep("sit", 14, R(7, 0)),           // get up
            (Posture.Sit, Posture.Lie) => Act("lie_down", pose: Posture.Lie),
            (Posture.Lie, _) => Act("wake_up"),
            _ => null
        };
        s.Pose = (from, to) switch
        {
            (Posture.Stand, _) => Posture.Sit,
            (Posture.Sit, Posture.Stand) => Posture.Stand,
            (Posture.Sit, Posture.Lie) => Posture.Lie,
            _ => Posture.Sit,
        };
        return s;
    }

    void BeginStep(Step s)
    {
        _stepT = 0;
        switch (s.Kind)
        {
            case StepKind.Anim:
                Play(s.Anim, s.Fps, s.Seq, loop: s.Duration > 0 || s.Loops > 1);
                break;
            case StepKind.Walk:
                Facing = s.TargetX >= X ? 1 : -1;
                if (s.Run) Play("run", RunFps, Acts["run"].seq); else Play("walk", WalkFps, Acts["walk"].seq);
                break;
            case StepKind.Jump:
                _air = Air.Crouch; _airT = 0;
                Facing = s.JumpX >= X ? 1 : (s.JumpX < X ? -1 : Facing);
                _climbing = s.Climb;
                JumpFrame(JF.Crouch);
                break;
            case StepKind.Chase:
                Play("run", RunFps, Acts["run"].seq);
                break;
        }
    }

    void FinishStep()
    {
        var s = _cur; _cur = null;
        if (s == null) return;
        if (s.Kind == StepKind.Anim) _pose = s.Pose;
        else if (s.Kind is StepKind.Walk or StepKind.Chase) _pose = Posture.Stand;
        else if (s.Kind == StepKind.Jump) _pose = Posture.Stand;
    }

    // ================================================================ brain
    void PlanSomething()
    {
        double userIdleMin = IdleMilliseconds() / 60000.0;
        int hour = DateTime.Now.Hour;
        bool night = hour >= 23 || hour < 6;
        double e = _energy;

        int h = hour;
        bool mealtime = h is 7 or 8 or 12 or 13 or 18 or 19;
        var options = new List<(double w, Action a)>
        {
            (14, () => { Enqueue(WalkStep(RandomX(), false)); }),
            (1.2 * e, () => { Enqueue(WalkStep(RandomX(), true)); }),
            (22, () => Enqueue(Act("idle", duration: 12 + _rng.NextDouble() * 25))),        // just sits and watches
            (10, PlanLoaf),                                                                   // lies down for a while, awake
            (9, () => Enqueue(Act("grooming", loops: 1 + _rng.Next(2)))),
            (4 + 6 * (1 - e), () => Enqueue(Act("yawning"))),
            (4, () => Enqueue(Act("stretching"))),
            (3 * e, () => Enqueue(Act("play"))),
            (1.2 * e, () => Enqueue(Act("catching_tail"))),
            (1.2 * e, () => Enqueue(Act("catching_a_fly"))),
            (1.2 * e, () => Enqueue(Act("bite"))),
            (1.2 * e, () => { Enqueue(Act("hunting", pose: Posture.Stand)); }),
            (1.2, () => Enqueue(Act(_rng.Next(2) == 0 ? "rolling_1" : "rolling_2"))),
            (1.5, () => Enqueue(Act("hiding"))),
            (3, () => Enqueue(Act("head_tilt"))),
            (2, () => Enqueue(Act("judging"))),
            (mealtime ? 10 : 2.5, () => Enqueue(Act("eat_drink", loops: 1 + _rng.Next(2)))),
            ((1 - e) * 22 + (userIdleMin > 3 ? 30 : 0) + (night ? 20 : 0), PlanSleep),
        };
        if (Plat.IsWindow)
            options.Add((8, PlanJumpDown));
        else if (_cfg.ClimbWindows && _climbCooldown <= 0 && TryFindWindowPlatform(out var wp))
            options.Add((2.5, () => PlanClimb(wp)));
        if (_cfg.ChaseCursor && _chaseCooldown <= 0)
            options.Add((1.5 * e, () => PlanChase(false)));

        double total = 0; foreach (var o in options) total += Math.Max(0, o.w);
        double r = _rng.NextDouble() * total;
        foreach (var o in options)
        {
            r -= Math.Max(0, o.w);
            if (r <= 0) { o.a(); break; }
        }
        if (_plan.Count == 0) Enqueue(WalkStep(RandomX(), false));
        // short rest between activities
        double rest = 8 + _rng.NextDouble() * 14;
        if (_rng.NextDouble() < 0.6)
        {
            // rest, blink, rest
            Enqueue(Act("idle", duration: rest * 0.5));
            Enqueue(Act("blink"));
            Enqueue(Act("idle", duration: rest * 0.5));
        }
        else Enqueue(Act("idle", duration: rest));
    }

    // lies down and rests with eyes open-ish (curled breathing pose, not counted as sleep)
    void PlanLoaf()
    {
        Enqueue(Act("sleep", duration: 20 + _rng.NextDouble() * 40, pose: Posture.Lie));
    }

    void PlanSleep()
    {
        double total = 45 + _rng.NextDouble() * 150;
        var sleep = Act("sleep", duration: total * (0.4 + 0.3 * _rng.NextDouble()), pose: Posture.Lie);
        sleep.Sleeping = true;
        Enqueue(sleep);
        if (_rng.NextDouble() < 0.6)
        {
            // rolls onto its back for a while, then curls up again
            var dream = Act("sleep_2", duration: total * 0.3, pose: Posture.Lie); dream.Sleeping = true; Enqueue(dream);
            var curl = Act("sleep", duration: total * 0.3, pose: Posture.Lie); curl.Sleeping = true; Enqueue(curl);
        }
        // wake-up is inserted automatically when the next step needs the cat sitting
        if (_rng.NextDouble() < 0.6) Enqueue(Act("stretching"));
        if (_rng.NextDouble() < 0.5) Enqueue(Act("yawning"));
    }

    void PlanClimb(Platform wp)
    {
        _climbCooldown = 180 + _rng.NextDouble() * 240;
        double tx = Math.Clamp(X, _climbLo + 40 * S, _climbHi - 40 * S);
        // walk to just beside the spot under the target, then crouch and leap
        double standX = Math.Clamp(tx + (X < tx ? -90 : 90) * S, Plat.Left + 30 * S, Plat.Right - 30 * S);
        if (Math.Abs(standX - X) > 10 * S) Enqueue(WalkStep(standX, false));
        Enqueue(AnimStep("hunting", 6, CrouchSeq, loops: 2, pose: Posture.Stand));
        var j = JumpStep(tx, wp.Y, wp); j.Climb = true; Enqueue(j);
        Enqueue(Act("grooming"));
    }

    void PlanJumpDown()
    {
        var g = GroundAt(X, Plat.Y + 5);
        double tx = Math.Clamp(X + Facing * (60 + _rng.Next(80)) * S, g.Left + 30 * S, g.Right - 30 * S);
        Enqueue(AnimStep("hunting", 6, CrouchSeq, loops: 1, pose: Posture.Stand));
        Enqueue(JumpStep(tx, g.Y, g));
    }

    Step JumpStep(double x, double y, Platform p, double? apex = null) => new()
    {
        Kind = StepKind.Jump, JumpX = x, JumpY = y, JumpPlat = p, Pose = Posture.Stand,
        ApexY = apex ?? Math.Min(Y, y) - 45 * S
    };

    void PlanChase(bool summoned)
    {
        _chaseCooldown = 120 + _rng.NextDouble() * 180;
        if (!summoned) Enqueue(AnimStep("head_tilt", 8, R(0, 8)));
        Enqueue(new Step { Kind = StepKind.Chase, Pose = Posture.Stand, Duration = summoned ? 6 : 10 + _rng.NextDouble() * 6, Run = summoned });
    }

    (double lo, double hi) WalkBounds(double margin)
    {
        double lo = Plat.Left, hi = Plat.Right;
        if (Plat.IsWindow)
        {
            var mi = MonitorAt((int)X, Plat.Y + 2);
            lo = Math.Max(lo, mi.rcWork.Left); hi = Math.Min(hi, mi.rcWork.Right);
        }
        return (lo + margin, hi - margin);
    }

    double RandomX()
    {
        var (lo, hi) = WalkBounds(50 * S);
        if (hi <= lo) return X;
        // prefer moderate trips; occasionally cross the screen
        double dist = (_rng.NextDouble() < 0.1 ? 0.45 : 0.12) * (hi - lo) * (0.4 + _rng.NextDouble());
        double x = X + (_rng.Next(2) == 0 ? -dist : dist);
        if (x < lo || x > hi) x = X - (x - X);
        return Math.Clamp(x, lo, hi);
    }

    // ================================================================ world
    Platform GroundAt(double x, double y)
    {
        var mi = MonitorAt((int)x, (int)y - 2);
        return new Platform { Left = mi.rcWork.Left, Right = mi.rcWork.Right, Y = mi.rcWork.Bottom };
    }

    static readonly HashSet<string> ShellClasses = new() { "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW", "NotifyIconOverflowWindow", "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow" };

    bool UsableWindow(IntPtr h, out RECT r)
    {
        r = default;
        if (h == IntPtr.Zero || h == _self || !IsWindow(h) || !IsWindowVisible(h) || IsIconic(h) || IsZoomed(h) || IsCloaked(h)) return false;
        if (ShellClasses.Contains(ClassName(h))) return false;
        if (!TryFrameBounds(h, out r)) return false;
        return r.Width > 200 && r.Height > 120;
    }
    static bool TryFrameBounds(IntPtr h, out RECT r) => TryGetFrameBounds(h, out r);

    int _climbLo, _climbHi;
    bool TryFindWindowPlatform(out Platform p)
    {
        p = null;
        var h = GetAncestor(GetForegroundWindow(), GA_ROOT);
        if (!UsableWindow(h, out var r)) return false;
        var mi = MonitorAt((r.Left + r.Right) / 2, r.Top + 5);
        int left = Math.Max(r.Left, mi.rcWork.Left), right = Math.Min(r.Right, mi.rcWork.Right);
        double catH = _bank.MaxAbove;
        if (right - left < 160 * S) return false;
        if (r.Top < mi.rcWork.Top + catH + 10) return false;     // no room above it
        if (r.Top > Y - 60 * S || Y - r.Top > 650 * S) return false; // must be above, within leap range
        _climbLo = left; _climbHi = right;
        p = new Platform { Hwnd = h, Left = r.Left, Right = r.Right, Y = r.Top };
        return true;
    }

    // keep the cat glued to its window (moves with it, falls if it goes away)
    void ValidatePlatform()
    {
        if (Plat.IsWindow)
        {
            if (!UsableWindow(Plat.Hwnd, out var r)) { StartFall(0, 0); return; }
            int dy = r.Top - Plat.Y;
            int dl = r.Left - Plat.Left;
            if (dy != 0 || Math.Abs(dl) > 0)
            {
                // window was dragged: ride along (left edge may be clamped to the monitor, so use the raw rect)
                X += dl; Y += dy;
            }
            Plat.Left = r.Left; Plat.Right = r.Right; Plat.Y = r.Top;
            if (X < r.Left || X > r.Right) StartFall(0, 0);
        }
        else
        {
            var g = GroundAt(X, Y);
            if (Math.Abs(g.Y - Plat.Y) > 1 || g.Left != Plat.Left || g.Right != Plat.Right)
            {
                // taskbar moved / auto-hid / monitor changed
                if (g.Y > Y + 2) { Plat = g; StartFall(0, 0); return; }
                Plat = g; Y = g.Y;
            }
            X = Math.Clamp(X, Plat.Left + 20 * S, Plat.Right - 20 * S);
        }
    }

    // ================================================================ input from the window
    public void OnClick()
    {
        if (_air != Air.None) return;
        _clickTimes.Add(_now);
        _clickTimes.RemoveAll(t => _now - t > 3);
        Interrupt();
        if (IsSleepingPose())
        {
            // woken up (wake-up anim is inserted as the pose transition), grumpy for a second
            Enqueue(Act("judging"));
            _energy = Math.Max(_energy, 0.35);
            return;
        }
        if (_clickTimes.Count >= 4)
        {
            // too much poking: run off
            _clickTimes.Clear();
            Enqueue(Act("angry"));
            var (lo, hi) = WalkBounds(80 * S);
            double away = X < (lo + hi) / 2 ? hi : lo;
            Enqueue(WalkStep(away, true));
            Enqueue(Act("grooming"));
            return;
        }
        switch (_rng.Next(5))
        {
            case 0: case 1: Enqueue(Act("happy")); break;
            case 2: Enqueue(Act("head_tilt")); break;
            case 3: Enqueue(Act("rolling_1")); break;
            default: Enqueue(Act("rolling_2")); break;
        }
    }

    bool IsSleepingPose() => IsSleeping || _pose == Posture.Lie;

    public void OnDoubleClick()
    {
        if (_air != Air.None) return;
        Interrupt();
        Enqueue(Act("play", loops: 2));
        Enqueue(Act("happy"));
    }

    public void OnPet(int cursorX)
    {
        if (_air != Air.None || IsSleeping) return;
        double dir = Math.Sign(cursorX - _lastPetX);
        _lastPetX = cursorX;
        if (_now - _lastPetT > 1.5) _petAmount = 0;
        _lastPetT = _now;
        if (dir != 0 && dir != _lastPetDir) _petAmount += 1; // count back-and-forth strokes
        if (dir != 0) _lastPetDir = dir;
        if (_petAmount >= 6 && _cur?.Anim != "happy")
        {
            _petAmount = 0;
            Interrupt();
            Enqueue(Act("happy"));
            _energy = Math.Min(1, _energy + 0.05);
        }
    }
    int _lastPetX;

    public void BeginDrag(int cx, int cy)
    {
        Interrupt();
        _air = Air.Dragged;
        _grabDX = X - cx; _grabDY = Y - cy;
        _dragTrail.Clear();
        Play("climb", 3, DangleSeq);
    }

    public void DragTo(int cx, int cy)
    {
        if (_air != Air.Dragged) return;
        double nx = cx + _grabDX;
        if (Math.Abs(nx - X) > 1) Facing = nx > X ? 1 : -1;
        X = nx; Y = cy + _grabDY;
        _dragTrail.Enqueue((_now, cx, cy));
        while (_dragTrail.Count > 0 && _now - _dragTrail.Peek().t > 0.12) _dragTrail.Dequeue();
    }

    public void EndDrag()
    {
        if (_air != Air.Dragged) return;
        double vx = 0, vy = 0;
        if (_dragTrail.Count >= 2)
        {
            var a = _dragTrail.Peek(); (double t, int x, int y) b = default; foreach (var e in _dragTrail) b = e;
            double dt = Math.Max(0.016, b.t - a.t);
            vx = (b.x - a.x) / dt; vy = (b.y - a.y) / dt;
        }
        double cap = 1800 * S;
        StartFall(Math.Clamp(vx, -cap, cap), Math.Clamp(vy, -cap, cap));
    }

    public void ComeHere()
    {
        if (_air != Air.None) return;
        Interrupt();
        if (Plat.IsWindow) PlanJumpDown();
        PlanChase(true);
        Enqueue(Act("happy"));
    }

    public void Nap() { if (_air != Air.None) return; Interrupt(); PlanSleep(); }
    public void PlayNow() { if (_air != Air.None) return; Interrupt(); Enqueue(Act("play", loops: 2)); }

    // ================================================================ per-frame update
    public void Update(double dt, int cursorX, int cursorY)
    {
        _now += dt;
        _chaseCooldown -= dt; _climbCooldown -= dt;
        double cdx = cursorX - _lastCursorX, cdy = cursorY - _lastCursorY;
        _cursorSpeed = _cursorSpeed * 0.8 + 0.2 * Math.Sqrt(cdx * cdx + cdy * cdy) / Math.Max(dt, 0.001);
        _lastCursorX = cursorX; _lastCursorY = cursorY;

        if (_air != Air.None) { UpdateAir(dt); return; }

        ValidatePlatform();
        if (_air != Air.None) return;

        bool active = _cur != null && (_cur.Kind != StepKind.Anim || (_cur.Anim != "idle" && _cur.Anim != "sleep")) && !IsSleeping;
        _energy = Math.Clamp(_energy + dt * (IsSleeping ? 1 / 90.0 : active ? -1 / 1500.0 : -1 / 4000.0), 0, 1);

        // a fast-moving cursor near the cat catches its attention
        if (_cfg.ChaseCursor && _chaseCooldown <= 0 && !IsSleeping && _cur?.Kind != StepKind.Chase && _cur?.Kind != StepKind.Jump
            && _cursorSpeed > 1400 * S && Math.Abs(cursorX - X) < 350 * S && cursorY < Y && Y - cursorY < 400 * S)
        {
            Interrupt();
            PlanChase(false);
        }

        if (_cur == null) StartNextStep();
        if (_air != Air.None) return;   // a jump step just started its crouch
        _stepT += dt;
        var s = _cur;
        switch (s.Kind)
        {
            case StepKind.Anim:
                TickAnim(dt);
                bool done = s.Duration > 0 ? _stepT >= s.Duration
                          : (s.Loops > 1 ? AnimCycles >= s.Loops : AnimFinished);
                if (done) FinishStep();
                break;

            case StepKind.Walk:
            {
                double speed = (s.Run ? 160 : 40) * S;
                double dx = s.TargetX - X;
                Facing = dx >= 0 ? 1 : -1;
                double step = speed * dt;
                if (Math.Abs(dx) <= step) { X = s.TargetX; FinishStep(); break; }
                X += Math.Sign(dx) * step;
                TickAnim(dt);
                break;
            }

            case StepKind.Chase:
                UpdateChase(dt, s, cursorX, cursorY);
                break;

            case StepKind.Jump: // handled by UpdateAir
                break;
        }
    }

    void UpdateChase(double dt, Step s, int cx, int cy)
    {
        if (_stepT > s.Duration) { FinishStep(); return; }
        var (blo, bhi) = WalkBounds(30 * S);
        double tx = Math.Clamp(cx, blo, bhi);
        double dx = tx - X;
        double reach = 380 * S;
        bool cursorAbove = cy < Y - 5;
        bool inReach = cursorAbove && Y - cy < reach && Math.Abs(cy - Y) > 0;
        if (Math.Abs(dx) > 40 * S)
        {
            bool run = s.Run || Math.Abs(dx) > 160 * S;
            double speed = (run ? 170 : 55) * S;
            Facing = dx > 0 ? 1 : -1;
            string want = run ? "run" : "walk";
            if (Anim.Name != want) Play(want, run ? RunFps : WalkFps * 1.2, Acts[want].seq);
            X += Math.Sign(dx) * Math.Min(Math.Abs(dx), speed * dt);
            TickAnim(dt);
            return;
        }
        // close to the cursor
        if (inReach && Y - cy > 25 * S && !s.Run)
        {
            // wiggle, then pounce at it
            FinishStepNoCallback();
            Interrupt();
            Enqueue(AnimStep("hunting", 7, CrouchSeq, loops: 2, pose: Posture.Stand));
            double land = Math.Clamp(cx + Facing * 30 * S, blo, bhi);
            var j = JumpStep(land, Plat.Y, Plat, apex: Math.Max(cy + 25 * S, Y - reach));
            Enqueue(j);
            if (_rng.NextDouble() < 0.5) Enqueue(Act("play"));
            else Enqueue(Act("happy"));
            return;
        }
        // cursor is out of reach (or we were summoned): sit and look at it
        if (s.Run) { FinishStep(); return; }
        if (Anim.Name != "head_tilt") Play("head_tilt", 5, R(0, 15));
        Facing = cx >= X ? 1 : -1;
        TickAnim(dt);
    }

    void FinishStepNoCallback() { _cur = null; _pose = Posture.Stand; }

    // ================================================================ airborne physics
    void StartFall(double vx, double vy)
    {
        Interrupt();
        _air = Air.Falling; _vx = vx; _vy = vy; _airT = 0;
        _climbing = false; JumpFrame(JF.Fall);
    }

    void UpdateAir(double dt)
    {
        _airT += dt;
        double g = Gravity * S;
        switch (_air)
        {
            case Air.Dragged:
                TickAnim(dt);
                return;

            case Air.Crouch:
            {
                JumpFrame(JF.Crouch);
                if (_airT < 0.18) return;
                var s = _cur;
                // ballistic arc through the apex to the target
                double apex = Math.Min(s.ApexY, Math.Min(Y, s.JumpY) - 10 * S);
                _vy0 = -Math.Sqrt(2 * g * (Y - apex));
                double tUp = -_vy0 / g, tDown = Math.Sqrt(2 * (s.JumpY - apex) / g);
                _flightT = tUp + tDown;
                _vx = (s.JumpX - X) / _flightT; _vy = _vy0;
                _air = Air.Flying; _airT = 0;
                return;
            }

            case Air.Flying:
            {
                var s = _cur;
                X += _vx * dt; Y += _vy * dt; _vy += g * dt;
                double k = _vy / -_vy0; // 1 at launch, 0 at apex, negative falling
                JumpFrame(k > 0.55 ? JF.Launch : k > 0.15 ? JF.Rise : k > -0.2 ? JF.Apex : k > -0.6 ? JF.Fall : JF.FallLate);
                if (_airT >= _flightT)
                {
                    X = s.JumpX; Y = s.JumpY;
                    Plat = s.JumpPlat ?? GroundAt(X, Y);
                    if (Plat.IsWindow && !UsableWindow(Plat.Hwnd, out _)) Plat = GroundAt(X, Y);
                    _air = Air.Landing; _airT = 0;
                }
                return;
            }

            case Air.Falling:
            {
                double prevY = Y;
                X += _vx * dt; Y += _vy * dt; _vy += g * dt; _vx *= Math.Pow(0.6, dt);
                JumpFrame(_vy < 0 ? JF.Rise : JF.Fall);
                // stay on screen horizontally
                var mi = MonitorAt((int)X, (int)Math.Max(prevY, Y) - 2);
                double minX = mi.rcWork.Left + 20 * S, maxX = mi.rcWork.Right - 20 * S;
                if (X < minX) { X = minX; _vx = -_vx * 0.4; Facing = 1; }
                if (X > maxX) { X = maxX; _vx = -_vx * 0.4; Facing = -1; }
                if (Y < mi.rcMonitor.Top + 10 && _vy < 0) _vy = 0;
                // land on the active window's top edge if we cross it, else on the ground
                if (_vy > 0 && _cfg.ClimbWindows)
                {
                    var h = GetAncestor(GetForegroundWindow(), GA_ROOT);
                    if (UsableWindow(h, out var r) && prevY <= r.Top && Y >= r.Top && X > r.Left + 10 && X < r.Right - 10)
                    {
                        Y = r.Top; Plat = new Platform { Hwnd = h, Left = r.Left, Right = r.Right, Y = r.Top };
                        _air = Air.Landing; _airT = 0; return;
                    }
                }
                var ground = GroundAt(X, prevY);
                if (Y >= ground.Y)
                {
                    Y = ground.Y; Plat = ground;
                    _air = Air.Landing; _airT = 0;
                }
                return;
            }

            case Air.Landing:
                JumpFrame(_airT < 0.1 ? JF.Land1 : JF.Land2);
                if (_airT >= 0.22)
                {
                    _air = Air.None;
                    _pose = Posture.Stand;
                    if (_cur != null && _cur.Kind == StepKind.Jump) FinishStep();
                    else _cur = null;
                }
                return;
        }
    }
}
