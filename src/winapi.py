"""Win32 API wrappers using ctypes only.

No third-party dependency. All functions are safe no-ops on non-Windows.
"""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
else:  # pragma: no cover
    user32 = kernel32 = gdi32 = dwmapi = advapi32 = shell32 = None

# ---- constants ----
GWL_STYLE = -16
GWL_EXSTYLE = -20
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_BORDER = 0x00800000
WS_DLGFRAME = 0x00400000
# Non-client frame styles that make DWM draw a title bar and resize border.
# Removing them while cropping stops the cropped window from showing a title
# bar and black border lines around the region.
WS_FRAME_MASK = WS_CAPTION | WS_THICKFRAME | WS_BORDER | WS_DLGFRAME
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
LWA_COLORKEY = 0x00000001
LWA_ALPHA = 0x00000002

HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
HWND_TOP = 0
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_SHOWWINDOW = 0x0040
SWP_NOACTIVATE = 0x0010
SWP_NOZORDER = 0x0004
SWP_NOOWNERZORDER = 0x0200
GW_HWNDPREV = 3
HWND_TOP = 0
ERROR_ALREADY_EXISTS = 183
SINGLE_INSTANCE_MUTEX = "Local\\WindowTool_SingleInstance"

# Process / token access for integrity-level detection
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TokenIntegrityLevel = 25
SECURITY_MANDATORY_MEDIUM_RID = 0x00002000  # standard (non-elevated) user
SECURITY_MANDATORY_HIGH_RID = 0x00003000    # elevated administrator

SW_HIDE = 0
SW_SHOWMINIMIZED = 2
SW_MINIMIZE = 6
SW_SHOWNORMAL = 1
SW_SHOWMINIMIZED = 2
SW_SHOWMAXIMIZED = 3
SW_MAXIMIZE = SW_SHOWMAXIMIZED
SW_RESTORE = 9

SWP_FLAGS_KEEP = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE

MONITOR_DEFAULTTONEAREST = 0x00000002
SPI_GETWORKAREA = 0x0030

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_BORDER_COLOR = 34
DWMWA_COLOR_DEFAULT = 0xFFFFFFFF
DWMWA_EXTENDED_FRAME_BOUNDS = 9
WS_EX_TOPMOST = 0x00000008
NULLREGION = 1
SIMPLEREGION = 2
COMPLEXREGION = 3

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

VK_MAP = {
    "0": 0x30, "1": 0x31, "2": 0x32, "3": 0x33, "4": 0x34,
    "5": 0x35, "6": 0x36, "7": 0x37, "8": 0x38, "9": 0x39,
    "A": 0x41, "B": 0x42, "C": 0x43, "D": 0x44, "E": 0x45,
    "F": 0x46, "G": 0x47, "H": 0x48, "I": 0x49, "J": 0x4A,
    "K": 0x4B, "L": 0x4C, "M": 0x4D, "N": 0x4E, "O": 0x4F,
    "P": 0x50, "Q": 0x51, "R": 0x52, "S": 0x53, "T": 0x54,
    "U": 0x55, "V": 0x56, "W": 0x57, "X": 0x58, "Y": 0x59,
    "Z": 0x5A,
}

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    class_name: str
    pid: int
    rect: tuple[int, int, int, int]

    @property
    def width(self) -> int:
        return self.rect[2] - self.rect[0]

    @property
    def height(self) -> int:
        return self.rect[3] - self.rect[1]


def _check(result, func, args):
    if not result:
        raise ctypes.WinError(ctypes.get_last_error())
    return result


