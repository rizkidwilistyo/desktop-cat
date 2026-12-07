"""Thin Win32 layer over ctypes (standard library only).

Everything here calls DLLs that ship with Windows (user32, gdi32, shell32, dwmapi,
kernel32, gdiplus), so nothing extra has to be installed or trusted.
"""
import ctypes
from ctypes import wintypes as W

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32")
shell32 = ctypes.WinDLL("shell32")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
gdiplus = ctypes.WinDLL("gdiplus")

LRESULT = ctypes.c_ssize_t
UINT_PTR = ctypes.c_size_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", W.UINT), ("style", W.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", W.HINSTANCE),
                ("hIcon", W.HICON), ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH),
                ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR), ("hIconSm", W.HICON)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT), ("dwFlags", W.DWORD)]


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", W.UINT), ("dwTime", W.DWORD)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG), ("biPlanes", W.WORD),
                ("biBitCount", W.WORD), ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD),
                ("biClrImportant", W.DWORD)]


class ICONINFO(ctypes.Structure):
    _fields_ = [("fIcon", W.BOOL), ("xHotspot", W.DWORD), ("yHotspot", W.DWORD),
                ("hbmMask", W.HBITMAP), ("hbmColor", W.HBITMAP)]


class GUID(ctypes.Structure):
    _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD), ("Data4", ctypes.c_ubyte * 8)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT),
                ("uCallbackMessage", W.UINT), ("hIcon", W.HICON), ("szTip", ctypes.c_wchar * 128),
                ("dwState", W.DWORD), ("dwStateMask", W.DWORD), ("szInfo", ctypes.c_wchar * 256),
                ("uVersion", W.UINT), ("szInfoTitle", ctypes.c_wchar * 64), ("dwInfoFlags", W.DWORD),
                ("guidItem", GUID), ("hBalloonIcon", W.HICON)]


class GdiplusStartupInput(ctypes.Structure):
    _fields_ = [("GdiplusVersion", ctypes.c_uint32), ("DebugEventCallback", ctypes.c_void_p),
                ("SuppressBackgroundThread", W.BOOL), ("SuppressExternalCodecs", W.BOOL)]


def _f(dll, name, res, *args):
    fn = getattr(dll, name)
    fn.restype = res
    fn.argtypes = args
    return fn


P = ctypes.POINTER
VP = ctypes.c_void_p

RegisterClassExW = _f(user32, "RegisterClassExW", W.ATOM, P(WNDCLASSEXW))
CreateWindowExW = _f(user32, "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
                     ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, VP)
