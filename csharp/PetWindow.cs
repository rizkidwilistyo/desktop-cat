using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using static DesktopCat.Native;

namespace DesktopCat;

/// <summary>
/// A borderless, per-pixel-alpha, always-on-top, never-activated tool window that
/// shows the cat. Transparent pixels are click-through, so it never blocks your work.
/// </summary>
internal sealed unsafe class PetWindow
{
    const string ClassName = "DesktopCatWindow";
    const uint WM_TRAY = WM_APP + 1;
    const int TimerId = 1;

    readonly Settings _cfg;
    readonly SpriteBank _bank;
    IntPtr _hwnd, _memDc, _dib, _oldBmp;
    uint* _bits;
    int _cw, _ch;                       // canvas size
    Cat _cat;
    static WndProc _procKeepAlive;      // prevent GC of the delegate
    static PetWindow _instance;
    readonly Stopwatch _clock = Stopwatch.StartNew();
    double _lastT, _slowT, _topmostT;
    IntPtr _trayIcon;
    uint _taskbarCreatedMsg;
    bool _hidden;

    // last rendered state, to skip redundant redraws
    Anim _rAnim; int _rFrame = -1, _rFacing, _rX = int.MinValue, _rY;

    // mouse
    bool _down, _dragging; int _downX, _downY;

    public PetWindow(Settings cfg, SpriteBank bank) { _cfg = cfg; _bank = bank; _instance = this; }

    public void Run()
    {
        IntPtr inst = GetModuleHandleW(null);
        _procKeepAlive = Proc;
        var wc = new WNDCLASSEX
        {
            cbSize = (uint)Marshal.SizeOf<WNDCLASSEX>(),
            style = CS_DBLCLKS,
            lpfnWndProc = Marshal.GetFunctionPointerForDelegate(_procKeepAlive),
            hInstance = inst,
            hCursor = LoadCursorW(IntPtr.Zero, (IntPtr)IDC_HAND),
            lpszClassName = Marshal.StringToHGlobalUni(ClassName),
        };
        RegisterClassExW(ref wc);
        _hwnd = CreateWindowExW(WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_NOACTIVATE,
            ClassName, "Desktop Cat", WS_POPUP, 0, 0, 1, 1, IntPtr.Zero, IntPtr.Zero, inst, IntPtr.Zero);
        if (_hwnd == IntPtr.Zero) throw new Exception("CreateWindowEx failed: " + Marshal.GetLastWin32Error());

        ApplyScale();
        _cat = new Cat(_bank, _cfg, _hwnd);
        _taskbarCreatedMsg = RegisterWindowMessageW("TaskbarCreated");
        AddTrayIcon();
        Render(force: true);
        ShowWindow(_hwnd, SW_SHOWNOACTIVATE);
        SetTimer(_hwnd, (IntPtr)TimerId, 15, IntPtr.Zero);

        while (GetMessageW(out var msg, IntPtr.Zero, 0, 0) > 0)
        {
            TranslateMessage(ref msg);
            DispatchMessageW(ref msg);
        }
        RemoveTrayIcon();
    }

    // ------------------------------------------------------------------ scale / canvas
    double CurrentScale()
    {
        uint dpi = _hwnd != IntPtr.Zero ? GetDpiForWindow(_hwnd) : 96;
        if (dpi == 0) dpi = 96;
        return Math.Round(_cfg.Size * dpi / 96.0 * 4) / 4; // quantise so we don't rescale constantly
    }

    void ApplyScale()
    {
        double s = CurrentScale();
        if (Math.Abs(s - _bank.Scale) < 0.001 && _dib != IntPtr.Zero) return;
        _bank.SetScale(s);
        int pad = (int)Math.Ceiling(4 * s);
        _cw = _bank.MaxW + pad * 2;
        _ch = _bank.MaxAbove + _bank.MaxBelow + pad;
        if (_memDc != IntPtr.Zero) { SelectObject(_memDc, _oldBmp); DeleteObject(_dib); DeleteDC(_memDc); }
        IntPtr screen = GetDC(IntPtr.Zero);
        _memDc = CreateCompatibleDC(screen);
        ReleaseDC(IntPtr.Zero, screen);
        var bi = new BITMAPINFOHEADER { biSize = (uint)sizeof(BITMAPINFOHEADER), biWidth = _cw, biHeight = -_ch, biPlanes = 1, biBitCount = 32 };
        _dib = CreateDIBSection(_memDc, ref bi, 0, out IntPtr bits, IntPtr.Zero, 0);
        _bits = (uint*)bits;
        _oldBmp = SelectObject(_memDc, _dib);
        _rFrame = -1;
    }