if IS_WINDOWS:
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = wintypes.LONG
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
    user32.SetWindowLongW.restype = wintypes.LONG
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.SetLayeredWindowAttributes.argtypes = [wintypes.HWND, wintypes.COLORREF,
                                                   wintypes.BYTE, wintypes.DWORD]
    user32.GetLayeredWindowAttributes.argtypes = [
        wintypes.HWND, ctypes.POINTER(wintypes.COLORREF),
        ctypes.POINTER(wintypes.BYTE), ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.MoveWindow.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, wintypes.BOOL]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL,
                                      wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD,
                                         wintypes.BOOL]
    user32.AttachThreadInput.restype = wintypes.BOOL
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.RedrawWindow.argtypes = [wintypes.HWND, ctypes.c_void_p,
                                    ctypes.c_void_p, wintypes.UINT]
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
    user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT,
                                             ctypes.c_void_p, wintypes.UINT]
    dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                             ctypes.c_void_p, wintypes.DWORD]
    dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                             ctypes.c_void_p, wintypes.DWORD]
    dwmapi.DwmGetWindowAttribute.restype = wintypes.LONG
    HRGN = ctypes.c_void_p
    gdi32.CreateRectRgn.argtypes = [ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int]
    gdi32.CreateRectRgn.restype = HRGN
    gdi32.CreatePolygonRgn.argtypes = [ctypes.POINTER(wintypes.POINT),
                                       ctypes.c_int, ctypes.c_int]
    gdi32.CreatePolygonRgn.restype = HRGN
    user32.SetWindowRgn.argtypes = [wintypes.HWND, HRGN, wintypes.BOOL]
    user32.SetWindowRgn.restype = ctypes.c_int
    user32.GetWindowRgn.argtypes = [wintypes.HWND, HRGN]
    user32.GetWindowRgn.restype = ctypes.c_int
    gdi32.GetRgnBox.argtypes = [HRGN, ctypes.POINTER(wintypes.RECT)]
    gdi32.GetRgnBox.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]


def is_window(hwnd: int) -> bool:
    return bool(IS_WINDOWS and user32.IsWindow(hwnd))


def is_visible(hwnd: int) -> bool:
    return bool(IS_WINDOWS and user32.IsWindowVisible(hwnd))


def force_redraw(hwnd: int) -> bool:
    """Mark a window dirty without blocking the caller.

    DWM can treat a window fully covered by our overlay as occluded and stop
    sending it paint work.  A periodic asynchronous invalidation nudges it to
    repaint so a click's effect reaches the screen.  Crucially this does NOT
    use RDW_UPDATENOW: that would synchronously wait on another process and
    can freeze our UI (and any global input hook) if that process is busy.
    """
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        # INVALIDATE | ALLCHILDREN | FRAME  (no UPDATENOW / ERASENOW)
        return bool(user32.RedrawWindow(
            hwnd, None, None, 0x0001 | 0x0080 | 0x0400))
    except Exception:
        return False


def repaint_now(hwnd: int) -> bool:
    """Synchronously repaint a window's client area and children.

    After changing WS_* styles / the window region, DWM can leave the app's
    client area showing a stale composited frame (e.g. cropped Explorer text
    near the top looks yellow until the window is dragged).  A synchronous
    invalidate + erase + update forces the owning app to repaint now.  This
    is only used for one-off style/crop changes, never in a per-frame loop.
    """
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        # RDW_INVALIDATE | RDW_ALLCHILDREN | RDW_ERASE | RDW_UPDATENOW
        return bool(user32.RedrawWindow(
            hwnd, None, None, 0x0001 | 0x0080 | 0x0004 | 0x0100))
    except Exception:
        return False


def is_minimized(hwnd: int) -> bool:
    return bool(IS_WINDOWS and user32.IsIconic(hwnd))


def get_title(hwnd: int) -> str:
    if not IS_WINDOWS:
        return ""
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def get_class_name(hwnd: int) -> str:
    if not IS_WINDOWS:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def get_pid(hwnd: int) -> int:
    if not IS_WINDOWS:
        return 0
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def get_rect(hwnd: int) -> tuple[int, int, int, int]:
    if not IS_WINDOWS:
        return (0, 0, 0, 0)
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return (r.left, r.top, r.right, r.bottom)


def get_visible_rect(hwnd: int) -> tuple[int, int, int, int]:
    """Visible bounds of a window (excludes DWM's invisible resize borders).

    GetWindowRect on Windows 10/11 includes a few pixels on each side for
    resizing/shadow.  DWM's extended frame bounds match the painted window.
    """
    if IS_WINDOWS:
        try:
            r = wintypes.RECT()
            hr = dwmapi.DwmGetWindowAttribute(
                hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r),
                ctypes.sizeof(r))
            if hr == 0 and r.right > r.left and r.bottom > r.top:
                return (r.left, r.top, r.right, r.bottom)
        except Exception:
            pass
    return get_rect(hwnd)


