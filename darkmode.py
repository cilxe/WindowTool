"""Full-window dark mode for MULTIPLE windows, inspired by WindowTop SET DARK.

The target window's on-screen pixels are captured with GDI, inverted with
SRCINVERT (white XOR src = 255 - src), and shown on a layered, click-through
window placed exactly on top.  Each target gets its own overlay host, so dark
mode can be active on several windows at once.

Flicker-free strategy: the overlay sets WDA_EXCLUDEFROMCAPTURE on itself, so
screen captures (BitBlt) skip the overlay and always see the real window
beneath it, while the user still sees the inverted overlay.  While the target
is visible the overlay is never hidden: capture -> invert -> UpdateLayeredWindow
in place.  (It is only hidden while the target itself is minimized/hidden.)
A full-frame downscaled signature skips repainting a truly static window, but
any local pixel change (a button click, menu, checkbox), rect change or Z order
change forces a repaint so the overlay is never stale and follows drags.

The overlay is NOT permanently topmost.  It tracks the target's topmost state
and sits immediately above the target in the Z order, so a different window
dragged over the target covers the overlay instead of being darkened too.
DWM extended frame bounds are used instead of GetWindowRect so the overlay
matches the visible window edges instead of covering DWM's invisible borders.

All APIs are documented Win32; no injection, no hooks.

Usage from the Tk main loop: call sync() on a timer (~30 ms) while active.
"""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

import winapi as w

IS_WINDOWS = w.IS_WINDOWS

WS_POPUP = 0x80000000
WS_CLIPCHILDREN = 0x08000000
SW_HIDE = 0
SW_SHOWNOACTIVATE = 5
AC_SRC_OVER = 0
AC_SRC_ALPHA = 0x01
ULW_ALPHA = 0x00000002
LWA_COLORKEY = 0x00000001
PATCOPY = 0x00F00021
COLORKEY = 0x00FF00FF  # bright magenta, unlikely in a window
WHITENESS = 0x00FF0062
SRCINVERT = 0x00660046
SRCCOPY = 0x00CC0020
DSTINVERT = 0x00550009
DIB_RGB_COLORS = 0
CAPTUREBLT = 0x40000000
SWP_NOACTIVATE = 0x0010
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOOWNERZORDER = 0x0200
HWND_TOP = 0
GW_HWNDPREV = 3
WDA_EXCLUDEFROMCAPTURE = 0x00000011
EVENT_OBJECT_LOCATIONCHANGE = 0x800B
EVENT_SYSTEM_MOVESIZESTART = 0x0003
EVENT_SYSTEM_MOVESIZEEND = 0x0004
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002
OBJID_WINDOW = 0
HOST_CLASS = "WindowToolDarkHost"
WM_ERASEBKGND = 0x0014
WM_PAINT = 0x000F

LRESULT = ctypes.c_ssize_t


