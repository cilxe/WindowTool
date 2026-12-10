"""Regression test: restoring from the taskbar must not show a black window.

The window list used to be rebuilt synchronously inside the Tk <Map> event,
i.e. before Tk had painted the freshly restored window.  The client area then
stayed unpainted (the desktop showed through, looking black) for ~0.8 s.

This test minimises a real instance with WM_SYSCOMMAND (exactly what the
title-bar button and the taskbar do), restores it, and samples the actual
screen pixels for ~0.9 s.  A see-through client area shows up as a large jump
in the share of very dark pixels.
"""
import ctypes
import os
import struct
import subprocess
import sys
import time
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import winapi as w

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
SRCCOPY = 0x00CC0020
WM_SYSCOMMAND = 0x0112
SC_MINIMIZE = 0xF020
SC_RESTORE = 0xF120

# A freshly restored window can legitimately show black for its first frame or
# two: DWM has not presented the first repaint yet.  The regression this test
# guards against is the ~0.8 s see-through client area, so ignore that startup
# grace period and require several consecutive over-threshold samples before
# calling it a real failure.  A single black frame at t+20 ms is a test race,
# and DWM can present a brief dark frame for ~80-90 ms after restore on this
# machine.  The regression this guards against lasted ~800 ms, so requiring
# ~240 ms of consecutive darkness keeps real failures visible without
# flagging that presentation jitter.
PAINT_GRACE_MS = 80
SUSTAINED_SAMPLES = 8


class BIH(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


def dark_ratio(hwnd):
    """Share of near-black pixels inside the window rect, sampled on screen."""
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    cw, ch = r.right - r.left, r.bottom - r.top
    if cw <= 0 or ch <= 0:
        return 0.0
    sdc = user32.GetDC(0)
    mem = gdi32.CreateCompatibleDC(sdc)
    bmp = gdi32.CreateCompatibleBitmap(sdc, cw, ch)
    gdi32.SelectObject(mem, bmp)
    gdi32.BitBlt(mem, 0, 0, cw, ch, sdc, r.left, r.top, SRCCOPY)
    bi = BIH()
    bi.biSize = ctypes.sizeof(BIH)
    bi.biWidth, bi.biHeight = cw, -ch
    bi.biPlanes, bi.biBitCount, bi.biCompression = 1, 32, 0
    buf = ctypes.create_string_buffer(cw * ch * 4)
    gdi32.GetDIBits(mem, bmp, 0, ch, buf, ctypes.byref(bi), 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(0, sdc)
    raw = buf.raw
    dark = total = 0
    for i in range(0, len(raw) - 4, 4 * 37):
        total += 1
        if raw[i] < 30 and raw[i + 1] < 30 and raw[i + 2] < 30:
            dark += 1
    return dark / max(1, total)


here = os.path.dirname(os.path.abspath(__file__))
env = os.environ.copy()
env["WINTOOL_TEST_MUTEX_SUFFIX"] = f"_paint_{os.getpid()}"
# Source by default (fast feedback); WINTOOL_TEST_TARGET=exe checks the
# packaged build, which is what the user actually runs.
if os.environ.get("WINTOOL_TEST_TARGET") == "exe":
    cmd = [os.path.join(here, "dist", "WindowTool.exe")]
else:
    cmd = [sys.executable, os.path.join(here, "app.py")]
proc = subprocess.Popen(cmd, env=env, cwd=here)

hwnd = 0
for _ in range(30):
    time.sleep(1)
    if proc.poll() is not None:
        break
    for info in w.enumerate_windows():
        if (info.class_name == "TkTopLevel"
                and "WindowTool - 窗口管理工具" in info.title
                and w.get_pid(info.hwnd) != os.getpid()):
            hwnd = info.hwnd
            break
    if hwnd:
        break

if not hwnd:
    proc.kill()
    raise SystemExit("1) FAIL could not find the app window")
print("1) app window:", hex(hwnd))

# Keep the test window parked in the top-left corner and never steal the
# user's foreground focus.  Pixels are sampled from the screen at the window
# rect, so it has to stay visible, but it does not have to be active.
_r = wintypes.RECT()
user32.GetWindowRect(hwnd, ctypes.byref(_r))
w.set_pos(hwnd, 0, 0, _r.right - _r.left, _r.bottom - _r.top,
          activate=False)
time.sleep(2.5)
baseline = dark_ratio(hwnd)
print("2) baseline dark ratio: %.3f" % baseline)

user32.SendMessageW(hwnd, WM_SYSCOMMAND, SC_MINIMIZE, 0)
time.sleep(1.2)
if not user32.IsIconic(hwnd):
    proc.kill()
    raise SystemExit("3) FAIL window did not minimise")
print("3) minimised OK")

user32.SendMessageW(hwnd, WM_SYSCOMMAND, SC_RESTORE, 0)
worst = 0.0
worst_at = 0.0
sustained = 0.0
sustained_at = 0.0
streak = 0
t0 = time.perf_counter()
for _ in range(26):
    ratio = dark_ratio(hwnd)
    dt = (time.perf_counter() - t0) * 1000
    if ratio > worst:
        worst, worst_at = ratio, dt
    # Only samples after the first-paint grace window can indicate a real
    # regression, and only when they persist across several frames.
    if dt >= PAINT_GRACE_MS and ratio > baseline + 0.25:
        streak += 1
        if ratio > sustained:
            sustained, sustained_at = ratio, dt
        if streak >= SUSTAINED_SAMPLES:
            break
    else:
        streak = 0
    time.sleep(0.03)
time.sleep(0.4)
settled = dark_ratio(hwnd)
print("4) restore: worst=%.3f at t+%.0fms (grace), "
      "sustained=%.3f at t+%.0fms, settled=%.3f"
      % (worst, worst_at, sustained, sustained_at, settled))

proc.kill()

errors = []
# A see-through client area jumps to whatever is behind the window; on this
# machine that is dark, so the ratio spikes.  Compare against the painted
# baseline rather than an absolute value.
if sustained > baseline + 0.25:
    errors.append(f"client area stayed unpainted after restore "
                  f"(dark {baseline:.3f} -> {sustained:.3f} at t+{sustained_at:.0f}ms, "
                  f"{SUSTAINED_SAMPLES} consecutive samples)")
if settled > baseline + 0.25:
    errors.append(f"window never repainted (settled dark {settled:.3f})")

if errors:
    print("RESULT: FAIL", errors)
    raise SystemExit(1)
print("RESTORE PAINT TEST OK")