    int AnchorX => _cw / 2;
    int AnchorY => _ch - _bank.MaxBelow - (int)Math.Ceiling(2 * _bank.Scale); // paw line inside the canvas

    // ------------------------------------------------------------------ rendering
    void Render(bool force = false)
    {
        if (_cat == null) return;
        var anim = _cat.Anim;
        int fi = _cat.FrameIndex, facing = _cat.Facing;
        int wx = (int)Math.Round(_cat.X) - AnchorX, wy = (int)Math.Round(_cat.Y) - AnchorY;
        bool imageChanged = force || anim != _rAnim || fi != _rFrame || facing != _rFacing;
        if (!imageChanged && wx == _rX && wy == _rY) return;

        if (imageChanged)
        {
            new Span<uint>(_bits, _cw * _ch).Clear();
            var f = anim.Frames[fi];
            int cellX = AnchorX - f.CellW / 2, oy = AnchorY - f.Baseline + f.OffY;
            bool flip = facing < 0;
            for (int y = 0; y < f.H; y++)
            {
                int dy = oy + y; if (dy < 0 || dy >= _ch) continue;
                for (int x = 0; x < f.W; x++)
                {
                    int cx = f.OffX + x;
                    int dx = cellX + (flip ? f.CellW - 1 - cx : cx);
                    if (dx < 0 || dx >= _cw) continue;
                    _bits[dy * _cw + dx] = f.Px[y * f.W + x];
                }
            }
        }
        var dst = new POINT(wx, wy);
        var size = new SIZE(_cw, _ch);
        var src = new POINT(0, 0);
        var blend = new BLENDFUNCTION { BlendOp = AC_SRC_OVER, SourceConstantAlpha = 255, AlphaFormat = AC_SRC_ALPHA };
        UpdateLayeredWindow(_hwnd, IntPtr.Zero, ref dst, ref size, _memDc, ref src, 0, ref blend, ULW_ALPHA);
        _rAnim = anim; _rFrame = fi; _rFacing = facing; _rX = wx; _rY = wy;
    }