def get_client_offset(hwnd: int) -> tuple[int, int, int, int]:
    """Client area in window-relative coordinates (relative to GetWindowRect).

    Returns (left, top, width, height).  For a classic window (Explorer,
    Notepad++) the client starts below the title bar and inside the resize
    border, e.g. (9, 38, w, h).  Cropping must stay within this area: a region
    that includes the title bar / non-client border makes DWM keep drawing
    them, so the "cropped" window shows a title bar plus black border lines.
    """
    if not IS_WINDOWS:
        return (0, 0, 0, 0)
    try:
        cr = wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(cr)):
            return (0, 0, 0, 0)
        pt = wintypes.POINT(0, 0)
        if not user32.ClientToScreen(hwnd, ctypes.byref(pt)):
            return (0, 0, 0, 0)
        raw = get_rect(hwnd)
        return (pt.x - raw[0], pt.y - raw[1],
                max(0, cr.right), max(0, cr.bottom))
    except Exception:
        return (0, 0, 0, 0)


def get_visible_insets(hwnd: int) -> tuple[int, int, int, int]:
    """DWM's invisible resize/shadow border thickness on each side.

    GetWindowRect includes this border, while DWMWA_EXTENDED_FRAME_BOUNDS does
    not.  The insets let a drag-time overlay follow the raw (non-lagging)
    position while still painting the invisible border with the color key.
    """
    raw = get_rect(hwnd)
    visible = get_visible_rect(hwnd)
    dw = max(0, (raw[2] - raw[0]) - (visible[2] - visible[0]))
    dh = max(0, (raw[3] - raw[1]) - (visible[3] - visible[1]))
    side = min(8, dw // 2)
    top = min(8, dh // 2)
    return (side, top, side, top)


def get_overlay_rect(hwnd: int, margin: int = 2,
                     raw: bool = False) -> tuple[int, int, int, int]:
    """Screen rect an overlay should cover for *hwnd*.

    The overlay follows DWM's *visible* bounds, not GetWindowRect.  The
    latter includes DWM's invisible resize/shadow border (up to 8px on
    classic windows such as Explorer and Notepad++); covering that border
    made a ring of desktop pixels get inverted and show as a bright/dark
    halo.  Only a small margin is added, and the extra strip is painted
    with the transparency key by the caller.  Cropped windows keep their
    exact crop bounds.  The result is clipped to the monitor work area.
    """
    # During a mouse drag callers pass raw=True to follow GetWindowRect:
    # DWM's visible bounds can lag behind the real position while dragging.
    visible = get_rect(hwnd) if raw else get_visible_rect(hwnd)
    crop = get_window_region_box(hwnd)
    if crop:
        r = (max(visible[0], crop[0]), max(visible[1], crop[1]),
             min(visible[2], crop[2]), min(visible[3], crop[3]))
    else:
        r = (visible[0] - margin, visible[1] - margin,
             visible[2] + margin, visible[3] + margin)
    l, t, rr, bb = get_work_area(hwnd)
    left, top = max(r[0], l), max(r[1], t)
    right, bottom = min(r[2], rr), min(r[3], bb)
    if right <= left or bottom <= top:
        return (left, top, left, top)  # zero area: callers hide the overlay
    return (left, top, right, bottom)


def get_window_region(hwnd: int):
    """Return a copy of the window's region handle, or None if it has none.

    The caller owns the returned HRGN; pass it to SetWindowRgn to restore it,
    which transfers ownership to the system.
    """
    if not IS_WINDOWS:
        return None
    try:
        probe = gdi32.CreateRectRgn(0, 0, 0, 0)
        if not probe:
            return None
        kind = user32.GetWindowRgn(hwnd, probe)
        if kind == 0:  # ERROR: no region (or failure)
            gdi32.DeleteObject(probe)
            return None
        return probe
    except Exception:
        return None


def set_window_region(hwnd: int, rect: tuple[int, int, int, int]) -> bool:
    """Clip a window to *rect* in window-relative coordinates.

    This is the lightweight, interactive "crop" approach: the window keeps
    its real HWND, so mouse/keyboard interaction still works, and everything
    outside the region is not drawn or hit-tested.
    """
    if not IS_WINDOWS:
        return False
    try:
        hrgn = gdi32.CreateRectRgn(int(rect[0]), int(rect[1]),
                                    int(rect[2]), int(rect[3]))
        if not hrgn:
            return False
        if user32.SetWindowRgn(hwnd, hrgn, 1):
            return True  # system owns hrgn now
        gdi32.DeleteObject(hrgn)
    except Exception:
        pass
    return False


def set_window_region_polygon(hwnd: int,
                              points: list[tuple[int, int]]) -> bool:
    """Clip a window to a freehand polygon in window-relative coordinates.

    The window keeps its real HWND, so mouse interaction inside the drawn
    shape works exactly like the rectangular crop.  WINDING is used so a
    self-overlapping lasso still produces a single predictable region.
    """
    if not IS_WINDOWS:
        return False
    try:
        pts = list(points)
        if len(pts) < 3:
            return False
        # Drop duplicate trailing points (common when the mouse is released
        # without moving); CreatePolygonRgn ignores them but the winding
        # calculation is cleaner without them.
        while len(pts) > 3 and pts[-1] == pts[0]:
            pts.pop()
        arr = (wintypes.POINT * len(pts))(
            *(wintypes.POINT(int(x), int(y)) for x, y in pts))
        hrgn = gdi32.CreatePolygonRgn(arr, len(pts), 1)  # 1 = WINDING
        if not hrgn:
            return False
        if user32.SetWindowRgn(hwnd, hrgn, 1):
            return True  # system owns hrgn now
        gdi32.DeleteObject(hrgn)
    except Exception:
        pass
    return False


def clear_window_region(hwnd: int) -> bool:
    """Remove a window region, restoring the full window."""
    if not IS_WINDOWS:
        return False
    try:
        return bool(user32.SetWindowRgn(hwnd, None, 1))
    except Exception:
        return False


def restore_window_region(hwnd: int, hrgn) -> bool:
    """Re-apply a saved HRGN; ownership transfers to the system."""
    if not IS_WINDOWS or not hrgn:
        return False
    try:
        return bool(user32.SetWindowRgn(hwnd, hrgn, 1))
    except Exception:
        return False


def get_window_region_box(hwnd: int) -> tuple[int, int, int, int] | None:
    """Screen bounds of a window's region (crop area), or None if no region."""
    if not IS_WINDOWS:
        return None
    try:
        probe = gdi32.CreateRectRgn(0, 0, 0, 0)
        if not probe:
            return None
        kind = user32.GetWindowRgn(hwnd, probe)
        if kind == 0:
            gdi32.DeleteObject(probe)
            return None
        box = wintypes.RECT()
        gdi32.GetRgnBox(probe, ctypes.byref(box))
        gdi32.DeleteObject(probe)
        l, t, _, _ = get_rect(hwnd)
        return (l + box.left, t + box.top, l + box.right, t + box.bottom)
    except Exception:
        return None


def has_window_region(hwnd: int) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        probe = gdi32.CreateRectRgn(0, 0, 0, 0)
        if not probe:
            return False
        kind = user32.GetWindowRgn(hwnd, probe)
        gdi32.DeleteObject(probe)
        return kind != 0
    except Exception:
        return False


def is_topmost(hwnd: int) -> bool:
    return bool(IS_WINDOWS and (get_exstyle(hwnd) & WS_EX_TOPMOST))


def is_maximized(hwnd: int) -> bool:
    return bool(IS_WINDOWS and user32.IsZoomed(hwnd))


def get_work_area(hwnd: int = 0) -> tuple[int, int, int, int]:
    """Usable area (excluding taskbar) of the monitor hosting *hwnd*.

    Using the monitor of the target window instead of GetSystemMetrics keeps
    PiP on-screen on multi-monitor setups and avoids the taskbar.
    """
    if not IS_WINDOWS:
        return (0, 0, 1920, 1040)
    try:
        monitor = user32.MonitorFromWindow(hwnd or None, MONITOR_DEFAULTTONEAREST)
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            r = info.rcWork
            if r.right > r.left and r.bottom > r.top:
                return (r.left, r.top, r.right, r.bottom)
    except Exception:
        pass
    try:
        r = wintypes.RECT()
        if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(r), 0):
            return (r.left, r.top, r.right, r.bottom)
    except Exception:
        pass
    return (0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1) - 48)


