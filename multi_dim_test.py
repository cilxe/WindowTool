"""Regression test: multiple simultaneous dim overlays + edge alignment.

All windows are off-screen or hidden. No popups, no foreground focus changes.
"""
import os
import time

os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import tkinter as tk

import app as appmod
import winapi as w

# Treat the whole virtual desktop as work area so off-screen scratch windows
# keep a real overlay rect; no windows are brought on-screen.
w.get_work_area = lambda hwnd=0: (-5000, -5000, 5000, 5000)

_fg0 = w.get_foreground()
win = appmod.MainWindow()
win.update()

# Two scratch targets, both mapped but far off-screen.
targets = []
for idx in range(2):
    t = tk.Toplevel(win)
    t.overrideredirect(True)
    x = -4000 - idx * 400
    t.geometry(f"240x180+{x}+-4000")
    t.update_idletasks()
    t.deiconify()
    t.update_idletasks()
    hwnd = w.get_root(int(t.winfo_id()))
    w.set_exstyle(hwnd, w.get_exstyle(hwnd) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
    w.set_pos(hwnd, x, -4000, 240, 180, activate=False)
    w.restore_foreground(_fg0)
    targets.append((t, hwnd))

h1, h2 = targets[0][1], targets[1][1]
assert h1 and h2 and h1 != h2

# 1) both windows can be dimmed at the same time
assert win.dim.toggle_for(h1)
assert win.dim.toggle_for(h2)
for _ in range(10):
    win.update()
    time.sleep(0.02)
assert win.dim.is_active_for(h1) and win.dim.is_active_for(h2)
assert set(win.dim.active_hwnds()) == {h1, h2}
print("1) simultaneous dim overlays:", win.dim.active_hwnds())

# 2) each overlay is click-through on its real top-level HWND
for hwnd in (h1, h2):
    ov = win.dim.window_for(hwnd)
    assert ov is not None
    real = ov._winid()
    ex = w.get_exstyle(real)
    assert ex & w.WS_EX_TRANSPARENT, hex(ex)
    assert ex & w.WS_EX_NOACTIVATE, hex(ex)
    assert ex & w.WS_EX_LAYERED, hex(ex)
print("2) both overlays click-through/layered: OK")

# 3) overlays align with the expanded overlay rect, including the 2px margin
for hwnd in (h1, h2):
    ov = win.dim.window_for(hwnd)
    ov._sync()
    got = w.get_rect(ov._winid())
    want = w.get_overlay_rect(hwnd, margin=2)
    assert got == want, (hwnd, got, want)
print("3) edge margin alignment: OK")

# 4) stopping one target leaves the other running
win.dim.stop(h1)
assert not win.dim.is_active_for(h1)
assert win.dim.is_active_for(h2)
assert win.dim.window_for(h2) is not None
print("4) stop one keeps the other: OK")

# 5) moving the remaining target moves its overlay
w.set_pos(h2, 3500, 3200, 240, 180, activate=False)
win.dim.window_for(h2)._sync()
got = w.get_rect(win.dim.window_for(h2)._winid())
want = w.get_overlay_rect(h2, margin=2)
assert got == want, (got, want)
print("5) overlay follows moved target: OK")

# 6) a real drag follows the raw rect with a lightweight move path
ov2 = win.dim.window_for(h2)
win.dim._on_winevent(
    None, appmod.EVENT_SYSTEM_MOVESIZESTART, h2, 0, 0, 0, 0)
assert ov2._dragging, "MOVESTART did not arm dim drag mode"
w.set_pos(h2, 3600, 3300, 240, 180, activate=False)
ov2._sync()
got = w.get_rect(ov2._winid())
want = w.get_overlay_rect(h2, margin=2, raw=True)
assert got == want, (got, want)
win.dim._on_winevent(
    None, appmod.EVENT_SYSTEM_MOVESIZEEND, h2, 0, 0, 0, 0)
assert not ov2._dragging and ov2._drag_end_ticks > 0
print("6) drag uses raw rect + move-only path: OK")

# 7) full stop clears everything
win.dim.stop()
assert not win.dim.active_hwnds()
print("7) stop all: OK")

for t, _ in targets:
    t.destroy()
win._quit()
print("MULTI DIM OK")