    // ------------------------------------------------------------------ main loop tick
    void Tick()
    {
        double t = _clock.Elapsed.TotalSeconds;
        double dt = Math.Min(0.05, t - _lastT);
        _lastT = t;
        GetCursorPos(out var c);

        if (t - _slowT > 1.0)
        {
            _slowT = t;
            ApplyScale();
            UpdateFullscreenHiding();
        }
        if (t - _topmostT > 2.0)
        {
            _topmostT = t;
            if (!_hidden) SetWindowPos(_hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
        }

        if (_dragging) _cat.DragTo(c.X, c.Y);
        _cat.Update(dt, c.X, c.Y);
        if (!_hidden) Render();
    }

    void UpdateFullscreenHiding()
    {
        bool hide = false;
        if (_cfg.HideInFullscreen)
        {
            IntPtr fg = GetForegroundWindow();
            if (fg != IntPtr.Zero && fg != _hwnd && fg != GetShellWindow())
            {
                string cls = ClassName(fg);
                if (cls != "Progman" && cls != "WorkerW" && cls != "Shell_TrayWnd" && GetWindowRect(fg, out var r))
                {
                    var mi = MonitorAt((r.Left + r.Right) / 2, (r.Top + r.Bottom) / 2);
                    hide = r.Left <= mi.rcMonitor.Left && r.Top <= mi.rcMonitor.Top && r.Right >= mi.rcMonitor.Right && r.Bottom >= mi.rcMonitor.Bottom;
                }
            }
        }
        if (hide != _hidden)
        {
            _hidden = hide;
            ShowWindow(_hwnd, hide ? SW_HIDE : SW_SHOWNOACTIVATE);
            if (!hide) Render(force: true);
        }
    }

    // ------------------------------------------------------------------ window procedure
    static IntPtr Proc(IntPtr h, uint msg, IntPtr w, IntPtr l)
    {
        try { return _instance.Handle(h, msg, w, l); }
        catch (Exception ex) { Program.Log(ex); return DefWindowProcW(h, msg, w, l); }
    }

    IntPtr Handle(IntPtr h, uint msg, IntPtr w, IntPtr l)
    {
        switch (msg)
        {
            case WM_TIMER: Tick(); return IntPtr.Zero;
            case WM_MOUSEACTIVATE: return (IntPtr)MA_NOACTIVATE;
            case WM_SETCURSOR:
                SetCursor(LoadCursorW(IntPtr.Zero, (IntPtr)(_dragging ? IDC_SIZEALL : IDC_HAND)));
                return (IntPtr)1;
            case WM_LBUTTONDOWN:
            {
                GetCursorPos(out var p);
                _down = true; _dragging = false; _downX = p.X; _downY = p.Y;
                SetCapture(h);
                return IntPtr.Zero;
            }
            case WM_MOUSEMOVE:
            {
                GetCursorPos(out var p);
                if (_down)
                {
                    if (!_dragging && (Math.Abs(p.X - _downX) > 4 || Math.Abs(p.Y - _downY) > 4))
                    {
                        _dragging = true;
                        _cat.BeginDrag(_downX, _downY);
                    }
                }
                else _cat.OnPet(p.X);
                return IntPtr.Zero;
            }
            case WM_LBUTTONUP:
            {
                bool wasDrag = _dragging, wasDown = _down;
                _down = false; _dragging = false;
                ReleaseCapture();
                if (wasDrag) _cat.EndDrag();
                else if (wasDown) _cat.OnClick();
                return IntPtr.Zero;
            }
            case WM_CAPTURECHANGED:
                if (_dragging) { _dragging = false; _down = false; _cat.EndDrag(); }
                return IntPtr.Zero;
            case WM_LBUTTONDBLCLK:
                _cat.OnDoubleClick();
                return IntPtr.Zero;
            case WM_RBUTTONUP:
                ShowMenu();
                return IntPtr.Zero;
            case WM_TRAY:
            {
                uint ev = (uint)((long)l & 0xFFFF);
                if (ev == WM_RBUTTONUP) ShowMenu();
                else if (ev == WM_LBUTTONDBLCLK || ev == WM_LBUTTONUP) _cat.ComeHere();
                return IntPtr.Zero;
            }
            case WM_DISPLAYCHANGE:
            case WM_DPICHANGED:
                ApplyScale(); Render(force: true);
                return IntPtr.Zero;
            case WM_DESTROY:
                PostQuitMessage(0);
                return IntPtr.Zero;
        }
        if (msg == _taskbarCreatedMsg && msg != 0) { AddTrayIcon(); return IntPtr.Zero; }
        return DefWindowProcW(h, msg, w, l);
    }

    // ------------------------------------------------------------------ tray icon + menu
    void AddTrayIcon()
    {
        if (_trayIcon == IntPtr.Zero) _trayIcon = MakeIcon();
        var d = TrayData();
        d.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP;
        Shell_NotifyIconW(NIM_ADD, ref d);
    }

    void RemoveTrayIcon()
    {
        var d = TrayData();
        Shell_NotifyIconW(NIM_DELETE, ref d);
    }

    NOTIFYICONDATA TrayData() => new()
    {
        cbSize = (uint)Marshal.SizeOf<NOTIFYICONDATA>(), hWnd = _hwnd, uID = 1, uCallbackMessage = WM_TRAY,
        hIcon = _trayIcon, szTip = "Desktop Cat (right-click for options)", szInfo = "", szInfoTitle = ""
    };

    IntPtr MakeIcon()
    {
        // 32x32 icon: head and shoulders of the first idle frame, box-filtered
        const int N = 32;
        var src = _bank.Get("idle").Frames[0];
        var px = new uint[N * N];
        int side = Math.Min(src.W, src.H);
        double s = side / (double)N;
        int offX = src.W - side; // the face is on the right side of the sitting pose
        for (int y = 0; y < N; y++)
            for (int x = 0; x < N; x++)
            {
                double a = 0, r = 0, g = 0, b = 0; int cnt = 0;
                for (int sy = (int)(y * s); sy < (int)((y + 1) * s) && sy < src.H; sy++)
                    for (int sx = (int)(x * s) + offX; sx < (int)((x + 1) * s) + offX && sx < src.W; sx++)
                    {
                        uint p = src.Px[sy * src.W + sx];
                        a += p >> 24; r += (p >> 16) & 255; g += (p >> 8) & 255; b += p & 255; cnt++;
                    }
                if (cnt > 0) px[y * N + x] = ((uint)(a / cnt) << 24) | ((uint)(r / cnt) << 16) | ((uint)(g / cnt) << 8) | (uint)(b / cnt);
            }
        var bi = new BITMAPINFOHEADER { biSize = (uint)sizeof(BITMAPINFOHEADER), biWidth = N, biHeight = -N, biPlanes = 1, biBitCount = 32 };
        IntPtr screen = GetDC(IntPtr.Zero);
        IntPtr color = CreateDIBSection(screen, ref bi, 0, out IntPtr bits, IntPtr.Zero, 0);
        ReleaseDC(IntPtr.Zero, screen);
        Marshal.Copy(Array.ConvertAll(px, v => unchecked((int)v)), 0, bits, px.Length);
        IntPtr mask = CreateBitmap(N, N, 1, 1, IntPtr.Zero);
        var ii = new ICONINFO { fIcon = 1, hbmColor = color, hbmMask = mask };
        IntPtr icon = CreateIconIndirect(ref ii);
        DeleteObject(color); DeleteObject(mask);
        return icon;
    }

    enum Cmd { ComeHere = 1, Nap, Play, Chase, Climb, HideFull, SizeT, SizeS, SizeM, SizeL, Autostart, Quit }

    void ShowMenu()
    {
        IntPtr m = CreatePopupMenu();
        AppendMenuW(m, MF_STRING | MF_GRAYED, IntPtr.Zero, "Desktop Cat");
        AppendMenuW(m, MF_SEPARATOR, IntPtr.Zero, null);
        AppendMenuW(m, MF_STRING, (IntPtr)Cmd.ComeHere, "Come here!");
        AppendMenuW(m, MF_STRING, (IntPtr)Cmd.Play, "Play with the ball");
        AppendMenuW(m, MF_STRING, (IntPtr)Cmd.Nap, "Take a nap");
        AppendMenuW(m, MF_SEPARATOR, IntPtr.Zero, null);
        AppendMenuW(m, MF_STRING | (_cfg.ChaseCursor ? MF_CHECKED : 0), (IntPtr)Cmd.Chase, "Chase my mouse cursor");
        AppendMenuW(m, MF_STRING | (_cfg.ClimbWindows ? MF_CHECKED : 0), (IntPtr)Cmd.Climb, "Climb onto windows");
        AppendMenuW(m, MF_STRING | (_cfg.HideInFullscreen ? MF_CHECKED : 0), (IntPtr)Cmd.HideFull, "Hide during full-screen apps");
        IntPtr size = CreatePopupMenu();
        AppendMenuW(size, MF_STRING | (_cfg.Size == 0.75 ? MF_CHECKED : 0), (IntPtr)Cmd.SizeT, "Tiny");
        AppendMenuW(size, MF_STRING | (_cfg.Size == 1.25 ? MF_CHECKED : 0), (IntPtr)Cmd.SizeS, "Small");
        AppendMenuW(size, MF_STRING | (_cfg.Size == 2.0 ? MF_CHECKED : 0), (IntPtr)Cmd.SizeM, "Medium");
        AppendMenuW(size, MF_STRING | (_cfg.Size == 3.0 ? MF_CHECKED : 0), (IntPtr)Cmd.SizeL, "Large");
        AppendMenuW(m, MF_POPUP, size, "Size");
        AppendMenuW(m, MF_STRING | (Settings.StartWithWindows ? MF_CHECKED : 0), (IntPtr)Cmd.Autostart, "Start with Windows");
        AppendMenuW(m, MF_SEPARATOR, IntPtr.Zero, null);
        AppendMenuW(m, MF_STRING, (IntPtr)Cmd.Quit, "Quit");

        GetCursorPos(out var p);
        SetForegroundWindow(_hwnd); // required so the menu closes when clicking elsewhere
        int cmd = TrackPopupMenu(m, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY, p.X, p.Y, 0, _hwnd, IntPtr.Zero);
        DestroyMenu(m);
        PostMessageW(_hwnd, 0, IntPtr.Zero, IntPtr.Zero);

        switch ((Cmd)cmd)
        {
            case Cmd.ComeHere: _cat.ComeHere(); break;
            case Cmd.Nap: _cat.Nap(); break;
            case Cmd.Play: _cat.PlayNow(); break;
            case Cmd.Chase: _cfg.ChaseCursor = !_cfg.ChaseCursor; _cfg.Save(); break;
            case Cmd.Climb: _cfg.ClimbWindows = !_cfg.ClimbWindows; _cfg.Save(); break;
            case Cmd.HideFull: _cfg.HideInFullscreen = !_cfg.HideInFullscreen; _cfg.Save(); break;
            case Cmd.SizeT: SetSize(0.75); break;
            case Cmd.SizeS: SetSize(1.25); break;
            case Cmd.SizeM: SetSize(2.0); break;
            case Cmd.SizeL: SetSize(3.0); break;
            case Cmd.Autostart: Settings.StartWithWindows = !Settings.StartWithWindows; break;
            case Cmd.Quit: DestroyWindow(_hwnd); break;
        }
    }

    void SetSize(double s)
    {
        _cfg.Size = s; _cfg.Save();
        ApplyScale(); Render(force: true);
    }
}