def set_pos(hwnd: int, x: int | None = None, y: int | None = None,
            w: int | None = None, h: int | None = None, *, zorder: int | None = None,
            activate: bool = True) -> bool:
    if not IS_WINDOWS:
        return False
    flags = 0
    if x is None or y is None:
        flags |= SWP_NOMOVE
    if w is None or h is None:
        flags |= SWP_NOSIZE
    if not activate:
        flags |= SWP_NOACTIVATE
    if zorder is None:
        flags |= SWP_NOZORDER
        insert = 0
    else:
        insert = ctypes.c_void_p(zorder & 0xFFFFFFFF) if zorder > 0 else wintypes.HWND(zorder)
    ok = user32.SetWindowPos(hwnd, insert, x or 0, y or 0, w or 0, h or 0, flags)
    return bool(ok)


def get_style(hwnd: int) -> int:
    if not IS_WINDOWS:
        return 0
    return user32.GetWindowLongW(hwnd, GWL_STYLE) & 0xFFFFFFFF


def set_style(hwnd: int, style: int) -> bool:
    if not IS_WINDOWS:
        return False
    ctypes.set_last_error(0)
    result = user32.SetWindowLongW(hwnd, GWL_STYLE, style & 0xFFFFFFFF)
    return result != 0 or ctypes.get_last_error() == 0


