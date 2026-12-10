"""Maximize/snap must not freeze dark or dim: START can arrive without END.

Real maximize / window-snap / fullscreen often fire MOVESIZESTART but never
MOVESIZEEND.  The old code left _dragging stuck at True forever, so:
  * dark mode kept moving the old inverted frame without re-capturing it
    (picture frozen until a click triggered a full sync), and
  * the dim sheet stopped doing a full sync / geometry refresh.
Both now expire the drag state after 2 s and force a full sync on size change.
"""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app as appmod
import darkmode as dm
import winapi as w

w.get_work_area = lambda hwnd=0: (-5000, -5000, 5000, 5000)

# ---------- shared off-screen target ----------
_fg0 = w.get_foreground()
root = tk.Tk(); root.withdraw()
top = tk.Toplevel(root)
top.geometry("300x200+-4000+-4000")
top.update_idletasks()
hwnd = w.get_root(top.winfo_id())
w.set_exstyle(hwnd, w.get_exstyle(hwnd) |
              w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(hwnd, -4000, -4000, 300, 200, activate=False)
top.update_idletasks()
w.restore_foreground(_fg0)

# ---------- 1) dark: size change during a stuck drag forces a capture ----------
ov = dm.DarkModeOverlay()
assert ov.toggle_for(hwnd), "dark overlay did not enable"
tgt = ov.targets[hwnd]

# Simulate MOVESIZESTART with NO matching END (what maximize does).
tgt._dragging = True
tgt._drag_started = __import__("time").monotonic()
applies_before = tgt._applies

# Grow the target like a maximize; a periodic (non-forced) sync arrives.
w.set_pos(hwnd, -4000, -4000, 800, 600, activate=False)
top.update_idletasks()
ov.sync()
assert tgt._applies > applies_before, \
    "dark frame frozen after maximize (no fresh capture)"
# During a drag the host follows raw GetWindowRect (DWM visible bounds lag).
want = w.get_overlay_rect(hwnd, margin=2, raw=True)
got = w.get_rect(tgt.host)
assert (got[2] - got[0], got[3] - got[1]) == (want[2] - want[0],
                                              want[3] - want[1]), (got, want)
print("1) dark re-captured and resized on maximize during a stuck drag")

# Stuck drag expires after 2 s: backdate the start, then a sync must clear it.
tgt._dragging = True
tgt._drag_started = __import__("time").monotonic() - 5.0
ov.sync()
assert not tgt._dragging, "dark drag state never expired"
print("2) dark stale drag state expired after timeout")

# A WinEvent callback that throws must not propagate (would crash the app).
ov._on_winevent(None, dm.EVENT_OBJECT_LOCATIONCHANGE, 0, 0, 0, 0, 0)
print("3) dark WinEvent callback is exception-safe")
ov.stop()

# ---------- 2) dim: same maximize + stuck-drag scenario ----------
master = appmod.MainWindow()
mgr = master.dim
assert mgr.toggle_for(hwnd), "dim sheet did not enable"
sheet = mgr.windows[hwnd]
sheet._dragging = True
sheet._drag_started = __import__("time").monotonic()

w.set_pos(hwnd, -4000, -4000, 800, 600, activate=False)
top.update_idletasks()
# A move-only event with a changed size must re-run full sync.
sheet._move_only()
sw = w.get_rect(sheet._winid())
want = w.get_overlay_rect(hwnd, margin=2, raw=True)
assert (sw[2] - sw[0], sw[3] - sw[1]) == (want[2] - want[0],
                                          want[3] - want[1]), (sw, want)
print("4) dim sheet resized on maximize during drag")

# Stuck drag expires in the tick loop.
sheet._dragging = True
sheet._drag_started = __import__("time").monotonic() - 5.0
sheet._tick()
assert not sheet._dragging, "dim drag state never expired"
print("5) dim stale drag state expired after timeout")

# Dim WinEvent callback must be exception-safe.
mgr._on_winevent(None, appmod.EVENT_OBJECT_LOCATIONCHANGE, 0, 0, 0, 0, 0)
print("6) dim WinEvent callback is exception-safe")

mgr.stop()
master._quit()
for child in list(root.winfo_children()):
    child.destroy()
root.destroy()
print("MAXIMIZE TEST OK")