if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT,
                                 wintypes.WPARAM, wintypes.LPARAM)
    WINEVENTPROC = ctypes.WINFUNCTYPE(
        None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
        wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT), ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON), ("hCursor", ctypes.c_void_p),
            ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON),
        ]

    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [
            ("BlendOp", ctypes.c_byte), ("BlendFlags", ctypes.c_byte),
            ("SourceConstantAlpha", ctypes.c_byte), ("AlphaFormat", ctypes.c_byte),
        ]

    class PAINTSTRUCT(ctypes.Structure):
        _fields_ = [
            ("hdc", wintypes.HDC), ("fErase", wintypes.BOOL),
            ("rcPaint", wintypes.RECT), ("fRestore", wintypes.BOOL),
            ("fIncUpdate", wintypes.BOOL),
            ("rgbReserved", ctypes.c_byte * 32),
        ]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD),
        ]

    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR,
                                       wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                       wintypes.HINSTANCE, wintypes.LPVOID]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT,
                                      wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    wintypes.UINT]
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.UpdateLayeredWindow.argtypes = [
        wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT),
        ctypes.POINTER(wintypes.SIZE), wintypes.HDC, ctypes.POINTER(wintypes.POINT),
        wintypes.DWORD, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
    user32.SetLayeredWindowAttributes.argtypes = [
        wintypes.HWND, wintypes.COLORREF, ctypes.c_byte, wintypes.DWORD]
    user32.BeginPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
    user32.BeginPaint.restype = wintypes.HDC
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.EndPaint.argtypes = [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]
    user32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
    gdi32.CreateSolidBrush.argtypes = [wintypes.COLORREF]
    gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
    gdi32.PatBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, wintypes.HDC,
                             ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.GetPixel.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.GetPixel.restype = wintypes.COLORREF
    gdi32.StretchBlt.argtypes = [
        wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.DWORD]
    gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC, ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.GetDIBits.argtypes = [
        wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
        ctypes.c_void_p, ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
    user32.SetWinEventHook.argtypes = [
        wintypes.UINT, wintypes.UINT, wintypes.HINSTANCE, WINEVENTPROC,
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
    user32.SetWinEventHook.restype = wintypes.HANDLE
    user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]


# host HWND -> owning target, so the shared WndProc can paint on WM_PAINT.
_hosts: dict[int, "_DarkTarget"] = {}


@WNDPROC
def _host_wndproc(hwnd, msg, wp, lp):
    if msg == WM_ERASEBKGND:
        return 1
    if msg == WM_PAINT:
        target = _hosts.get(int(hwnd or 0))
        ps = PAINTSTRUCT()
        hdc = user32.BeginPaint(hwnd, ctypes.byref(ps))
        if hdc:
            # SetWindowPos can resize the layered host before the new capture
            # is painted.  Clear the whole client area with the color key
            # first, otherwise the freshly exposed strip shows up as black.
            rc = wintypes.RECT()
            user32.GetClientRect(hwnd, ctypes.byref(rc))
            cw, ch = max(0, rc.right), max(0, rc.bottom)
            if target and target._brush and cw and ch:
                old = gdi32.SelectObject(hdc, target._brush)
                gdi32.PatBlt(hdc, 0, 0, cw, ch, PATCOPY)
                gdi32.SelectObject(hdc, old)
            if target and target._dc and target._w and target._h:
                gdi32.BitBlt(hdc, 0, 0, target._w, target._h,
                             target._dc, 0, 0, SRCCOPY)
            user32.EndPaint(hwnd, ctypes.byref(ps))
        return 0
    return user32.DefWindowProcW(hwnd, msg, wp, lp)


class _DarkTarget:
    """One inverted overlay host attached to one target HWND."""

    def __init__(self, manager: "DarkModeOverlay", hwnd: int):
        self.manager = manager
        self.hwnd = hwnd
        self.host = 0
        self.affinity_ok = False
        self._dc = 0
        self._bmp = 0
        self._old_bmp = 0
        # Scratch DC holds one successful capture.  It is only copied into
        # the display DC on success, so a failed BitBlt can never publish a
        # WHITENESS-filled (all-black after inversion) frame.
        self._cap_dc = 0
        self._cap_bmp = 0
        self._cap_old = 0
        self._capture_failures = 0
        self._dragging = False
        # MOVESIZESTART/END are not guaranteed to pair: maximizing, snapping or
        # fullscreen often sends START but no END, which used to leave us stuck
        # in "drag mode" forever -> the dark picture froze until a click.
        self._drag_started = 0.0
        # Keep using raw GetWindowRect for a couple of frames after MOVEEND;
        # DWM's visible bounds lag briefly and used to make the overlay drop
        # out until the next timer tick caught up.
        self._drag_end_ticks = 0
        # MOVEEND can fire while the window is still moving - notably when it
        # is dragged across the screen edge and back.  Relying on the
        # START/END pair alone then drops us out of drag mode mid-drag and the
        # overlay follows DWM's lagging visible bounds instead of the window.
        # Track the last actual location event as well.
        self._last_move_time = 0.0
        # Nine interior sample pixels of the last published inverted frame.
        # Used to detect a screen capture that sampled our own overlay.
        self._last_pub_samples: bytes | None = None
        self._brush = 0
        self._old_brush = 0
        self._w = 0
        self._h = 0
        self._last_rect = (0, 0, 0, 0)
        self._last_sig: bytes | None = None
        # Downscaled full-frame signature: catches small local UI changes
        # (button state, checkbox, menu) that fixed sample points miss.
        self._sig_w, self._sig_h = 256, 144
        self._sig_dc = 0
        self._sig_bmp = 0
        self._sig_bmi = None
        self._sig_buf = (ctypes.c_byte * (self._sig_w * self._sig_h * 4))()
        self._nudge_ticks = 0
        self._repaint_ticks = 0
        self._applies = 0
        self._hidden = False
        self._host_topmost = False
        self._last_above = None
        # While the window is rotated, the inverted pixels are drawn into the
        # rotated preview itself.  The screen overlay must be hidden but the
        # dark state stays active so it resumes when rotation returns to 0.
        self.suspended = False

    def set_suspended(self, suspended: bool) -> None:
        suspended = bool(suspended)
        if self.suspended == suspended:
            return
        self.suspended = suspended
        if suspended:
            self._hide_overlay()
            return
        # Force a fresh capture + repaint on the first sync after resuming.
        self._last_sig = None
        self._last_pub_samples = None
        self._capture_failures = 0
        self._repaint_ticks = 0

    # ---------- lifecycle ----------
    def _ensure_runtime(self) -> bool:
        try:
            hinst = kernel32.GetModuleHandleW(None)
            if not self.manager._registered:
                cls = WNDCLASSEXW()
                cls.cbSize = ctypes.sizeof(WNDCLASSEXW)
                cls.lpfnWndProc = _host_wndproc
                cls.hInstance = hinst
                cls.lpszClassName = HOST_CLASS
                user32.RegisterClassExW(ctypes.byref(cls))
                self.manager._registered = True

            # Create WITHOUT WS_EX_LAYERED: Windows refuses to set display
            # affinity on a layered window (ERROR_NOT_ENOUGH_MEMORY).  Set
            # affinity first, then add WS_EX_LAYERED back (affinity is kept).
            ex = w.WS_EX_TRANSPARENT | w.WS_EX_TOOLWINDOW | w.WS_EX_NOACTIVATE
            # Create the placeholder OFF-SCREEN.  It stays hidden until the
            # first capture, but even if Windows maps it for an instant it
            # cannot flash a 1x1 rectangle at (0,0).
            host = user32.CreateWindowExW(
                ex, HOST_CLASS, "WindowTool Dark",
                WS_POPUP | WS_CLIPCHILDREN, -32000, -32000, 1, 1,
                None, None, hinst, None)
            if not host:
                return False
            self.host = int(host)
            try:
                self.affinity_ok = bool(user32.SetWindowDisplayAffinity(
                    self.host, WDA_EXCLUDEFROMCAPTURE))
            except Exception:
                self.affinity_ok = False
            w.set_exstyle(self.host, w.get_exstyle(self.host) | w.WS_EX_LAYERED)
            # Color-key transparency: pixels painted with COLORKEY are fully
            # transparent without a per-pixel alpha channel.  This is far
            # cheaper than rewriting alpha on every frame.
            user32.SetLayeredWindowAttributes(
                self.host, COLORKEY, 0, LWA_COLORKEY)
            _hosts[self.host] = self
            self._brush = gdi32.CreateSolidBrush(COLORKEY)
            self._dc = gdi32.CreateCompatibleDC(0)
            self._cap_dc = gdi32.CreateCompatibleDC(0)

            # Small DIB section used only for change detection.  Stretching
            # the full capture into it lets us compare the whole frame
            # cheaply, so a click on any tiny control is never missed.
            self._sig_dc = gdi32.CreateCompatibleDC(0)
            self._sig_bmi = BITMAPINFOHEADER()
            self._sig_bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            self._sig_bmi.biWidth = self._sig_w
            self._sig_bmi.biHeight = self._sig_h
            self._sig_bmi.biPlanes = 1
            self._sig_bmi.biBitCount = 32
            self._sig_bmi.biCompression = 0
            bits = ctypes.c_void_p()
            screen = user32.GetDC(0)
            self._sig_bmp = gdi32.CreateDIBSection(
                screen, ctypes.byref(self._sig_bmi), DIB_RGB_COLORS,
                ctypes.byref(bits), None, 0)
            user32.ReleaseDC(0, screen)
            if self._sig_bmp:
                gdi32.SelectObject(self._sig_dc, self._sig_bmp)

            # Keep the 1x1 placeholder hidden until the first successful
            # capture positions it; otherwise a tiny "WindowTool Dark"
            # rectangle flashes at (0,0) when dark mode is enabled.
            user32.ShowWindow(self.host, SW_HIDE)
            self._hidden = True
            return True
        except Exception:
            return False

    def stop(self) -> None:
        if self._cap_dc and self._cap_old:
            gdi32.SelectObject(self._cap_dc, self._cap_old)
            self._cap_old = 0
        if self._cap_bmp:
            gdi32.DeleteObject(self._cap_bmp)
            self._cap_bmp = 0
        if self._cap_dc:
            gdi32.DeleteDC(self._cap_dc)
            self._cap_dc = 0
        if self._dc and self._old_bmp:
            gdi32.SelectObject(self._dc, self._old_bmp)
            self._old_bmp = 0
        if self._old_brush and self._dc:
            gdi32.SelectObject(self._dc, self._old_brush)
            self._old_brush = 0
        if self._brush:
            gdi32.DeleteObject(self._brush)
            self._brush = 0
        if self._bmp:
            gdi32.DeleteObject(self._bmp)
            self._bmp = 0
        if self._dc:
            gdi32.DeleteDC(self._dc)
            self._dc = 0
        if self._sig_bmp:
            gdi32.DeleteObject(self._sig_bmp)
            self._sig_bmp = 0
        if self._sig_dc:
            gdi32.DeleteDC(self._sig_dc)
            self._sig_dc = 0
        self._sig_bmi = None
        if self.host:
            _hosts.pop(self.host, None)
        if self.host and w.is_window(self.host):
            user32.DestroyWindow(self.host)
        self.host = 0
        self._w = self._h = 0
        self._last_sig = None
        self._nudge_ticks = 0
        self._repaint_ticks = 0
        self._applies = 0
        self._hidden = False
        self._host_topmost = False
        self._last_above = None
        self._dragging = False
        self._drag_started = 0.0
        self._drag_end_ticks = 0
        self._capture_failures = 0
        self._last_pub_samples = None

    # ---------- operations ----------
    def _follow_target_zorder(self) -> None:
        """Keep the overlay immediately above the target, not above everything."""
        if self.host and self.hwnd:
            w.follow_target_zorder(self.host, self.hwnd)

    def _hide_overlay(self) -> None:
        if not self._hidden and self.host and w.is_window(self.host):
            user32.ShowWindow(self.host, SW_HIDE)
            self._hidden = True

    def _show_overlay(self) -> None:
        if self._hidden and self.host and w.is_window(self.host):
            user32.ShowWindow(self.host, SW_SHOWNOACTIVATE)
            self._hidden = False

    # A short tail after the last location event still counts as movement.
    # MOVEEND is not reliable when a window crosses the screen edge: it can
    # arrive while the user is still dragging it back, and without this tail
    # every remaining LOCATIONCHANGE triggers a full BitBlt while DWM's
    # extended frame bounds lag behind the real window.
    MOVE_GRACE = 0.15

    def is_moving(self) -> bool:
        """True for the whole drag, even if MOVEEND fired prematurely."""
        if self._dragging:
            return True
        return (self._last_move_time > 0 and
                (time.monotonic() - self._last_move_time) < self.MOVE_GRACE)

    def _move_only(self) -> bool:
        """Follow a dragged target WITHOUT capturing/inverting a new frame.

        A real mouse drag fires LOCATIONCHANGE at a very high rate.  Doing a
        full screen BitBlt + signature on every event was blocking the Tk
        thread, so the overlay stopped following and reappeared only after the
        drag ended.  The window content does not change while it is dragged;
        only the host position and Z order need updating.
        """
        if self.suspended:
            self._hide_overlay()
            return True
        if not self.host or not self.affinity_ok or not w.is_window(self.hwnd):
            return False
        # If a stuck drag (maximize / snap with no END) outlives 2 s, fall
        # back to a full capture even when called directly.
        if self._drag_started > 0 and (time.monotonic() - self._drag_started) > 2.0:
            self._dragging = False
            self._drag_started = 0.0
            self._drag_end_ticks = 2
            return self.sync(force=True)
        if w.is_minimized(self.hwnd) or not w.is_visible(self.hwnd):
            self._hide_overlay()
            return True
        r = w.get_overlay_rect(self.hwnd, margin=2, raw=True)
        if r[2] <= r[0] or r[3] <= r[1]:
            self._hide_overlay()
            return True
        ww, hh = r[2] - r[0], r[3] - r[1]
        # Drain the raw follow-up counter here too.  The movement tail keeps
        # raw positioning alive via is_moving(), but the counter must not stay
        # stuck at 2 when every post-MOVEEND event takes the light path.
        if self._drag_end_ticks:
            self._drag_end_ticks -= 1
        # A resize needs a new capture; resizes are far rarer than plain moves
        # and the MOVEEND sync will restore the exact final content.
        if (ww, hh) != (self._w, self._h):
            return self.sync(force=True)
        w.set_pos(self.host, r[0], r[1], ww, hh, activate=False)
        self._follow_target_zorder()
        if user32.GetWindow(self.hwnd, GW_HWNDPREV) != self.host:
            self._follow_target_zorder()
        # Do not resurrect a frame that was hidden after capture failures.
        if not self._capture_failures:
            self._show_overlay()
        return True

    def _size_bitmap(self, ww: int, hh: int) -> None:
        if ww == self._w and hh == self._h and self._bmp:
            return
        if self._old_bmp:
            gdi32.SelectObject(self._dc, self._old_bmp)
        if self._cap_old:
            gdi32.SelectObject(self._cap_dc, self._cap_old)
            self._cap_old = 0
        if self._bmp:
            gdi32.DeleteObject(self._bmp)
        if self._cap_bmp:
            gdi32.DeleteObject(self._cap_bmp)
        screen = user32.GetDC(0)
        self._bmp = gdi32.CreateCompatibleBitmap(screen, ww, hh)
        self._cap_bmp = gdi32.CreateCompatibleBitmap(screen, ww, hh)
        user32.ReleaseDC(0, screen)
        self._old_bmp = gdi32.SelectObject(self._dc, self._bmp)
        self._cap_old = gdi32.SelectObject(self._cap_dc, self._cap_bmp)
        self._w, self._h = ww, hh

    def _apply_colorkey(self, overlay_rect: tuple[int, int, int, int]) -> None:
        """Paint the margin outside the real window with the transparency key.

        Four PatBlt rectangles are enough - no per-pixel work, so dragging and
        cancelling stay responsive even on a large window.
        """
        if not self._brush:
            return
        # Use DWM's visible bounds: GetWindowRect includes the invisible
        # resize/shadow frame, and treating that as window content was what
        # produced a halo of inverted desktop pixels around Explorer /
        # Notepad++.  While dragging we still follow the raw position, but
        # apply the measured DWM insets so the invisible frame stays colorkey.
        if self._dragging:
            raw = w.get_rect(self.hwnd)
            il, it, ir, ib = w.get_visible_insets(self.hwnd)
            full = (raw[0] + il, raw[1] + it,
                    raw[2] - ir, raw[3] - ib)
            if full[2] <= full[0] or full[3] <= full[1]:
                full = w.get_visible_rect(self.hwnd)
        else:
            full = w.get_visible_rect(self.hwnd)
        ml = max(0, max(full[0], overlay_rect[0]) - overlay_rect[0])
        mt = max(0, max(full[1], overlay_rect[1]) - overlay_rect[1])
        mr = min(self._w, min(full[2], overlay_rect[2]) - overlay_rect[0])
        mb = min(self._h, min(full[3], overlay_rect[3]) - overlay_rect[1])
        old = gdi32.SelectObject(self._dc, self._brush)
        self._old_brush = old
        ww, hh = self._w, self._h
        if mt:
            gdi32.PatBlt(self._dc, 0, 0, ww, mt, PATCOPY)
        if mb < hh:
            gdi32.PatBlt(self._dc, 0, mb, ww, hh - mb, PATCOPY)
        if ml:
            gdi32.PatBlt(self._dc, 0, mt, ml, max(0, mb - mt), PATCOPY)
        if mr < ww:
            gdi32.PatBlt(self._dc, mr, mt, ww - mr, max(0, mb - mt), PATCOPY)
        gdi32.SelectObject(self._dc, old)
        self._old_brush = 0

    def _sample_pixels(self, dc: int, ww: int, hh: int) -> bytes:
        """Nine interior RGB samples, used to detect self-capture."""
        out = bytearray()
        for fy in (0.25, 0.5, 0.75):
            for fx in (0.25, 0.5, 0.75):
                px = gdi32.GetPixel(dc, int(ww * fx), int(hh * fy)) & 0xFFFFFF
                out += bytes((px & 0xFF, (px >> 8) & 0xFF, (px >> 16) & 0xFF))
        return bytes(out)

    @staticmethod
    def _samples_match(a: bytes | None, b: bytes) -> bool:
        """True when the two sample sets are visually identical."""
        if a is None or len(a) != len(b):
            return False
        return all(abs(x - y) <= 12 for x, y in zip(a, b))

    def _signature(self, ww: int, hh: int) -> bytes:
        """Full-frame signature via a small downscaled DIB section.

        Fixed sample points used to miss local changes (clicking a button,
        ticking a checkbox, opening a menu), leaving a stale inverted image
        until the window moved.  StretchBlt + GetDIBits compares the whole
        frame at 256x144, enough to catch a 1px caret without a costly
        full-resolution hash.
        """
        if not IS_WINDOWS or not self._dc or not self._sig_dc or not self._sig_bmp:
            return b""
        if not gdi32.StretchBlt(
                self._sig_dc, 0, 0, self._sig_w, self._sig_h,
                self._dc, 0, 0, ww, hh, SRCCOPY):
            return b""
        self._sig_bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        self._sig_bmi.biHeight = self._sig_h
        ctypes.memset(self._sig_buf, 0, ctypes.sizeof(self._sig_buf))
        got = gdi32.GetDIBits(
            self._sig_dc, self._sig_bmp, 0, self._sig_h,
            self._sig_buf, ctypes.byref(self._sig_bmi), DIB_RGB_COLORS)
        return bytes(self._sig_buf) if got else b""

    def sync(self, force: bool = False) -> bool:
        """Refresh this inverted copy in place."""
        if self.suspended:
            self._hide_overlay()
            return True
        if not self.host or not self.affinity_ok:
            return False
        if not w.is_window(self.hwnd):
            return False

        if w.is_minimized(self.hwnd) or not w.is_visible(self.hwnd):
            self._hide_overlay()
            return True

        # A stuck drag state (maximize / snap / fullscreen send START but no
        # END) must not freeze the frame forever.  Expire it after 2 s, and
        # force a fresh capture so the enlarged window is actually inverted.
        if self._dragging:
            stuck = self._drag_started > 0 and (time.monotonic() - self._drag_started) > 2.0
            if stuck:
                self._dragging = False
                self._drag_started = 0.0
                self._drag_end_ticks = 2
                force = True
        # While a real mouse drag is active, move the existing inverted image
        # instead of re-capturing on every LOCATIONCHANGE event.  A size change
        # (maximize/restore during the drag) always needs a fresh capture.
        if self.is_moving() and not force:
            r = w.get_overlay_rect(self.hwnd, margin=2, raw=True)
            if (r[2] - r[0], r[3] - r[1]) != (self._w, self._h):
                return self.sync(force=True)
            return self._move_only()

        # DWM may stop painting a window completely covered by our overlay.
        # Periodically mark it dirty (asynchronously - never RDW_UPDATENOW)
        # so a click's effect still reaches the screen and our capture.
        self._nudge_ticks = (self._nudge_ticks + 1) % 4
        if self._nudge_ticks == 0:
            w.force_redraw(self.hwnd)

        above_before = user32.GetWindow(self.hwnd, GW_HWNDPREV)
        z_bad = above_before != self.host
        if z_bad:
            self._follow_target_zorder()
            self._last_above = above_before
            z_changed = True
        else:
            z_changed = above_before != self._last_above
            self._last_above = above_before

        # A two-pixel expansion covers DWM's light frame that shows around a
        # dragged window.  While dragging, use GetWindowRect: DWM's frame
        # bounds can lag behind the real position during a fast shake.
        # Cropped targets keep their exact crop bounds; the helper clips to
        # the monitor work area.
        use_raw = self.is_moving() or self._drag_end_ticks > 0
        r = w.get_overlay_rect(self.hwnd, margin=2, raw=use_raw)
        if self._drag_end_ticks:
            self._drag_end_ticks -= 1
        if r[2] <= r[0] or r[3] <= r[1]:
            self._hide_overlay()
            return True
        ww, hh = max(1, r[2] - r[0]), max(1, r[3] - r[1])
        resized = (ww, hh) != (self._w, self._h)
        self._size_bitmap(ww, hh)

        # Capture into the scratch DC first.  A failed BitBlt must never be
        # published: the old code filled the display DC with WHITENESS before
        # capturing, so one failed capture showed a pure black rectangle.
        # WDA_EXCLUDEFROMCAPTURE keeps our own overlay out of the capture.
        captured = False
        # Capture the raw screen first.  GDI screen capture on some Windows
        # builds still samples our own layered overlay despite
        # WDA_EXCLUDEFROMCAPTURE; we detect that below instead of blindly
        # inverting every frame (which caused black/white flicker).
        screen = user32.GetDC(0)
        if screen:
            captured = bool(gdi32.BitBlt(
                self._cap_dc, 0, 0, ww, hh, screen, r[0], r[1], SRCCOPY))
            if not captured:
                captured = bool(gdi32.BitBlt(
                    self._cap_dc, 0, 0, ww, hh, screen, r[0], r[1],
                    SRCCOPY | CAPTUREBLT))
            user32.ReleaseDC(0, screen)
        if not captured:
            self._capture_failures += 1
            # A resize replaced the display bitmap with a blank one, so any
            # WM_PAINT would show black.  Repeated failures would also leave
            # a stale dark image at an old position: hide until recovery.
            if resized or self._capture_failures >= 3:
                self._hide_overlay()
            return True
        self._capture_failures = 0
        samples = self._sample_pixels(self._cap_dc, ww, hh)
        # If the captured pixels are the same as the frame we published last
        # time, the screen is showing our own overlay: leave those pixels as
        # they are instead of inverting them back to bright.  This keeps the
        # window dark on every tick, with no alternating frames.
        if not self._samples_match(self._last_pub_samples, samples):
            gdi32.PatBlt(self._cap_dc, 0, 0, ww, hh, DSTINVERT)
        self._last_pub_samples = self._sample_pixels(self._cap_dc, ww, hh)

        # Show immediately after a successful capture, not only in the
        # repaint branch below.  Otherwise a hidden overlay stays hidden on
        # every "identical frame" early return and only comes back on the
        # ~450ms periodic repaint, producing a visible black/white flicker.
        self._show_overlay()

        gdi32.BitBlt(self._dc, 0, 0, ww, hh, self._cap_dc, 0, 0, SRCCOPY)
        self._apply_colorkey(r)

        sig = self._signature(ww, hh)
        rect_changed = r != self._last_rect
        # Detect a host that drifted away from the target (rapid drags and
        # z-order churn used to leave a dark picture in the old position).
        host_rect = w.get_rect(self.host)
        host_mismatch = host_rect != r
        # A text caret blinks without moving any window and can still be
        # missed by a downscaled signature.  Repaint roughly every 450ms so
        # the caret is never frozen in the inverted image.
        self._repaint_ticks = (self._repaint_ticks + 1) % 15
        periodic = self._repaint_ticks == 0
        identical = bool(sig) and sig == self._last_sig
        if (identical and not rect_changed and not z_changed
                and not host_mismatch and not force and not periodic):
            return True
        self._applies += 1
        self._last_sig = sig
        self._last_rect = r

        w.set_pos(self.host, r[0], r[1], ww, hh, activate=False)
        self._follow_target_zorder()
        if user32.GetWindow(self.hwnd, GW_HWNDPREV) != self.host:
            self._follow_target_zorder()
        user32.InvalidateRect(self.host, None, False)
        # Never force topmost: the overlay follows the target's Z order.
        return True


class DarkModeOverlay:
    """Manager for independent dark overlays - supports multiple windows."""

    def __init__(self):
        self.targets: dict[int, _DarkTarget] = {}
        self._registered = False
        self._keepalive = _host_wndproc
        self._hook = None
        self._move_hook = None
        self._winevent_proc = None
        self._syncing = False
        # hwnd -> force; a MOVEEND force always wins over queued move events.
        self._pending: dict[int, bool] = {}

    def _install_hook(self) -> None:
        """Track target moves so the overlay follows instantly while dragging."""
        if not IS_WINDOWS or self._hook:
            return
        try:
            self._winevent_proc = WINEVENTPROC(self._on_winevent)
            self._hook = user32.SetWinEventHook(
                EVENT_OBJECT_LOCATIONCHANGE, EVENT_OBJECT_LOCATIONCHANGE,
                None, self._winevent_proc, 0, 0,
                WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)
        except Exception:
            self._hook = None
        # SYSTEM_MOVESIZESTART/END bracket a real mouse drag.  During the drag
        # we follow GetWindowRect instead of DWM's lagging frame bounds.
        if self._hook:
            try:
                self._move_hook = user32.SetWinEventHook(
                    EVENT_SYSTEM_MOVESIZESTART, EVENT_SYSTEM_MOVESIZEEND,
                    None, self._winevent_proc, 0, 0,
                    WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)
            except Exception:
                self._move_hook = None

    def _unhook(self) -> None:
        if IS_WINDOWS:
            for hook in (self._move_hook, self._hook):
                if hook:
                    try:
                        user32.UnhookWinEvent(hook)
                    except Exception:
                        pass
        self._hook = None
        self._move_hook = None
        self._winevent_proc = None

    def _on_winevent(self, hook, event, hwnd, id_object, id_child, thread, evtime):
        # Called from Tk's message pump; update immediately so the overlay
        # does not visibly lag behind a dragged window (no 30ms wait).
        # NOTE: this callback runs inside a WinEvent dispatch; an uncaught
        # exception here can tear down the whole process.  Never let one out.
        try:
            self._handle_winevent(event, int(hwnd or 0), id_object)
        except Exception:
            pass

    def _handle_winevent(self, event: int, hwnd: int, id_object: int) -> None:
        if event in (EVENT_SYSTEM_MOVESIZESTART, EVENT_SYSTEM_MOVESIZEEND):
            root = w.get_root(hwnd) if hwnd else 0
            target = self.targets.get(root) or self.targets.get(hwnd)
            if target:
                starting = event == EVENT_SYSTEM_MOVESIZESTART
                target._dragging = starting
                target._drag_started = time.monotonic() if starting else 0.0
                if starting:
                    target._drag_end_ticks = 0
                    # Arm drag mode only; the existing image is moved by the
                    # location-change events below without any BitBlt.
                    self._queue_sync(target.hwnd, force=False)
                else:
                    # DWM's visible bounds lag briefly after MOVEEND, so keep
                    # raw positioning for a few frames while doing one final
                    # full capture.  Do NOT arm the movement tail here: END is
                    # the end of movement; if it was premature, the following
                    # LOCATIONCHANGE events re-arm the tail themselves.
                    target._drag_end_ticks = 2
                    self._queue_sync(target.hwnd, force=True)
            return
        if id_object != OBJID_WINDOW:
            return
        root = w.get_root(hwnd) if hwnd else 0
        target = self.targets.get(root) or self.targets.get(hwnd)
        if target is None:
            return
        # A child (scrollbar, thumb, popup) moved inside a dark window.
        # Any location event means the window is still moving, whether or not
        # MOVEEND has already been received.
        target._last_move_time = time.monotonic()
        self._queue_sync(target.hwnd, force=False)

    def _queue_sync(self, hwnd: int, force: bool = True) -> None:
        """Sync a target now, deferring reentrant WinEvent callbacks.

        During a drag, non-forced events only move the layered host.  This is
        what keeps rapid shaking from flooding the Tk thread with full-screen
        GDI captures and making the dark effect temporarily disappear.
        """
        if self._syncing:
            self._pending[hwnd] = self._pending.get(hwnd, False) or force
            return
        self._syncing = True
        try:
            target = self.targets.get(hwnd)
            if target and target.suspended:
                target._hide_overlay()
            elif target:
                if target.is_moving() and not force:
                    target._move_only()
                elif not target.sync(force=force):
                    target.stop()
                    self.targets.pop(hwnd, None)
        except Exception:
            pass
        finally:
            self._syncing = False
            pending = list(self._pending.items())
            self._pending.clear()
            for h, f in pending:
                t = self.targets.get(h)
                if not t:
                    continue
                if t.suspended:
                    t._hide_overlay()
                    continue
                try:
                    if t.is_moving() and not f:
                        t._move_only()
                    else:
                        t.sync(force=f)
                except Exception:
                    pass

    @property
    def available(self) -> bool:
        return bool(self.targets)

    def active_hwnds(self) -> list[int]:
        return list(self.targets)

    def is_active_for(self, hwnd: int) -> bool:
        return bool(hwnd and hwnd in self.targets)

    def toggle_for(self, hwnd: int, suspended: bool = False) -> bool:
        if not hwnd:
            return False
        if hwnd in self.targets:
            self.stop(hwnd)
            return False
        self._install_hook()
        target = _DarkTarget(self, hwnd)
        if not target._ensure_runtime() or not target.affinity_ok:
            target.stop()
            if not self.targets:
                self._unhook()
            return False
        self.targets[hwnd] = target
        # Enabling dark mode while the window is rotated: keep the state and
        # its resources, but let the rotated preview do all the drawing.
        if suspended:
            target.set_suspended(True)
            return True
        if not target.sync(force=True):
            self.stop(hwnd)
            return False
        return True

    def sync(self) -> None:
        for hwnd, target in list(self.targets.items()):
            if target.suspended:
                continue
            try:
                if not target.sync():
                    target.stop()
                    self.targets.pop(hwnd, None)
            except Exception:
                target.stop()
                self.targets.pop(hwnd, None)

    def stop(self, hwnd: int | None = None) -> None:
        if hwnd is None:
            for target in list(self.targets.values()):
                target.stop()
            self.targets.clear()
            self._pending.clear()
            self._unhook()
            return
        target = self.targets.pop(hwnd, None)
        if target:
            target.stop()
        self._pending.pop(hwnd, None)
        if not self.targets:
            self._unhook()