DefWindowProcW = _f(user32, "DefWindowProcW", LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
GetMessageW = _f(user32, "GetMessageW", W.BOOL, P(W.MSG), W.HWND, W.UINT, W.UINT)
TranslateMessage = _f(user32, "TranslateMessage", W.BOOL, P(W.MSG))
DispatchMessageW = _f(user32, "DispatchMessageW", LRESULT, P(W.MSG))
PostQuitMessage = _f(user32, "PostQuitMessage", None, ctypes.c_int)
DestroyWindow = _f(user32, "DestroyWindow", W.BOOL, W.HWND)
SetTimer = _f(user32, "SetTimer", UINT_PTR, W.HWND, UINT_PTR, W.UINT, VP)
UpdateLayeredWindow = _f(user32, "UpdateLayeredWindow", W.BOOL, W.HWND, W.HDC, P(W.POINT), P(W.SIZE),
                         W.HDC, P(W.POINT), W.DWORD, P(BLENDFUNCTION), W.DWORD)
GetDC = _f(user32, "GetDC", W.HDC, W.HWND)
ReleaseDC = _f(user32, "ReleaseDC", ctypes.c_int, W.HWND, W.HDC)
SetWindowPos = _f(user32, "SetWindowPos", W.BOOL, W.HWND, W.HWND, ctypes.c_int, ctypes.c_int,
                  ctypes.c_int, ctypes.c_int, W.UINT)
ShowWindow = _f(user32, "ShowWindow", W.BOOL, W.HWND, ctypes.c_int)
GetCursorPos = _f(user32, "GetCursorPos", W.BOOL, P(W.POINT))
SetCapture = _f(user32, "SetCapture", W.HWND, W.HWND)
ReleaseCapture = _f(user32, "ReleaseCapture", W.BOOL)
MonitorFromPoint = _f(user32, "MonitorFromPoint", W.HMONITOR, W.POINT, W.DWORD)
GetMonitorInfoW = _f(user32, "GetMonitorInfoW", W.BOOL, W.HMONITOR, P(MONITORINFO))
GetForegroundWindow = _f(user32, "GetForegroundWindow", W.HWND)
GetWindowRect = _f(user32, "GetWindowRect", W.BOOL, W.HWND, P(W.RECT))
IsWindowVisible = _f(user32, "IsWindowVisible", W.BOOL, W.HWND)
IsWindow = _f(user32, "IsWindow", W.BOOL, W.HWND)
IsIconic = _f(user32, "IsIconic", W.BOOL, W.HWND)
IsZoomed = _f(user32, "IsZoomed", W.BOOL, W.HWND)
GetClassNameW = _f(user32, "GetClassNameW", ctypes.c_int, W.HWND, W.LPWSTR, ctypes.c_int)
GetAncestor = _f(user32, "GetAncestor", W.HWND, W.HWND, W.UINT)
GetShellWindow = _f(user32, "GetShellWindow", W.HWND)
CreatePopupMenu = _f(user32, "CreatePopupMenu", W.HMENU)
AppendMenuW = _f(user32, "AppendMenuW", W.BOOL, W.HMENU, W.UINT, UINT_PTR, W.LPCWSTR)
TrackPopupMenu = _f(user32, "TrackPopupMenu", ctypes.c_int, W.HMENU, W.UINT, ctypes.c_int, ctypes.c_int,
                    ctypes.c_int, W.HWND, VP)
DestroyMenu = _f(user32, "DestroyMenu", W.BOOL, W.HMENU)
SetForegroundWindow = _f(user32, "SetForegroundWindow", W.BOOL, W.HWND)
PostMessageW = _f(user32, "PostMessageW", W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
CreateIconIndirect = _f(user32, "CreateIconIndirect", W.HICON, P(ICONINFO))
GetLastInputInfo = _f(user32, "GetLastInputInfo", W.BOOL, P(LASTINPUTINFO))
LoadCursorW = _f(user32, "LoadCursorW", W.HANDLE, W.HINSTANCE, VP)
SetCursor = _f(user32, "SetCursor", W.HANDLE, W.HANDLE)
RegisterWindowMessageW = _f(user32, "RegisterWindowMessageW", W.UINT, W.LPCWSTR)
try:
    GetDpiForWindow = _f(user32, "GetDpiForWindow", W.UINT, W.HWND)
except AttributeError:          # Windows 8.1 and older
    GetDpiForWindow = None
try:
    SetProcessDpiAwarenessContext = _f(user32, "SetProcessDpiAwarenessContext", W.BOOL, VP)
except AttributeError:
    SetProcessDpiAwarenessContext = None

CreateCompatibleDC = _f(gdi32, "CreateCompatibleDC", W.HDC, W.HDC)
CreateDIBSection = _f(gdi32, "CreateDIBSection", W.HBITMAP, W.HDC, P(BITMAPINFOHEADER), W.UINT, P(VP),
                      W.HANDLE, W.DWORD)
SelectObject = _f(gdi32, "SelectObject", W.HGDIOBJ, W.HDC, W.HGDIOBJ)
DeleteObject = _f(gdi32, "DeleteObject", W.BOOL, W.HGDIOBJ)
DeleteDC = _f(gdi32, "DeleteDC", W.BOOL, W.HDC)
CreateBitmap = _f(gdi32, "CreateBitmap", W.HBITMAP, ctypes.c_int, ctypes.c_int, W.UINT, W.UINT, VP)

Shell_NotifyIconW = _f(shell32, "Shell_NotifyIconW", W.BOOL, W.DWORD, P(NOTIFYICONDATAW))
DwmGetWindowAttribute = _f(dwmapi, "DwmGetWindowAttribute", ctypes.c_long, W.HWND, W.DWORD, VP, W.DWORD)
GetModuleHandleW = _f(kernel32, "GetModuleHandleW", W.HMODULE, W.LPCWSTR)
GetTickCount = _f(kernel32, "GetTickCount", W.DWORD)
CreateMutexW = _f(kernel32, "CreateMutexW", W.HANDLE, VP, W.BOOL, W.LPCWSTR)

# GDI+ flat API
GdiplusStartup = _f(gdiplus, "GdiplusStartup", ctypes.c_int, P(ctypes.c_size_t), P(GdiplusStartupInput), VP)
GdipCreateBitmapFromFile = _f(gdiplus, "GdipCreateBitmapFromFile", ctypes.c_int, W.LPCWSTR, P(VP))
GdipCloneBitmapAreaI = _f(gdiplus, "GdipCloneBitmapAreaI", ctypes.c_int, ctypes.c_int, ctypes.c_int,
                          ctypes.c_int, ctypes.c_int, ctypes.c_int, VP, P(VP))
GdipCreateBitmapFromScan0 = _f(gdiplus, "GdipCreateBitmapFromScan0", ctypes.c_int, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_int, VP, P(VP))
GdipGetImageGraphicsContext = _f(gdiplus, "GdipGetImageGraphicsContext", ctypes.c_int, VP, P(VP))
GdipSetInterpolationMode = _f(gdiplus, "GdipSetInterpolationMode", ctypes.c_int, VP, ctypes.c_int)
GdipSetPixelOffsetMode = _f(gdiplus, "GdipSetPixelOffsetMode", ctypes.c_int, VP, ctypes.c_int)
GdipSetCompositingMode = _f(gdiplus, "GdipSetCompositingMode", ctypes.c_int, VP, ctypes.c_int)
GdipCreateImageAttributes = _f(gdiplus, "GdipCreateImageAttributes", ctypes.c_int, P(VP))
GdipSetImageAttributesWrapMode = _f(gdiplus, "GdipSetImageAttributesWrapMode", ctypes.c_int, VP, ctypes.c_int,
                                    W.DWORD, W.BOOL)
GdipDrawImageRectRectI = _f(gdiplus, "GdipDrawImageRectRectI", ctypes.c_int, VP, VP,
                            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                            ctypes.c_int, VP, VP, VP)
GdipDeleteGraphics = _f(gdiplus, "GdipDeleteGraphics", ctypes.c_int, VP)
GdipDisposeImage = _f(gdiplus, "GdipDisposeImage", ctypes.c_int, VP)
GdipDisposeImageAttributes = _f(gdiplus, "GdipDisposeImageAttributes", ctypes.c_int, VP)

# constants
WS_POPUP = 0x80000000
WS_EX_LAYERED, WS_EX_TOOLWINDOW, WS_EX_TOPMOST, WS_EX_NOACTIVATE = 0x80000, 0x80, 0x8, 0x08000000
WM_DESTROY, WM_TIMER, WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP = 0x2, 0x113, 0x200, 0x201, 0x202
WM_LBUTTONDBLCLK, WM_RBUTTONUP, WM_MOUSEACTIVATE, WM_APP = 0x203, 0x205, 0x21, 0x8000
WM_SETCURSOR, WM_DISPLAYCHANGE, WM_DPICHANGED, WM_CAPTURECHANGED = 0x20, 0x7E, 0x2E0, 0x215
MA_NOACTIVATE = 3
ULW_ALPHA = 2
AC_SRC_OVER, AC_SRC_ALPHA = 0, 1
HWND_TOPMOST = W.HWND(-1)
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 1, 2, 0x10
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
MONITOR_DEFAULTTONEAREST = 2
NIM_ADD, NIM_DELETE, NIF_MESSAGE, NIF_ICON, NIF_TIP = 0, 2, 1, 2, 4
MF_STRING, MF_SEPARATOR, MF_CHECKED, MF_POPUP, MF_GRAYED = 0, 0x800, 8, 0x10, 1
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY = 2, 0x100, 0x80
IDC_HAND, IDC_SIZEALL = 32649, 32646
GA_ROOT = 2
DWMWA_EXTENDED_FRAME_BOUNDS, DWMWA_CLOAKED = 9, 14
CS_DBLCLKS = 8
ERROR_ALREADY_EXISTS = 183
DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4


def h(v):
    """Normalise a handle returned by ctypes (None for NULL) to an int."""
    return v or 0


def cursor_pos():
    p = W.POINT()
    if not GetCursorPos(ctypes.byref(p)):
        return None
    return p.x, p.y


def class_name(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    n = GetClassNameW(hwnd, buf, 256)
    return buf.value if n > 0 else ""


def rect_tuple(r):
    return (r.left, r.top, r.right, r.bottom)


def monitor_at(x, y):
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    GetMonitorInfoW(MonitorFromPoint(W.POINT(int(x), int(y)), MONITOR_DEFAULTTONEAREST), ctypes.byref(mi))
    return rect_tuple(mi.rcMonitor), rect_tuple(mi.rcWork)


SHELL_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Progman", "WorkerW", "NotifyIconOverflowWindow",
                 "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow"}


class Native:
    """What the cat needs to know about the desktop."""

    def __init__(self):
        self.self_hwnd = 0
        self._last = (0, 0)

    def cursor_pos(self):
        p = cursor_pos()       # fails on the secure desktop (lock screen): keep the last one
        if p is not None:
            self._last = p
        return self._last

    monitor_at = staticmethod(monitor_at)

    def idle_ms(self):
        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not GetLastInputInfo(ctypes.byref(lii)):
            return 0
        return (GetTickCount() - lii.dwTime) & 0xFFFFFFFF

    def foreground_root(self):
        fg = h(GetForegroundWindow())
        return h(GetAncestor(fg, GA_ROOT)) if fg else 0

    def window_frame(self, hwnd):
        """Top-level window rect (without the invisible resize border) if the cat may stand on it."""
        if not hwnd or hwnd == self.self_hwnd or not IsWindow(hwnd) or not IsWindowVisible(hwnd) \
                or IsIconic(hwnd) or IsZoomed(hwnd):
            return None
        cloaked = ctypes.c_int(0)
        if DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), 4) == 0 and cloaked.value:
            return None
        if class_name(hwnd) in SHELL_CLASSES:
            return None
        r = W.RECT()
        if DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(W.RECT)) != 0:
            if not GetWindowRect(hwnd, ctypes.byref(r)):
                return None
        if r.right - r.left <= 200 or r.bottom - r.top <= 120:
            return None
        return rect_tuple(r)


