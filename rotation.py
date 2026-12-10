"""Live window rotation for WindowTool.

Windows has no public API that rotates another process's window, so the
effect is built with documented Win32 APIs only:

* PrintWindow / GetWindowDC capture the target into a memory DC.
* A GDI world transform (SetWorldTransform + BitBlt) rotates the capture into
  a second memory DC.  No injection, no foreign memory patching.
* UpdateLayeredWindow presents the rotated bitmap on a transparent host that
  follows the target window's position and Z order.
* The original window is made fully transparent while rotated.  A low-level
  mouse hook rewrites the ORIGINAL mouse event coordinates from the preview
  back through the inverse rotation before Windows hit-tests it, so real
  down/up/drag/wheel/hover input reaches the invisible window underneath.
  (Injecting a second click from the host's WndProc did not work because the
  physical button was already down.)

Multiple windows can be rotated independently.  sync() is driven by the Tk
main loop from MainWindow, just like the dark/dim overlays.
"""
from __future__ import annotations

import ctypes
import math
import threading
import time
from ctypes import wintypes

import winapi as w

IS_WINDOWS = w.IS_WINDOWS

WS_POPUP = 0x80000000
WS_CLIPCHILDREN = 0x08000000
SW_HIDE = 0
SW_SHOWNOACTIVATE = 5
ULW_COLORKEY = 0x00000001
SRCCOPY = 0x00CC0020
PATCOPY = 0x00F00021
DIB_RGB_COLORS = 0
GM_ADVANCED = 2
COLORKEY = 0x00FF00FF  # bright magenta, unlikely to occur in a window
# GetWindowRgn return codes / CombineRgn flags used to mask freeform crops.
NULLREGION = 1
RGN_DIFF = 4
HOST_CLASS = "WindowToolRotateHost"

# Low-level mouse hook: redirect the REAL mouse event to the inverse-rotated
# coordinate BEFORE Windows hit-tests it.  Injecting a second click from the
# host's WndProc did not work because the physical button was already down.
WH_MOUSE_LL = 14
HC_ACTION = 0
WM_QUIT = 0x0012

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONDOWN = 0x0204
WM_RBUTTONUP = 0x0205
WM_RBUTTONDBLCLK = 0x0206
WM_MBUTTONDOWN = 0x0207
WM_MBUTTONUP = 0x0208
WM_MBUTTONDBLCLK = 0x0209
WM_MOUSEWHEEL = 0x020A
WM_MOUSEHWHEEL = 0x020E
_MOUSE_DOWN = (WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN,
               WM_LBUTTONDBLCLK, WM_RBUTTONDBLCLK, WM_MBUTTONDBLCLK)
