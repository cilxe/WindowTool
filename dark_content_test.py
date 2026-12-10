"""Regression test: dark overlay repaints on small local content changes.

The window stays off-screen; no popup and no focus change.  We draw directly
into the overlay's capture DC to simulate a tiny UI change that the old
fixed-point sampling used to miss.
"""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import ctypes
from ctypes import wintypes
import tkinter as tk

import darkmode as dm
import winapi as w

w.get_work_area = lambda hwnd=0: (-5000, -5000, 5000, 5000)

_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)
target = tk.Toplevel(root)
target.overrideredirect(True)
target.geometry("300x200+-4000+-4000")
target.update_idletasks()
target.deiconify()
target.update_idletasks()
th = w.get_root(int(target.winfo_id()))
# Never let a test window activate itself or appear in the taskbar.
w.set_exstyle(th, w.get_exstyle(th) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.restore_foreground(_fg0)

ov = dm.DarkModeOverlay()
assert ov.toggle_for(th), "dark overlay did not enable"
tgt = ov.targets[th]
ov.sync()

gdi32 = dm.gdi32
gdi32.SetPixel.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                           wintypes.COLORREF]

ww, hh = tgt._w, tgt._h
assert ww >= 20 and hh >= 20, (ww, hh)

before = tgt._signature(ww, hh)
# A tiny 8x8 control at a position the old 30-point grid never sampled.
for y in range(3, 11):
    for x in range(3, 11):
        gdi32.SetPixel(tgt._dc, x, y, 0x0000FF)
after = tgt._signature(ww, hh)
assert before != after, "downscaled signature missed a small local change"
print("1) small 8x8 change detected:", len(before), "->", len(after))

# Dirty-check logic: identical signature skips, any change forces repaint.
tgt._last_sig = before
tgt._last_rect = w.get_overlay_rect(th, margin=2)
tgt._last_above = dm.user32.GetWindow(th, dm.GW_HWNDPREV)
tgt._applies = 0

real_sig = tgt._signature
tgt._signature = lambda _w, _h: before
ov.sync()
assert tgt._applies == 0, "static frame was repainted"
print("2) static frame skips repaint")

tgt._signature = lambda _w, _h: after
ov.sync()
assert tgt._applies == 1, "local content change was not repainted"
print("3) local change repaints immediately")

tgt._signature = real_sig

# Periodic non-blocking invalidation nudges a covered target to repaint.
redrawn = []
real_redraw = w.force_redraw
w.force_redraw = lambda hwnd: redrawn.append(hwnd) or True
try:
    tgt._nudge_ticks = 0
    for _ in range(4):
        ov.sync()
finally:
    w.force_redraw = real_redraw
assert th in redrawn, "covered target was never nudged to repaint"
print("4) periodic async repaint nudge:", redrawn)

# Color key: the expanded margin outside the real window is painted with the
# transparency key, so the overlay never paints a dark halo on the desktop.
ov.sync()
r = w.get_overlay_rect(th, margin=2)
full = w.get_rect(th)
ml = max(full[0], r[0]) - r[0]
mt = max(full[1], r[1]) - r[1]
mr = min(full[2], r[2]) - r[0]
mb = min(full[3], r[3]) - r[1]
assert ml > 0 and mt > 0, (ml, mt)
corner = gdi32.GetPixel(tgt._dc, 0, 0) & 0xFFFFFF
cx, cy = (ml + mr) // 2, (mt + mb) // 2
center = gdi32.GetPixel(tgt._dc, cx, cy) & 0xFFFFFF
assert corner == dm.COLORKEY, (hex(corner), hex(dm.COLORKEY))
assert center != dm.COLORKEY
print("5) color key hides expanded margin outside window")

# Classic windows (Explorer / Notepad++) have an invisible DWM resize frame.
# Simulate an 8px frame: the overlay must follow the VISIBLE edge and paint
# the invisible strip with the color key instead of inverting desktop pixels.
real_visible = w.get_visible_rect
raw_rect = w.get_rect(th)
fake_visible = (raw_rect[0] + 8, raw_rect[1] + 8,
                raw_rect[2] - 8, raw_rect[3] - 8)
w.get_visible_rect = lambda hwnd: fake_visible
try:
    assert w.get_visible_insets(th) == (8, 8, 8, 8)
    classic_rect = w.get_overlay_rect(th, margin=2)
    assert classic_rect == (fake_visible[0] - 2, fake_visible[1] - 2,
                            fake_visible[2] + 2, fake_visible[3] + 2)
    assert classic_rect[0] > raw_rect[0], (classic_rect, raw_rect)
    ov.sync()
    border_px = gdi32.GetPixel(tgt._dc, 1, 50) & 0xFFFFFF
    assert border_px == dm.COLORKEY, hex(border_px)
    print("6) classic DWM frame is colorkey, no inverted halo")
finally:
    w.get_visible_rect = real_visible
ov.sync()

# Simulate the rapid-drag case: the host is resized before the capture bitmap
# catches up.  WM_PAINT must clear the newly exposed area with the color key.
u = ctypes.windll.user32
u.UpdateWindow.argtypes = [wintypes.HWND]
w.set_pos(tgt.host, r[0], r[1], tgt._w + 80, tgt._h + 60, activate=False)
u.InvalidateRect(tgt.host, None, False)
u.UpdateWindow(tgt.host)
hdc = u.GetDC(tgt.host)
px = gdi32.GetPixel(hdc, tgt._w + 10, tgt._h + 10) & 0xFFFFFF
u.ReleaseDC(tgt.host, hdc)
assert px == dm.COLORKEY, (hex(px), hex(dm.COLORKEY))
print("7) resized host paints transparent instead of black")

ov.stop()
target.destroy()
root.destroy()
print("DARK CONTENT OK")