def get_exstyle(hwnd: int) -> int:
    if not IS_WINDOWS:
        return 0
    return user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF


def set_exstyle(hwnd: int, style: int) -> bool:
    if not IS_WINDOWS:
        return False
    ctypes.set_last_error(0)
    result = user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style & 0xFFFFFFFF)
    return result != 0 or ctypes.get_last_error() == 0


def refresh_style(hwnd: int) -> bool:
    """Make a changed window style take effect immediately."""
    if not IS_WINDOWS:
        return False
    try:
        return bool(user32.SetWindowPos(
            hwnd, 0, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER |
            0x0020 | SWP_NOACTIVATE))  # SWP_FRAMECHANGED
    except Exception:
        return False


def set_topmost(hwnd: int, enabled: bool) -> bool:
    return set_pos(hwnd, zorder=HWND_TOPMOST if enabled else HWND_NOTOPMOST,
                   activate=False)


def place_below_target(overlay: int, target: int) -> bool:
    """Park *overlay* directly BELOW *target* in the Z order."""
    if not IS_WINDOWS or not overlay or not target:
        return False
    try:
        if is_topmost(target) != is_topmost(overlay):
            set_topmost(overlay, is_topmost(target))
        return bool(user32.SetWindowPos(
            overlay, target, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER))
    except Exception:
        return False


def follow_target_zorder(overlay: int, target: int) -> bool:
    """Park *overlay* directly above *target* in the Z order.

    Unlike a permanently topmost overlay, this lets any window in front of the
    target also cover the overlay.  Used by both dark and dim overlays so a
    window dragged over them is not darkened as well.
    """
    if not IS_WINDOWS or not overlay or not target:
        return False
    try:
        target_topmost = is_topmost(target)
        if target_topmost != is_topmost(overlay):
            set_topmost(overlay, target_topmost)
        above = user32.GetWindow(target, GW_HWNDPREV)
        if above == overlay:
            return True
        if not above or is_topmost(above) != target_topmost:
            insert = HWND_TOP
        else:
            insert = above
        return bool(user32.SetWindowPos(
            overlay, insert, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER))
    except Exception:
        return False


def set_opacity(hwnd: int, alpha: int) -> bool:
    """alpha: 0 (invisible) - 255 (opaque)."""
    if not IS_WINDOWS:
        return False
    ex = get_exstyle(hwnd)
    if not ex & WS_EX_LAYERED:
        set_exstyle(hwnd, ex | WS_EX_LAYERED)
    return bool(user32.SetLayeredWindowAttributes(
        hwnd, 0, max(0, min(255, int(alpha))), LWA_ALPHA))


def get_opacity(hwnd: int) -> int:
    """Current layered-window alpha (255 when the window is not layered)."""
    if not IS_WINDOWS:
        return 255
    try:
        alpha = wintypes.BYTE(255)
        flags = wintypes.DWORD()
        if user32.GetLayeredWindowAttributes(hwnd, None, ctypes.byref(alpha),
                                             ctypes.byref(flags)):
            if flags.value & LWA_ALPHA:
                # wintypes.BYTE is signed: 215 reads back as -41 without the mask.
                return int(alpha.value) & 0xFF
    except Exception:
        pass
    return 255


def is_click_through(hwnd: int) -> bool:
    """Read the window's actual WS_EX_TRANSPARENT bit (source of truth)."""
    return bool(IS_WINDOWS and (get_exstyle(hwnd) & WS_EX_TRANSPARENT))