# ChildWindowFromPointEx flags: skip anything that cannot receive input.
CWP_SKIPINVISIBLE = 0x0001
CWP_SKIPDISABLED = 0x0002
CWP_SKIPTRANSPARENT = 0x0004
CWP_SKIPFLAGS = CWP_SKIPINVISIBLE | CWP_SKIPDISABLED | CWP_SKIPTRANSPARENT
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT,
                                 wintypes.WPARAM, wintypes.LPARAM)
    HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int,
                                  wintypes.WPARAM, wintypes.LPARAM)

    class MSLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("pt", wintypes.POINT), ("mouseData", wintypes.DWORD),
            ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_void_p),
        ]

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT), ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON), ("hCursor", ctypes.c_void_p),
            ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON),
        ]

    class XFORM(ctypes.Structure):
        _fields_ = [("eM11", ctypes.c_float), ("eM12", ctypes.c_float),
                    ("eM21", ctypes.c_float), ("eM22", ctypes.c_float),
                    ("eDx", ctypes.c_float), ("eDy", ctypes.c_float)]

    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [
            ("BlendOp", ctypes.c_byte), ("BlendFlags", ctypes.c_byte),
            ("SourceConstantAlpha", ctypes.c_byte), ("AlphaFormat", ctypes.c_byte),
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

    # GDI+ color matrix lets us invert RGB while keeping alpha untouched, so
    # the rotated preview can display the same dark effect as darkmode.py
    # without a second screen-sampling overlay.
    class ColorMatrix(ctypes.Structure):
        _fields_ = [("m", ctypes.c_float * 25)]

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
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                    wintypes.WPARAM, wintypes.LPARAM]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, wintypes.UINT]
    user32.UpdateLayeredWindow.argtypes = [
        wintypes.HWND, wintypes.HDC, ctypes.POINTER(wintypes.POINT),
        ctypes.POINTER(wintypes.SIZE), wintypes.HDC, ctypes.POINTER(wintypes.POINT),
        wintypes.DWORD, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]
    user32.SetLayeredWindowAttributes.argtypes = [
        wintypes.HWND, wintypes.COLORREF, wintypes.BYTE, wintypes.DWORD]
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    user32.PrintWindow.restype = wintypes.BOOL
    user32.GetWindowDC.argtypes = [wintypes.HWND]
    user32.GetWindowDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC, ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.GetPixel.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.GetPixel.restype = wintypes.COLORREF
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.CreateSolidBrush.argtypes = [wintypes.COLORREF]
    gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
    gdi32.PatBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, wintypes.HDC,
                             ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.SetGraphicsMode.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.SetWorldTransform.argtypes = [wintypes.HDC, ctypes.POINTER(XFORM)]
    # Region API used to punch freeform-crop outside pixels transparent.
    gdi32.CreateRectRgn.argtypes = [ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int]
    gdi32.CreateRectRgn.restype = wintypes.HRGN
    gdi32.CombineRgn.argtypes = [wintypes.HRGN, wintypes.HRGN,
                                 wintypes.HRGN, ctypes.c_int]
    gdi32.CombineRgn.restype = ctypes.c_int
    gdi32.SelectClipRgn.argtypes = [wintypes.HDC, wintypes.HRGN]
    gdi32.SelectClipRgn.restype = ctypes.c_int
    user32.GetWindowRgn.argtypes = [wintypes.HWND, wintypes.HRGN]
    user32.GetWindowRgn.restype = ctypes.c_int
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    # ---- GDI+ (high quality anti-aliased rotation) ----
    gdiplus = ctypes.WinDLL("gdiplus.dll")

    class GdiplusStartupInput(ctypes.Structure):
        _fields_ = [
            ("GdiplusVersion", wintypes.UINT),
            ("DebugEventCallback", ctypes.c_void_p),
            ("SuppressBackgroundThread", wintypes.BOOL),
            ("SuppressExternalCodecs", wintypes.BOOL),
        ]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG), ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_void_p),
        ]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", MOUSEINPUT)]

    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    user32.SetWindowsHookExW.argtypes = [
        ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = wintypes.HANDLE
    user32.CallNextHookEx.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = LRESULT
    user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
    user32.PostThreadMessageW.argtypes = [
        wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    gdiplus.GdiplusStartup.argtypes = [
        ctypes.POINTER(ctypes.c_ssize_t), ctypes.POINTER(GdiplusStartupInput),
        ctypes.c_void_p]
    gdiplus.GdipCreateBitmapFromHBITMAP.argtypes = [
        wintypes.HBITMAP, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    gdiplus.GdipCreateBitmapFromScan0.argtypes = [
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    gdiplus.GdipCreateFromHDC.argtypes = [
        wintypes.HDC, ctypes.POINTER(ctypes.c_void_p)]
    gdiplus.GdipSetInterpolationMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
    gdiplus.GdipSetPixelOffsetMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
    gdiplus.GdipCreateMatrix.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    gdiplus.GdipTranslateMatrix.argtypes = [
        ctypes.c_void_p, ctypes.c_float, ctypes.c_float, ctypes.c_int]
    gdiplus.GdipRotateMatrix.argtypes = [
        ctypes.c_void_p, ctypes.c_float, ctypes.c_int]
    gdiplus.GdipSetWorldTransform.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    gdiplus.GdipTranslateWorldTransform.argtypes = [
        ctypes.c_void_p, ctypes.c_float, ctypes.c_float, ctypes.c_int]
    gdiplus.GdipRotateWorldTransform.argtypes = [
        ctypes.c_void_p, ctypes.c_float, ctypes.c_int]
    gdiplus.GdipDrawImageRectI.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int]
    # Draw only a sub-rectangle of the source image (used to drop DWM's
    # invisible resize border, which PrintWindow captures as black).
    gdiplus.GdipDrawImageRectRectI.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    gdiplus.GdipCreateImageAttributes.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    gdiplus.GdipCreateImageAttributes.restype = ctypes.c_int
    gdiplus.GdipSetImageAttributesColorMatrix.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
        ctypes.POINTER(ColorMatrix), ctypes.c_void_p, ctypes.c_int]
    gdiplus.GdipSetImageAttributesColorMatrix.restype = ctypes.c_int
    gdiplus.GdipDisposeImageAttributes.argtypes = [ctypes.c_void_p]
    gdiplus.GdipDisposeImageAttributes.restype = ctypes.c_int
    gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP,
                                wintypes.UINT, wintypes.UINT, wintypes.LPVOID,
                                ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT]
    gdi32.SetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP,
                                wintypes.UINT, wintypes.UINT, wintypes.LPVOID,
                                ctypes.POINTER(BITMAPINFOHEADER), wintypes.UINT]
    gdiplus.GdipDeleteMatrix.argtypes = [ctypes.c_void_p]
    gdiplus.GdipDeleteGraphics.argtypes = [ctypes.c_void_p]
    gdiplus.GdipDisposeImage.argtypes = [ctypes.c_void_p]
    gdiplus.GdiplusShutdown.argtypes = [ctypes.c_ssize_t]

    _gdiplus_token = ctypes.c_ssize_t(0)
    _gdiplus_ready = False

    def _init_gdiplus() -> bool:
        global _gdiplus_ready, _gdiplus_token
        if _gdiplus_ready:
            return True
        try:
            inp = GdiplusStartupInput(1, None, 0, 0)
            if gdiplus.GdiplusStartup(ctypes.byref(_gdiplus_token),
                                      ctypes.byref(inp), None) == 0:
                _gdiplus_ready = True
        except Exception:
            pass
        return _gdiplus_ready

    def _draw_rotated_gdiplus(src_bmp: int, dst_dc: int, src_x: int,
                              src_y: int, src_w: int, src_h: int,
                              ow: int, oh: int, angle: int,
                              invert: bool = False) -> bool:
        """Anti-aliased rotation of a source sub-rectangle.

        src_x/src_y/src_w/src_h select the painted area inside the capture.
        PrintWindow captures DWM's invisible resize border as solid black;
        drawing only the visible rectangle keeps that black fringe out.
        GDI BitBlt alone makes text jagged/blurry, hence GDI+ here.

        invert=True applies a color matrix that negates RGB but leaves alpha
        alone: this is the dark-mode image drawn into the rotated preview
        itself, so no second (unrotated) screen overlay is needed.
        """
        if not src_bmp or not _init_gdiplus():
            return False
        # Separate objects: a shared c_void_p would be overwritten by the
        # second out-parameter and the image pointer would become the HDC.
        bitmap = ctypes.c_void_p(0)
        graphics = ctypes.c_void_p(0)
        matrix = ctypes.c_void_p(0)
        attrs = ctypes.c_void_p(0)
        try:
            # Use the HBITMAP API, NOT raw Scan0 pixels: a DIB section is
            # stored bottom-up while GdipCreateBitmapFromScan0 reads the
            # buffer top-down, which silently vertically mirrors the result
            # before rotation.
            st = gdiplus.GdipCreateBitmapFromHBITMAP(
                wintypes.HBITMAP(src_bmp), None, ctypes.byref(bitmap))
            if st != 0 or not bitmap.value:
                return False
            st = gdiplus.GdipCreateFromHDC(
                wintypes.HDC(dst_dc), ctypes.byref(graphics))
            if st != 0:
                return False
            gdiplus.GdipSetInterpolationMode(graphics, 7)  # HighQualityBicubic
            gdiplus.GdipSetPixelOffsetMode(graphics, 4)    # HighQuality
            rad = math.radians(int(angle) % 360)
            c, s = math.cos(rad), math.sin(rad)
            if abs(c) < 1e-10:
                c = 0.0
            if abs(s) < 1e-10:
                s = 0.0
            # Rotate the source sub-rect about its own centre, then place
            # that centre at the destination centre.
            tx = ow / 2.0 - (src_w / 2.0) * c + (src_h / 2.0) * s
            ty = oh / 2.0 - (src_w / 2.0) * s - (src_h / 2.0) * c
            gdiplus.GdipRotateWorldTransform(
                graphics, float(angle % 360), 0)
            gdiplus.GdipTranslateWorldTransform(graphics, tx, ty, 1)
            image_attrs = None
            if invert:
                cm = ColorMatrix()
                # GDI+ uses a 5x5 row-major matrix with the offset in the
                # last column.  Negating only RGB keeps alpha = 255 opaque.
                values = (-1, 0, 0, 0, 0,
                          0, -1, 0, 0, 0,
                          0, 0, -1, 0, 0,
                          0, 0, 0, 1, 0,
                          1, 1, 1, 0, 1)
                for i, value in enumerate(values):
                    cm.m[i] = float(value)
                if (gdiplus.GdipCreateImageAttributes(
                        ctypes.byref(attrs)) == 0 and attrs.value
                        and gdiplus.GdipSetImageAttributesColorMatrix(
                            attrs, 0, 1, ctypes.byref(cm), None, 0) == 0):
                    image_attrs = attrs
            # UnitPixel = 2; no callback.  image_attrs is the GDI+ color
            # matrix when dark mode is active, otherwise None.
            return gdiplus.GdipDrawImageRectRectI(
                graphics, bitmap, 0, 0, src_w, src_h,
                src_x, src_y, src_w, src_h, 2,
                image_attrs, None, None) == 0
        except Exception:
            return False
        finally:
            for fn, obj in ((gdiplus.GdipDeleteMatrix, matrix),
                            (gdiplus.GdipDisposeImageAttributes, attrs),
                            (gdiplus.GdipDeleteGraphics, graphics),
                            (gdiplus.GdipDisposeImage, bitmap)):
                if obj.value:
                    try:
                        fn(obj)
                    except Exception:
                        pass

    MOUSEEVENTF_MOVE = 0x0001
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    MOUSEEVENTF_RIGHTDOWN = 0x0008
    MOUSEEVENTF_RIGHTUP = 0x0010
    MOUSEEVENTF_MIDDLEDOWN = 0x0020
    MOUSEEVENTF_MIDDLEUP = 0x0040
    MOUSEEVENTF_ABSOLUTE = 0x8000
    SM_XVIRTUALSCREEN = 76
    SM_YVIRTUALSCREEN = 77
    SM_CXVIRTUALSCREEN = 78
    SM_CYVIRTUALSCREEN = 79

    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.ChildWindowFromPointEx.argtypes = [
        wintypes.HWND, wintypes.POINT, wintypes.UINT]
    user32.ChildWindowFromPointEx.restype = wintypes.HWND

    def _absolute_mouse_point(x: int, y: int) -> tuple[int, int]:
        """Convert a screen point to SendInput's normalized absolute coords."""
        vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        vw = max(1, user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
        vh = max(1, user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
        nx = int(round((int(x) - vx) * 65535 / max(1, vw - 1)))
        ny = int(round((int(y) - vy) * 65535 / max(1, vh - 1)))
        return (max(0, min(65535, nx)), max(0, min(65535, ny)))

    def _send_real_click(x: int, y: int, button: str, down: bool,
                         restore_to: tuple[int, int] | None = None) -> None:
        """SendInput generates REAL mouse input that every app accepts.

        The cursor is moved with the SAME INPUT event as the button transition
        (MOUSEEVENTF_ABSOLUTE).  Moving it with SetCursorPos and restoring it
        before the injected event was hit-tested is what made rotated clicks
        land back on the preview and do nothing.  On WM_LBUTTONDOWN the cursor
        stays at the mapped target position; WM_LBUTTONUP sends the matching
        up event there and only then restores the visual cursor.
        """
        flags = {"left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
                 "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
                 "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP)}[button]
        inp = INPUT()
        inp.type = 0  # INPUT_MOUSE
        inp.dx, inp.dy = _absolute_mouse_point(x, y)
        inp.dwFlags = (MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE |
                       flags[0 if down else 1])
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
        # Keep the cursor at the mapped target point for the whole click so
        # drags and double clicks see consistent coordinates.  The caller
        # restores it on mouse-up (or via the stuck-input timeout).
        if not down and restore_to is not None:
            w.set_cursor_pos(*restore_to)


else:  # pragma: no cover
    def _draw_rotated_gdiplus(*_args):
        return False

    def _send_real_click(*_args):
        pass


# host HWND -> owning target, shared by the single WndProc.
_hosts: dict[int, "_RotationTarget"] = {}


if IS_WINDOWS:
    @WNDPROC
    def _host_wndproc(hwnd, msg, wp, lp):
        target = _hosts.get(int(hwnd or 0))
        if target is not None and target._on_message(msg, int(wp), int(lp)):
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)


def rotated_size(width: int, height: int, angle: int) -> tuple[int, int]:
    """Bounding box of a *width*x*height* rect rotated by *angle* degrees."""
    rad = math.radians(int(angle) % 360)
    c, s = abs(math.cos(rad)), abs(math.sin(rad))
    if c < 1e-10:
        c = 0.0
    if s < 1e-10:
        s = 0.0
    return (max(1, int(math.ceil(width * c + height * s))),
            max(1, int(math.ceil(width * s + height * c))))


def map_to_target(u: float, v: float, width: int, height: int,
                  ow: int, oh: int, angle: int) -> tuple[int, int]:
    """Inverse rotation: host pixel -> target-window pixel.

    (u, v) is measured from the preview's top-left; (width, height) is the
    visible target rectangle; (ow, oh) is the rotated preview size.  Both
    rectangles share a centre, so we rotate the offset-from-centre backwards
    and translate into target coordinates.  This is the single mapping used
    by the low-level mouse hook, the wheel/hover router and the click fallback.
    """
    rad = math.radians(int(angle) % 360)
    c, s = math.cos(rad), math.sin(rad)
    if abs(c) < 1e-10:
        c = 0.0
    if abs(s) < 1e-10:
        s = 0.0
    du, dv = u - ow / 2.0, v - oh / 2.0
    x = width / 2.0 + du * c + dv * s
    y = height / 2.0 - du * s + dv * c
    return int(round(x)), int(round(y))


# ---- real-input redirection ------------------------------------------------
# The host WndProc fallback (SendInput) cannot reliably click a window whose
# physical button is already down: the injected DOWN is often ignored because
# Windows sees no up/down transition.  A low-level hook rewrites the ORIGINAL
# event's coordinates before hit-testing, so every app receives a genuine
# down/up pair at the inverse-rotated position.
_hook_handle = 0
_hook_proc = None
_hook_owner = None


if IS_WINDOWS:
    @HOOKPROC
    def _lowlevel_mouse_proc(nCode, wp, lp):
        """Rewrite mouse coordinates BEFORE Windows hit-tests them.

        This runs on a dedicated hook thread, not the Tk thread.  It must only
        do a cheap coordinate lookup: no redraw, no GUI calls, no blocking API
        (a slow hook freezes ALL mouse/keyboard input system-wide).  Anything
        that throws is swallowed and the original event is passed through.
        """
        global _hook_handle
        try:
            if nCode >= 0 and _hook_owner is not None:
                data = ctypes.cast(lp, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                top = int(user32.WindowFromPoint(data.pt) or 0)
                # With the preview click-through, WindowFromPoint returns the
                # target below it (or another window above the preview).
                top_root = w.get_root(top) if top else 0
                mapped = _hook_owner._map_mouse_point(
                    data.pt.x, data.pt.y, top_root)
                if mapped:
                    data.pt.x, data.pt.y = mapped
                    return int(user32.CallNextHookEx(
                        _hook_handle, nCode, wp, ctypes.addressof(data)))
        except Exception:
            # A mouse hook must NEVER block or raise into the input stack.
            pass
        return int(user32.CallNextHookEx(_hook_handle, nCode, wp, lp))


class _RotationTarget:
    """One rotated window: capture DC, host window, mouse forwarding."""

    def __init__(self, manager: "RotationManager", hwnd: int, angle: int):
        self.manager = manager
        self.hwnd = hwnd
        self.angle = int(angle) % 360
        self.host = 0
        self._registered = False
        self._saved_alpha = 255
        self._saved_exstyle = 0
        self._was_layered = False
        self._hidden = True
        self._src_dc = 0
        self._src_bmp = 0
        self._src_old = 0
        self._src_bits = 0
        self._src_w = 0
        self._src_h = 0
        # Visible (painted) rectangle inside the raw capture. DWM's invisible
        # resize border is captured by PrintWindow as black; rotate only this.
        self._vis_w = 0
        self._vis_h = 0
        self._off_x = 0
        self._off_y = 0
        self._vis_left = 0
        self._vis_top = 0
        self._dst_dc = 0
        self._dst_bmp = 0
        self._dst_old = 0
        self._dst_w = 0
        self._dst_h = 0
        self._brush = 0
        self._ticks = 0
        self._failures = 0
        self._original_hidden = False
        # A real click starts on the preview but must finish on the original
        # window.  Remember where the physical cursor was on the preview so
        # it can be restored after mouse-up, and keep the preview
        # click-through for the whole down/up pair.
        self._input_active = False
        self._input_button = ""
        self._press_point: tuple[int, int] | None = None
        self._last_press_time = 0.0
        # Dark mode is rendered INTO the rotated frame.  A separate screen
        # overlay would stay unrotated and cover the wrong rectangle.
        self._dark = False

    def set_dark(self, enabled: bool) -> None:
        self._dark = bool(enabled)

    # ---------- lifecycle ----------
    def _ensure_runtime(self) -> bool:
        if not IS_WINDOWS:
            return False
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
            if not self.host:
                # Created OFF-SCREEN and hidden: never flash at (0,0).
                # With the low-level hook active the preview MUST be
                # click-through: a 90-degree preview bounding box can still
                # overlap the inverse-mapped target point, so a redirected
                # event would otherwise hit the preview again.  Without the
                # hook we fall back to the old host WndProc forwarding and
                # leave WS_EX_TRANSPARENT off.
                ex = (w.WS_EX_LAYERED | w.WS_EX_TOOLWINDOW |
                      w.WS_EX_NOACTIVATE)
                if self.manager._hook_active:
                    ex |= w.WS_EX_TRANSPARENT
                host = user32.CreateWindowExW(
                    ex, HOST_CLASS, "WindowTool Rotate",
                    WS_POPUP | WS_CLIPCHILDREN, -32000, -32000, 1, 1,
                    None, None, hinst, None)
                if not host:
                    return False
                self.host = int(host)
                # NOTE: do NOT set WDA_EXCLUDEFROMCAPTURE here.  On some
                # Windows builds combining that affinity with a layered
                # window presented by UpdateLayeredWindow makes DWM drop the
                # window from composition entirely - the user sees nothing
                # while the original has already been hidden.
                # Do NOT call SetLayeredWindowAttributes either: Windows makes
                # a layered window "attribute-managed" and UpdateLayeredWindow
                # then silently fails for its whole lifetime.
                _hosts[self.host] = self
                user32.ShowWindow(self.host, SW_HIDE)
                self._hidden = True
            if not self._brush:
                self._brush = gdi32.CreateSolidBrush(COLORKEY)
            if not self._src_dc:
                self._src_dc = gdi32.CreateCompatibleDC(0)
            if not self._dst_dc:
                self._dst_dc = gdi32.CreateCompatibleDC(0)
            return bool(self._src_dc and self._dst_dc and self._brush)
        except Exception:
            return False

    def start(self) -> bool:
        if not w.is_window(self.hwnd) or not self._ensure_runtime():
            return False
        self._saved_alpha = w.get_opacity(self.hwnd)
        self._saved_exstyle = w.get_exstyle(self.hwnd)
        self._was_layered = bool(self._saved_exstyle & w.WS_EX_LAYERED)
        self._failures = 0
        # Publish the FIRST rotated frame before hiding the real window.
        # Otherwise a failed capture/UpdateLayeredWindow leaves the user with
        # an invisible window and no preview at all.
        if not self.sync():
            self.stop()
            return False
        w.set_opacity(self.hwnd, 0)
        self._original_hidden = True
        return True

    def _restore_original(self) -> None:
        """Undo the alpha/layered trick used to hide the original window."""
        if not w.is_window(self.hwnd) or not self._original_hidden:
            return
        self._original_hidden = False
        # The window is still layered at alpha=0. DWM keeps compositing that
        # fully-transparent frame until it sees a new non-zero alpha. Nudge
        # alpha to a different value and back FIRST (for EVERY window, not
        # just the already-layered ones) so DWM drops the transparent frame.
        # Otherwise removing WS_EX_LAYERED below leaves self-drawn apps
        # showing the old invisible frame until some later repaint - the
        # "rotate back to 0 and the window disappears" bug.
        # 0 degrees means "back to the original/default window", which is
        # fully opaque.  Do NOT restore _saved_alpha here: that value can be
        # overwritten while rotated (the opacity slider syncs it via
        # set_saved_alpha), so a low value made the restored window look
        # almost transparent yet still clickable - exactly what the user saw.
        saved = 255
        # Nudge to a clearly different visible alpha FIRST while the window
        # is still layered, so DWM drops the cached fully-transparent frame,
        # then set the final opaque value.  set_opacity() re-adds
        # WS_EX_LAYERED, so the style removal below must come AFTER this.
        w.set_opacity(self.hwnd, 200)
        w.set_opacity(self.hwnd, saved)
        # Rotation added WS_EX_LAYERED just to be able to set alpha=0.
        # Leaving that style on a normally-opaque window makes some
        # self-drawn apps render black or stay invisible.  Remove it LAST,
        # after the final alpha call, and force a frame update so DWM knows.
        if not self._was_layered:
            w.set_exstyle(self.hwnd,
                          w.get_exstyle(self.hwnd) & ~w.WS_EX_LAYERED)
        user32.SetWindowPos(
            wintypes.HWND(self.hwnd), 0, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER |
            SWP_FRAMECHANGED | SWP_NOACTIVATE)
        # A synchronous invalidate forces the owner to repaint its client area
        # now; the asynchronous force_redraw alone was not enough for some
        # windows (they stayed invisible until clicked / dragged).
        w.repaint_now(self.hwnd)
        w.force_redraw(self.hwnd)

    def stop(self) -> None:
        self._restore_original()
        for dc, old, bmp in ((self._src_dc, self._src_old, self._src_bmp),
                             (self._dst_dc, self._dst_old, self._dst_bmp)):
            if dc and old:
                gdi32.SelectObject(dc, old)
            if bmp:
                gdi32.DeleteObject(bmp)
        if self._src_dc:
            gdi32.DeleteDC(self._src_dc)
        if self._dst_dc:
            gdi32.DeleteDC(self._dst_dc)
        if self._brush:
            gdi32.DeleteObject(self._brush)
        self._src_dc = self._dst_dc = 0
        self._src_bmp = self._dst_bmp = 0
        self._src_old = self._dst_old = 0
        self._brush = 0
        self._src_w = self._src_h = self._dst_w = self._dst_h = 0
        if self.host:
            _hosts.pop(self.host, None)
            if w.is_window(self.host):
                user32.DestroyWindow(self.host)
        self.host = 0
        self._hidden = True
        self._input_active = False
        self._input_button = ""
        self._press_point = None

    def set_saved_alpha(self, alpha: int) -> None:
        """Keep restore value in sync when the opacity slider is used."""
        self._saved_alpha = max(10, min(255, int(alpha)))

    # ---------- capture + rotation ----------
    def _make_dib(self, dc: int, width: int, height: int, bit_count: int = 32):
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = width
        bmi.biHeight = height
        bmi.biPlanes = 1
        # 32bpp DIB keeps PrintWindow's colours; GDI+ reads it through the
        # HBITMAP API so the bottom-up DIB orientation is handled correctly.
        bmi.biBitCount = bit_count
        bmi.biCompression = 0
        bits = ctypes.c_void_p()
        screen = user32.GetDC(0)
        try:
            bmp = gdi32.CreateDIBSection(
                screen, ctypes.byref(bmi), DIB_RGB_COLORS,
                ctypes.byref(bits), None, 0)
        finally:
            user32.ReleaseDC(0, screen)
        return bmp, (bits.value or 0)

    def _capture(self, width: int, height: int) -> bool:
        if (self._src_w, self._src_h) != (width, height):
            if self._src_old and self._src_dc:
                gdi32.SelectObject(self._src_dc, self._src_old)
            if self._src_bmp:
                gdi32.DeleteObject(self._src_bmp)
            self._src_bmp, self._src_bits = self._make_dib(
                self._src_dc, width, height, 32)
            self._src_old = (gdi32.SelectObject(self._src_dc, self._src_bmp)
                             if self._src_bmp else 0)
            self._src_w, self._src_h = width, height
        if not self._src_bmp:
            return False
        # PW_RENDERFULLCONTENT=2 also works for most self-drawn windows.
        if user32.PrintWindow(self.hwnd, self._src_dc, 2):
            return True
        # Fallback: read the window DC directly (never includes our overlay).
        hdc = user32.GetWindowDC(self.hwnd)
        if not hdc:
            return False
        try:
            return bool(gdi32.BitBlt(self._src_dc, 0, 0, width, height,
                                     hdc, 0, 0, SRCCOPY))
        finally:
            user32.ReleaseDC(self.hwnd, hdc)

    def _mask_crop_region_outside(self, width: int, height: int) -> None:
        """Paint pixels outside the window's clip region transparent.

        A freeform (polygon) crop clips the window with SetWindowRgn, but
        GetRgnBox only exposes its bounding box.  PrintWindow paints the box
        area solid black outside the polygon, so rotating that box dragged the
        black wedges into the preview.  Filling everything outside the REAL
        region with the color key leaves only the true cropped content.
        In dark mode GDI+ inverts RGB, so paint the inverse of the key first.
        """
        if not IS_WINDOWS or not self._src_dc:
            return
        hrgn = gdi32.CreateRectRgn(0, 0, 0, 0)
        if not hrgn:
            return
        try:
            kind = user32.GetWindowRgn(self.hwnd, hrgn)
            # 0 = ERROR, NULLREGION = the window is not clipped at all.
            if kind == 0 or kind == NULLREGION:
                return
            outside = gdi32.CreateRectRgn(0, 0, width, height)
            if not outside:
                return
            try:
                if gdi32.CombineRgn(outside, outside, hrgn, RGN_DIFF) == 0:
                    return
                # In dark mode the GDI+ color matrix negates RGB; the inverse
                # of magenta (0x00FF00FF) is green (0x0000FF00), which becomes
                # the real transparency key after inversion.
                mask_color = 0x0000FF00 if self._dark else COLORKEY
                brush = gdi32.CreateSolidBrush(mask_color)
                if not brush:
                    return
                old_brush = gdi32.SelectObject(self._src_dc, brush)
                gdi32.SelectClipRgn(self._src_dc, outside)
                try:
                    gdi32.PatBlt(self._src_dc, 0, 0, width, height, PATCOPY)
                finally:
                    gdi32.SelectClipRgn(self._src_dc, None)
                    gdi32.SelectObject(self._src_dc, old_brush)
                    gdi32.DeleteObject(brush)
            finally:
                gdi32.DeleteObject(outside)
        finally:
            gdi32.DeleteObject(hrgn)

    def _invert_src_rgb(self, width: int, height: int) -> None:
        """Fallback invert when GDI+ is unavailable (keeps alpha intact)."""
        if not self._src_bits:
            return
        size = max(0, int(width) * int(height) * 4)
        if not size:
            return
        buf = bytearray(ctypes.string_at(self._src_bits, size))
        # 32bpp DIB is BGRA: negate B/G/R in place, leave A byte alone.
        buf[0::4] = bytes(255 - b for b in buf[0::4])
        buf[1::4] = bytes(255 - b for b in buf[1::4])
        buf[2::4] = bytes(255 - b for b in buf[2::4])
        ctypes.memmove(self._src_bits, bytes(buf), size)

    def _rotate_into_dst(self, width: int, height: int,
                         ow: int, oh: int) -> bool:
        # Rotate only the painted sub-rectangle; 'width/height' is the raw
        # capture size, 'ow/oh' the rotated size of the visible rectangle.
        if (self._dst_w, self._dst_h) != (ow, oh):
            if self._dst_old and self._dst_dc:
                gdi32.SelectObject(self._dst_dc, self._dst_old)
            if self._dst_bmp:
                gdi32.DeleteObject(self._dst_bmp)
            self._dst_bmp, _ = self._make_dib(self._dst_dc, ow, oh)
            self._dst_old = (gdi32.SelectObject(self._dst_dc, self._dst_bmp)
                             if self._dst_bmp else 0)
            self._dst_w, self._dst_h = ow, oh
        if not self._dst_bmp:
            return False
        identity = XFORM(1, 0, 0, 1, 0, 0)
        gdi32.SetWorldTransform(self._dst_dc, ctypes.byref(identity))
        # Clear with the color key first: exposed strips must be transparent.
        old_brush = gdi32.SelectObject(self._dst_dc, self._brush)
        gdi32.PatBlt(self._dst_dc, 0, 0, ow, oh, PATCOPY)
        gdi32.SelectObject(self._dst_dc, old_brush)

        # GDI+ uses high-quality bicubic interpolation; a plain transformed
        # BitBlt makes rotated text look jagged/blurry.  Pass the visible
        # sub-rect inside the raw capture so the black resize border is not
        # rotated into view.
        if _draw_rotated_gdiplus(self._src_bmp, self._dst_dc,
                                 self._off_x, self._off_y,
                                 self._vis_w, self._vis_h,
                                 ow, oh, self.angle, invert=self._dark):
            return True

        if self._dark:
            self._invert_src_rgb(width, height)
        rad = math.radians(self.angle)
        c, s = math.cos(rad), math.sin(rad)
        if abs(c) < 1e-10:
            c = 0.0
        if abs(s) < 1e-10:
            s = 0.0
        tx = ow / 2.0 - (self._vis_w / 2.0) * c + (self._vis_h / 2.0) * s
        ty = oh / 2.0 - (self._vis_w / 2.0) * s - (self._vis_h / 2.0) * c
        xf = XFORM(c, s, -s, c, tx, ty)
        gdi32.SetGraphicsMode(self._dst_dc, GM_ADVANCED)
        gdi32.SetWorldTransform(self._dst_dc, ctypes.byref(xf))
        # Copy only the painted sub-rectangle, skipping DWM's black border.
        ok = gdi32.BitBlt(self._dst_dc, 0, 0, self._vis_w, self._vis_h,
                          self._src_dc, self._off_x, self._off_y, SRCCOPY)
        gdi32.SetWorldTransform(self._dst_dc, ctypes.byref(identity))
        return bool(ok)

    def sync(self) -> bool:
        if not self.host or not w.is_window(self.hwnd):
            return False
        if w.is_minimized(self.hwnd) or not w.is_visible(self.hwnd):
            # No frame can be shown: fail so start() never hides the target
            # and the tick loop never leaves it invisible.
            return self._fail()
        r = w.get_rect(self.hwnd)
        width, height = r[2] - r[0], r[3] - r[1]
        if width < 8 or height < 8:
            return self._fail()
        # PrintWindow captures DWM's invisible resize/shadow border as solid
        # black.  Use the *visible* rectangle as the real content so the
        # rotated preview has no black fringe on any side.
        vis = w.get_visible_rect(self.hwnd)
        vx, vy = vis[0], vis[1]
        vr, vb = vis[2], vis[3]
        # A CROPPED window still reports its full frame-stripped rect from
        # GetWindowRect / DWM bounds, but PrintWindow paints only the crop
        # region - everything outside it comes back solid black.  Rotating the
        # full rect therefore produces a thick black frame around the cropped
        # content.  Intersect with the window region so only the real crop
        # area is captured and rotated (same rule as darkmode.get_overlay_rect).
        crop = w.get_window_region_box(self.hwnd)
        if crop:
            vx, vy = max(vx, crop[0]), max(vy, crop[1])
            vr, vb = min(vr, crop[2]), min(vb, crop[3])
        vw, vh = vr - vx, vb - vy
        if vw < 8 or vh < 8:
            # DWM bounds unavailable (e.g. some tool windows): fall back to
            # the raw rectangle rather than showing nothing.
            vx, vy, vw, vh = r[0], r[1], width, height
        ox, oy = max(0, vx - r[0]), max(0, vy - r[1])
        if ox + vw > width:
            vw = width - ox
        if oy + vh > height:
            vh = height - oy
        self._off_x, self._off_y = ox, oy
        self._vis_w, self._vis_h = vw, vh
        self._vis_left, self._vis_top = vx, vy
        ow, oh = rotated_size(vw, vh, self.angle)
        if not self._capture(width, height):
            return self._fail()
        # For polygon crops the crop bbox still contains black printed pixels
        # outside the actual shape; paint them transparent before rotating.
        self._mask_crop_region_outside(width, height)
        if not self._rotate_into_dst(width, height, ow, oh):
            return self._fail()
        # A fully transparent frame means the original would be hidden for
        # nothing (some apps return a success code from PrintWindow but draw
        # nothing).  Treat that as a failed frame and bring the window back.
        if self._frame_is_empty(ow, oh):
            return self._fail()

        self._ticks += 1
        if self._ticks % 12 == 1:
            w.force_redraw(self.hwnd)  # keep an occluded target repainting
        # Show the (still off-screen) layered host before presenting the
        # frame; some Windows builds do not compose UpdateLayeredWindow
        # output onto a window that was hidden the whole time.
        self._show()
        screen = user32.GetDC(0)
        try:
            # Centre the rotated preview on the *visible* rectangle.
            pt = wintypes.POINT(self._vis_left + (vw - ow) // 2,
                                self._vis_top + (vh - oh) // 2)
            size = wintypes.SIZE(ow, oh)
            src = wintypes.POINT(0, 0)
            blend = BLENDFUNCTION(0, 0, 255, 0)
            ok = user32.UpdateLayeredWindow(
                self.host, screen, ctypes.byref(pt), ctypes.byref(size),
                self._dst_dc, ctypes.byref(src), COLORKEY,
                ctypes.byref(blend), ULW_COLORKEY)
        finally:
            user32.ReleaseDC(0, screen)
        if not ok:
            return self._fail()
        if self._failures:
            # A previous frame failed and we briefly brought the original
            # window back; re-hide it now that the preview is healthy.
            w.set_opacity(self.hwnd, 0)
            self._original_hidden = True
        self._failures = 0
        w.follow_target_zorder(self.host, self.hwnd)
        return True

    def _frame_is_empty(self, ow: int, oh: int) -> bool:
        """True when every sampled pixel is still the transparency color key."""
        try:
            for xi in range(1, 6):
                for yi in range(1, 6):
                    x = ow * xi // 6
                    y = oh * yi // 6
                    if gdi32.GetPixel(self._dst_dc, x, y) != COLORKEY:
                        return False
        except Exception:
            return False
        return True

    def _fail(self) -> bool:
        """A frame could not be produced: never leave the target invisible."""
        self._hide()
        self._failures += 1
        self._restore_original()
        return False

    def _hide(self) -> None:
        if not self._hidden and self.host and w.is_window(self.host):
            user32.ShowWindow(self.host, SW_HIDE)
            self._hidden = True

    def _show(self) -> None:
        if self._hidden and self.host and w.is_window(self.host):
            user32.ShowWindow(self.host, SW_SHOWNOACTIVATE)
            self._hidden = False

    # ---------- mouse forwarding ----------
    def _host_click_through(self, enabled: bool) -> None:
        """Temporarily let a real click pass through to the original window."""
        if not self.host or not w.is_window(self.host):
            return
        ex = w.get_exstyle(self.host)
        ex = (ex | w.WS_EX_TRANSPARENT) if enabled else (ex & ~w.WS_EX_TRANSPARENT)
        w.set_exstyle(self.host, ex)
        user32.SetWindowPos(
            self.host, 0, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER |
            SWP_FRAMECHANGED | SWP_NOACTIVATE)

    def _set_input_mode(self, enabled: bool) -> None:
        """Keep the preview click-through for a whole real click sequence."""
        if self.manager._hook_active:
            # With the low-level hook the preview is already permanently
            # click-through; toggling here would make it intercept events.
            return
        if enabled == self._input_active:
            return
        self._input_active = enabled
        self._host_click_through(enabled)

    def _post_mouse_to_child(self, msg: int, wp: int,
                             screen_x: int, screen_y: int) -> None:
        """Post a mapped mouse message to the real child under that point."""
        pt = wintypes.POINT(int(screen_x), int(screen_y))
        child = 0
        try:
            user32.ScreenToClient(self.hwnd, ctypes.byref(pt))
            child = int(user32.ChildWindowFromPointEx(
                self.hwnd, pt, CWP_SKIPFLAGS) or 0)
        except Exception:
            child = 0
        if child and child != self.hwnd:
            cpt = wintypes.POINT(int(screen_x), int(screen_y))
            try:
                user32.ScreenToClient(child, ctypes.byref(cpt))
            except Exception:
                cpt = pt
        else:
            child = self.hwnd
            cpt = pt
        user32.PostMessageW(child, msg, wp,
                            ((int(cpt.y) & 0xFFFF) << 16) |
                            (int(cpt.x) & 0xFFFF))

    def _reset_stuck_input(self) -> None:
        """Release click-through if mouse-up arrived outside the preview."""
        if self.manager._hook_active or not self._input_active:
            return
        if time.monotonic() - self._last_press_time < 0.8:
            return
        self._set_input_mode(False)
        if self._press_point:
            try:
                w.set_cursor_pos(*self._press_point)
            except Exception:
                pass
        self._input_button = ""
        self._press_point = None

    def _on_message(self, msg: int, wp: int, lp: int) -> bool:
        if msg not in (WM_MOUSEMOVE, WM_MOUSEWHEEL, WM_MOUSEHWHEEL,
                       WM_LBUTTONDOWN, WM_LBUTTONUP, WM_LBUTTONDBLCLK,
                       WM_RBUTTONDOWN, WM_RBUTTONUP, WM_RBUTTONDBLCLK,
                       WM_MBUTTONDOWN, WM_MBUTTONUP, WM_MBUTTONDBLCLK):
            return False
        x = lp & 0xFFFF
        y = (lp >> 16) & 0xFFFF
        if y > 0x7FFF:
            y -= 0x10000
        # Map within the visible rectangle, then add its offset inside the
        # raw capture (raw = visible + DWM's black resize border).
        tx, ty = map_to_target(x, y, self._vis_w, self._vis_h,
                               self._dst_w, self._dst_h, self.angle)
        tx += self._off_x
        ty += self._off_y
        if not (0 <= tx <= self._src_w and 0 <= ty <= self._src_h):
            return True
        if msg in (WM_LBUTTONDBLCLK, WM_RBUTTONDBLCLK, WM_MBUTTONDBLCLK):
            return True  # the DOWN/UP pair already produced the clicks

        l, t, _, _ = w.get_rect(self.hwnd)
        target_x, target_y = l + tx, t + ty

        # Wheel / hover must reach the child control actually under the
        # mapped point.  Posting only to the top-level HWND made list boxes,
        # edit boxes and web pages ignore scrolling and hover states.
        if msg in (WM_MOUSEWHEEL, WM_MOUSEHWHEEL, WM_MOUSEMOVE):
            self._post_mouse_to_child(msg, wp, target_x, target_y)
            return True

        if msg in (WM_LBUTTONDOWN, WM_LBUTTONUP,
                   WM_RBUTTONDOWN, WM_RBUTTONUP,
                   WM_MBUTTONDOWN, WM_MBUTTONUP):
            down = msg in (WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN)
            button = ("left" if msg in (WM_LBUTTONDOWN, WM_LBUTTONUP)
                      else "right" if msg in (WM_RBUTTONDOWN, WM_RBUTTONUP)
                      else "middle")
            if down:
                w.focus_window(self.hwnd)
                # focus_window can raise the invisible original above the
                # preview; put the host back before forwarding the click.
                if self.host:
                    w.follow_target_zorder(self.host, self.hwnd)
                hl, ht, _, _ = (w.get_rect(self.host) if self.host
                                else (0, 0, 0, 0))
                self._press_point = (hl + x, ht + y)
                self._input_button = button
                self._last_press_time = time.monotonic()
                # Keep the preview click-through for the WHOLE down/up pair.
                # Toggling it only around each SendInput call let Windows
                # hit-test the injected event back onto the preview, so the
                # click never reached the original window.
                self._set_input_mode(True)

            restore_to = (self._press_point
                          if not down and self._input_button == button else None)
            _send_real_click(target_x, target_y, button, down, restore_to)
            if not down:
                self._set_input_mode(False)
                self._input_button = ""
                self._press_point = None
            return True
        return True


class RotationManager:
    """Tracks every rotated window and drives their refresh loop."""

    def __init__(self, master):
        self.master = master
        self.targets: dict[int, _RotationTarget] = {}
        self._registered = False
        self._job = None
        self._hook_thread = None
        self._hook_thread_id = 0
        self._hook_active = False
        self._snapshot: list[tuple] = []
        self._snapshot_lock = threading.Lock()

    @property
    def available(self) -> bool:
        return bool(self.targets)

    def active_hwnds(self) -> list[int]:
        return list(self.targets)

    def angle_for(self, hwnd: int) -> int:
        target = self.targets.get(hwnd)
        return target.angle if target else 0

    def is_active_for(self, hwnd: int) -> bool:
        return hwnd in self.targets

    # ---------- low-level mouse redirection ----------
    def _hook_thread_main(self) -> None:
        """Own the WH_MOUSE_LL hook and pump messages for it.

        The callback itself only maps coordinates; no blocking API, no GUI
        work and no redraw happens there, so global input cannot freeze.
        """
        global _hook_handle, _hook_proc, _hook_owner
        self._hook_thread_id = kernel32.GetCurrentThreadId()
        try:
            _hook_proc = HOOKPROC(_lowlevel_mouse_proc)
            _hook_owner = self
            _hook_handle = user32.SetWindowsHookExW(
                WH_MOUSE_LL, _hook_proc, None, 0)
            if not _hook_handle:
                _hook_owner = None
                return
            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception:
            pass
        finally:
            if _hook_handle:
                user32.UnhookWindowsHookEx(_hook_handle)
            _hook_handle = 0
            _hook_owner = None
            self._hook_active = False

    def _install_hook(self) -> None:
        if not IS_WINDOWS or self._hook_active:
            return
        self._hook_thread_id = 0
        thread = threading.Thread(target=self._hook_thread_main, daemon=True)
        thread.start()
        self._hook_thread = thread
        # Wait until the hook is actually installed before publishing the
        # snapshot; otherwise the first click would still hit the preview.
        for _ in range(100):
            if _hook_handle or not thread.is_alive():
                break
            time.sleep(0.01)
        self._hook_active = bool(_hook_handle)

    def _unhook_hook(self) -> None:
        global _hook_owner
        if self._hook_thread_id:
            user32.PostThreadMessageW(self._hook_thread_id, WM_QUIT, 0, 0)
        if self._hook_thread and self._hook_thread.is_alive():
            self._hook_thread.join(timeout=1.0)
        self._hook_thread = None
        self._hook_thread_id = 0
        self._hook_active = False
        _hook_owner = None

    def _update_hook_snapshot(self) -> None:
        """Publish a thread-safe copy of every live rotation mapping."""
        if not self._hook_active:
            return
        snapshot = []
        for target in list(self.targets.values()):
            if not target.host or target._hidden:
                continue
            hr = w.get_rect(target.host)
            tr = w.get_rect(target.hwnd)
            snapshot.append((
                int(target.host), int(target.hwnd),
                hr[0], hr[1], hr[2], hr[3],
                tr[0], tr[1], tr[2], tr[3],
                target._vis_w, target._vis_h, target._off_x, target._off_y,
                target._dst_w, target._dst_h, target.angle,
                target._src_w, target._src_h,
            ))
        with self._snapshot_lock:
            self._snapshot = snapshot

    def _map_mouse_point(self, x: int, y: int,
                         top_root: int) -> tuple[int, int] | None:
        """Return the target point for a preview point, or None to leave it.

        Called from the low-level mouse hook.  top_root is the window Windows
        hit-tested; since the preview is click-through it is normally the
        target below.  If a different window (e.g. our own panel) is on top we
        return None so its clicks are never hijacked.
        """
        with self._snapshot_lock:
            snapshot = list(self._snapshot)
        for entry in snapshot:
            (host, target_hwnd, hl, ht, hr, hb, tl, tt, _tr, _tb,
             vw, vh, offx, offy, ow, oh, angle, sw, sh) = entry
            # The preview is click-through, so WindowFromPoint normally
            # returns the target below it.  Do not hijack an event if some
            # other window (e.g. our own panel) is above the preview.
            if top_root and top_root != target_hwnd:
                continue
            if not (hl <= x < hr and ht <= y < hb):
                continue
            u, v = x - hl, y - ht
            tx, ty = map_to_target(u, v, vw, vh, ow, oh, angle)
            tx += offx
            ty += offy
            if not (0 <= tx <= sw and 0 <= ty <= sh):
                continue
            return (tl + tx, tt + ty)
        return None

    def start(self, hwnd: int, angle: int, dark: bool = False) -> bool:
        if not hwnd:
            return False
        self._install_hook()
        target = self.targets.get(hwnd)
        if target:
            # Slider changes come in rapidly; let the 90 ms tick do the
            # capture instead of re-rotating a frame on every drag event.
            target.angle = int(angle) % 360
            target.set_dark(dark)
            return True
        target = _RotationTarget(self, hwnd, angle)
        target.set_dark(dark)
        if not target.start():
            target.stop()
            return False
        self.targets[hwnd] = target
        self._update_hook_snapshot()
        self._schedule()
        return True

    def stop(self, hwnd: int | None = None) -> None:
        if hwnd is None:
            for target in list(self.targets.values()):
                target.stop()
            self.targets.clear()
            with self._snapshot_lock:
                self._snapshot = []
            self._unhook_hook()
            if self._job:
                try:
                    self.master.after_cancel(self._job)
                except Exception:
                    pass
                self._job = None
            return
        target = self.targets.pop(hwnd, None)
        if target:
            target.stop()
        if not self.targets:
            with self._snapshot_lock:
                self._snapshot = []
            self._unhook_hook()
            if self._job:
                try:
                    self.master.after_cancel(self._job)
                except Exception:
                    pass
                self._job = None

    def reapply(self, states) -> None:
        """Re-enable saved rotations at startup (states: iterable of (hwnd, angle))."""
        for hwnd, angle in states:
            if angle and w.is_window(hwnd):
                # Stored angles are -180..180; the engine works modulo 360.
                self.start(hwnd, int(angle) % 360)

    def _schedule(self) -> None:
        if self._job is None:
            self._job = self.master.after(90, self._tick)

    def _tick(self) -> None:
        self._job = None
        if not self.targets:
            return
        for hwnd, target in list(self.targets.items()):
            try:
                if not w.is_window(hwnd):
                    self.stop(hwnd)
                    continue
                target._reset_stuck_input()
                ok = target.sync()
                if not ok and target._failures >= 3:
                    # Repeated failures would leave the preview blank; give
                    # up cleanly and restore the original window.
                    if hasattr(self.master, "_set_rotation"):
                        self.master._set_rotation(hwnd, 0)
                    else:
                        self.stop(hwnd)
            except Exception:
                pass
        self._update_hook_snapshot()
        self._schedule()