# ---------------------------------------------------------------- GDI+ sprite loader
_gdip_token = None
PixelFormat32bppARGB = 0x0026200A
PixelFormat32bppPARGB = 0x000E200B


def _gdip_start():
    global _gdip_token
    if _gdip_token is None:
        inp = GdiplusStartupInput(1, None, False, False)
        tok = ctypes.c_size_t()
        st = GdiplusStartup(ctypes.byref(tok), ctypes.byref(inp), None)
        if st != 0:
            raise OSError("GdiplusStartup failed: %d" % st)
        _gdip_token = tok


def _ok(st, what):
    if st != 0:
        raise OSError("%s failed (GDI+ status %d)" % (what, st))


def gdiplus_loader(path, cell_w, cell_h, frames, k):
    """Decode a strip and resample each cell to scale k. Returns [(w, h, premultiplied BGRA bytes)]."""
    from .sprites import scaled_size
    _gdip_start()
    w, h_ = scaled_size(cell_w, cell_h, k)
    strip = VP()
    _ok(GdipCreateBitmapFromFile(path, ctypes.byref(strip)), "Loading " + path)
    attrs = VP()
    _ok(GdipCreateImageAttributes(ctypes.byref(attrs)), "GdipCreateImageAttributes")
    GdipSetImageAttributesWrapMode(attrs, 3, 0, False)     # TileFlipXY: no dark fringe at cell edges
    out = []
    try:
        for i in range(frames):
            cell = VP()
            _ok(GdipCloneBitmapAreaI(i * cell_w, 0, cell_w, cell_h, PixelFormat32bppARGB, strip, ctypes.byref(cell)),
                "GdipCloneBitmapAreaI")
            buf = (ctypes.c_ubyte * (w * h_ * 4))()
            dst = VP()
            g = VP()
            try:
                _ok(GdipCreateBitmapFromScan0(w, h_, w * 4, PixelFormat32bppPARGB, ctypes.addressof(buf),
                                              ctypes.byref(dst)), "GdipCreateBitmapFromScan0")
                _ok(GdipGetImageGraphicsContext(dst, ctypes.byref(g)), "GdipGetImageGraphicsContext")
                GdipSetCompositingMode(g, 1)          # SourceCopy
                GdipSetInterpolationMode(g, 7)        # HighQualityBicubic
                GdipSetPixelOffsetMode(g, 4)          # HighQuality
                _ok(GdipDrawImageRectRectI(g, cell, 0, 0, w, h_, 0, 0, cell_w, cell_h, 2, attrs, None, None),
                    "GdipDrawImageRectRectI")
            finally:
                if g:
                    GdipDeleteGraphics(g)
                if dst:
                    GdipDisposeImage(dst)
                GdipDisposeImage(cell)
            out.append((w, h_, bytes(buf)))
    finally:
        GdipDisposeImageAttributes(attrs)
        GdipDisposeImage(strip)
    return out