def set_click_through(hwnd: int, enabled: bool) -> bool:
    """Make window transparent to mouse while keeping it visible."""
    if not IS_WINDOWS:
        return False
    ex = get_exstyle(hwnd)
    if enabled:
        ex |= WS_EX_LAYERED | WS_EX_TRANSPARENT
    else:
        ex &= ~WS_EX_TRANSPARENT
    ok = set_exstyle(hwnd, ex)
    # Force the shell/DWM to pick up the changed extended style immediately.
    try:
        user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, wintypes.UINT]
        user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER |
                            0x0004 | 0x0010)  # SWP_FRAMECHANGED | SWP_NOACTIVATE
    except Exception:
        pass
    return ok


def set_dark_titlebar(hwnd: int, enabled: bool) -> bool:
    """Enable Windows 10/11 dark mode for the title bar (not the client area)."""
    if not IS_WINDOWS:
        return False
    try:
        dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                                 ctypes.c_void_p, wintypes.DWORD]
        dwmapi.DwmSetWindowAttribute.restype = wintypes.LONG
        value = ctypes.c_int(1 if enabled else 0)
        # Try both the modern (20) and pre-1903 (19) attribute IDs.
        ok = dwmapi.DwmSetWindowAttribute(
            hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(value),
            ctypes.sizeof(value)) == 0
        if not ok:
            dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(value),
                                         ctypes.sizeof(value))
        # Nudge the window to repaint its non-client area so the change shows.
        # DWM only applies the dark mode when the title bar is repainted, and
        # for inactive windows it often needs an activation toggle as well.
        try:
            user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT,
                                                   wintypes.WPARAM, wintypes.LPARAM,
                                                   wintypes.UINT, wintypes.UINT,
                                                   ctypes.c_void_p]
            user32.SendMessageTimeoutW(hwnd, 0x031A, 0, 0, 0x0002, 200, None)  # WM_THEMECHANGED
            user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND,
                                            ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                            ctypes.c_int, wintypes.UINT]
            user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER |
                                0x0004 | 0x0010)  # SWP_FRAMECHANGED | SWP_NOACTIVATE
            # Invalidate + redraw the frame immediately (RDW_FRAME|RDW_INVALIDATE|
            # RDW_UPDATENOW|RDW_ERASENOW).
            user32.RedrawWindow.argtypes = [wintypes.HWND, ctypes.c_void_p,
                                            ctypes.c_void_p, wintypes.UINT]
            user32.RedrawWindow(hwnd, None, None, 0x0400 | 0x0001 | 0x0100 | 0x0200)
        except Exception:
            pass
        return ok
    except Exception:
        return False


def set_border_color(hwnd: int, colorref: int | None) -> bool:
    """colorref is 0x00BBGGRR; None resets to default."""
    if not IS_WINDOWS:
        return False
    value = ctypes.c_uint(colorref if colorref is not None else DWMWA_COLOR_DEFAULT)
    return dwmapi.DwmSetWindowAttribute(
        hwnd, DWMWA_BORDER_COLOR, ctypes.byref(value), ctypes.sizeof(value)) == 0


def acquire_single_instance() -> tuple[bool, object | None]:
    """Return (is_first, mutex_handle). Keep the handle for process lifetime."""
    if not IS_WINDOWS:
        return True, None
    try:
        name = SINGLE_INSTANCE_MUTEX
        if (os.environ.get("WINTOOL_TEST_HIDDEN") == "1"
                or os.environ.get("WINTOOL_TEST_OFFSCREEN") == "1"):
            name += "_Test"
        # Allows each packaged-exe test to use its own mutex, so a stale
        # elevated test process cannot make the next test "already running".
        name += os.environ.get("WINTOOL_TEST_MUTEX_SUFFIX", "")
        ctypes.set_last_error(0)
        handle = kernel32.CreateMutexW(None, True, name)
        if not handle:
            return True, None  # fail open if the OS refuses a mutex
        if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False, None
        return True, handle
    except Exception:
        return True, None


def find_window_by_title(title: str) -> int:
    if not IS_WINDOWS:
        return 0
    try:
        found = int(user32.FindWindowW(None, title) or 0)
        if found:
            return found
    except Exception:
        pass
    # Tk's Unicode title can be stored as an ANSI string on some builds, so
    # FindWindowW misses it.  Enumerate hidden top-level windows as a fallback.
    result = [0]

    def callback(hwnd, _):
        if get_title(hwnd) == title:
            result[0] = int(hwnd)
            return False
        return True

    try:
        user32.EnumWindows(WNDENUMPROC(callback), 0)
    except Exception:
        pass
    return result[0]


def show_window(hwnd: int, cmd: int = SW_SHOWNORMAL) -> bool:
    return bool(IS_WINDOWS and user32.ShowWindow(hwnd, cmd))


# RedrawWindow flags
RDW_INVALIDATE = 0x0001
RDW_ERASE = 0x0004
RDW_ALLCHILDREN = 0x0080
RDW_UPDATENOW = 0x0100


def redraw_window(hwnd: int) -> None:
    """Invalidate *hwnd* and every child, then repaint them immediately.

    Restoring a Tk toplevel from the taskbar can leave its client area
    unpainted (the desktop shows through) until something happens to
    invalidate it.  A synchronous RDW_UPDATENOW pass fixes that right away.
    """
    if not IS_WINDOWS or not hwnd:
        return
    try:
        user32.RedrawWindow(
            hwnd, None, None,
            RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN | RDW_UPDATENOW)
    except Exception:
        pass


def focus_window(hwnd: int) -> None:
    if not IS_WINDOWS:
        return
    if is_minimized(hwnd):
        show_window(hwnd, SW_RESTORE)
    user32.BringWindowToTop(hwnd)
    ok = bool(user32.SetForegroundWindow(hwnd))
    # Windows blocks SetForegroundWindow when the caller is not foreground.
    # Clicking a rotated preview must still focus the invisible original, so
    # fall back to the AttachThreadInput path used by the test focus restore.
    if not ok and get_foreground() != hwnd:
        restore_foreground(hwnd)


def get_foreground() -> int:
    return int(user32.GetForegroundWindow() or 0) if IS_WINDOWS else 0


def restore_foreground(hwnd: int) -> bool:
    """Put focus back on *hwnd* even when our test window just took it.

    AttachThreadInput bypasses Windows' foreground lock; without it a hidden
    Tk root can keep foreground focus for the whole test run.
    """
    if not IS_WINDOWS or not hwnd or not is_window(hwnd):
        return False
    try:
        current = kernel32.GetCurrentThreadId()
        pid = wintypes.DWORD()
        target = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not target or target == current:
            return False
        if not user32.AttachThreadInput(current, target, True):
            return False
        try:
            return bool(user32.SetForegroundWindow(hwnd))
        finally:
            user32.AttachThreadInput(current, target, False)
    except Exception:
        return False


def get_cursor_pos() -> tuple[int, int]:
    if not IS_WINDOWS:
        return (0, 0)
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return (p.x, p.y)


def set_cursor_pos(x: int, y: int) -> bool:
    return bool(IS_WINDOWS and user32.SetCursorPos(int(x), int(y)))


def get_async_key_state(vk: int) -> int:
    """Live key state; bit 0x8000 means currently down, bit 0x0001 means toggled."""
    return int(user32.GetAsyncKeyState(vk)) if IS_WINDOWS else 0


def window_from_point(x: int, y: int) -> int:
    if not IS_WINDOWS:
        return 0
    p = wintypes.POINT(x, y)
    return int(user32.WindowFromPoint(p))


GA_ROOT = 2


def get_root(hwnd: int) -> int:
    # WindowFromPoint returns 0 over the desktop / a crop-region edge.
    # GetAncestor(0, GA_ROOT) returns NULL, and int(None) used to crash the
    # whole crop-drag poll (which swallowed the exception and killed the drag).
    if not hwnd or not IS_WINDOWS:
        return hwnd or 0
    return int(user32.GetAncestor(hwnd, GA_ROOT) or 0)


def enumerate_windows() -> list[WindowInfo]:
    result: list[WindowInfo] = []

    def callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        title = get_title(hwnd)
        cls = get_class_name(hwnd)
        if not title or cls in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return True
        r = get_rect(hwnd)
        result.append(WindowInfo(int(hwnd), title, cls, get_pid(hwnd), r))
        return True

    if IS_WINDOWS:
        user32.EnumWindows(WNDENUMPROC(callback), 0)
    return result


def register_hotkey(hwnd: int, hotkey_id: int, modifiers: int, vk: int) -> bool:
    return bool(IS_WINDOWS and user32.RegisterHotKey(hwnd, hotkey_id, modifiers, vk))


def unregister_hotkey(hwnd: int, hotkey_id: int) -> bool:
    return bool(IS_WINDOWS and user32.UnregisterHotKey(hwnd, hotkey_id))


def move_window(hwnd: int, x: int, y: int, w: int, h: int) -> bool:
    return bool(IS_WINDOWS and user32.MoveWindow(hwnd, x, y, w, h, True))


# ------------------------------------------------ integrity / elevation check ---
class _SID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]


def _setup_token_apis():
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                          ctypes.POINTER(wintypes.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                             ctypes.c_void_p, wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD)]
    advapi32.GetTokenInformation.restype = wintypes.BOOL
    advapi32.GetSidSubAuthorityCount.argtypes = [ctypes.c_void_p]
    advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
    advapi32.GetSidSubAuthority.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    advapi32.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)


if IS_WINDOWS:
    _setup_token_apis()


def is_admin() -> bool:
    """True when the current process runs with elevated (high integrity) rights."""
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def get_integrity_level(pid: int) -> int | None:
    """Return the mandatory integrity RID of a process, or None if unavailable.

    Values of interest: MEDIUM_RID (0x2000) = normal user, HIGH_RID (0x3000) =
    elevated administrator, SYSTEM (0x4000). A process we cannot open is
    typically more privileged than us.
    """
    if not IS_WINDOWS or not pid:
        return None
    hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not hproc:
        return None
    htoken = wintypes.HANDLE()
    try:
        if not advapi32.OpenProcessToken(hproc, TOKEN_QUERY, ctypes.byref(htoken)):
            return None
        # First call obtains the required buffer size.
        size = wintypes.DWORD(0)
        advapi32.GetTokenInformation(htoken, TokenIntegrityLevel, None, 0,
                                     ctypes.byref(size))
        if not size.value:
            return None
        buf = ctypes.create_string_buffer(size.value)
        if not advapi32.GetTokenInformation(htoken, TokenIntegrityLevel, buf,
                                            size.value, ctypes.byref(size)):
            return None
        sid_attr = ctypes.cast(buf, ctypes.POINTER(_SID_AND_ATTRIBUTES)).contents
        count_ptr = advapi32.GetSidSubAuthorityCount(sid_attr.Sid)
        if not count_ptr:
            return None
        count = count_ptr.contents.value
        if count < 1:
            return None
        rid_ptr = advapi32.GetSidSubAuthority(sid_attr.Sid, count - 1)
        return int(rid_ptr.contents.value) if rid_ptr else None
    except Exception:
        return None
    finally:
        if htoken:
            kernel32.CloseHandle(htoken)
        kernel32.CloseHandle(hproc)


# Window classes that draw their own title bar / background; DWM non-client
# effects (such as the dark title bar) have no visible effect on these windows.
_CUSTOM_TITLEBAR_CLASSES = (
    "Chrome_WidgetWin",     # Chrome / Edge / Electron (incl. WorkBuddy, VS Code, Discord)
    "MozillaWindowClass",   # Firefox
    "Qt5QWindowIcon", "Qt6QWindowIcon", "Qt515", "Qt5152",  # Qt apps (many games/tools)
    "SDL_app", "UnityContainerWndClass", "UnrealWindow",  # games
    "WArm", "SWindow",      # some custom engines
)


def has_custom_titlebar(hwnd: int) -> bool:
    if not IS_WINDOWS:
        return False
    cls = get_class_name(hwnd)
    return any(cls.startswith(prefix) for prefix in _CUSTOM_TITLEBAR_CLASSES)


def window_needs_admin(hwnd: int) -> bool:
    """True if the target window belongs to a higher-integrity process than us.

    UIPI blocks a lower-integrity process from manipulating a higher-integrity
    window, so such targets require WindowTool itself to be elevated.
    """
    if not IS_WINDOWS or not is_window(hwnd):
        return False
    my_level = get_integrity_level(os.getpid())
    target_pid = get_pid(hwnd)
    target_level = get_integrity_level(target_pid)
    if my_level is None:
        my_level = SECURITY_MANDATORY_MEDIUM_RID
    if target_level is None:
        # Cannot query -> likely a protected/higher-privilege process.
        return True
    return target_level > my_level


def run_as_admin() -> bool:
    """Relaunch the current executable elevated via the Shell 'runas' verb."""
    if not IS_WINDOWS:
        return False
    try:
        if getattr(sys, "frozen", False):
            exe = sys.executable
            params = " ".join(sys.argv[1:])
        else:
            exe = sys.executable
            script = os.path.abspath(sys.argv[0])
            params = f'"{script}" ' + " ".join(sys.argv[1:])
        rc = shell32.ShellExecuteW(None, "runas", exe, params, None, SW_SHOWNORMAL)
        return int(rc) > 32
    except Exception:
        return False
