"""Stress test: rapid shakes must not leave a stale dark image behind.

The target window lives in a SEPARATE process (so WinEvent filtering does not
hide its events) and stays off-screen.  No window is mapped on the desktop and
no foreground focus is stolen.
"""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import ctypes
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import darkmode as dm
import winapi as w

GW_HWNDPREV = 3
user32 = ctypes.windll.user32
user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
user32.GetWindow.restype = ctypes.c_void_p

PY = r"D:\Program Files\Python\Python311\python.exe"
SPAWN = r"""
import tkinter as tk, sys, time
sys.path.insert(0, sys.argv[1])
import winapi as w
fg = w.get_foreground()
r = tk.Tk(); r.withdraw(); w.restore_foreground(fg)
t = tk.Toplevel(r); t.geometry('300x200+-4000+-4000'); t.update_idletasks()
print(t.winfo_id(), flush=True)
r.mainloop()
"""

# Let off-screen coordinates pass the work-area clamp used by overlays.
w.get_work_area = lambda hwnd=0: (-5000, -5000, 5000, 5000)
_fg0 = w.get_foreground()

proc = subprocess.Popen(
    [PY, "-c", SPAWN, os.path.dirname(os.path.abspath(__file__))],
    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    text=True, creationflags=0x08000000)  # CREATE_NO_WINDOW
child_id = int(proc.stdout.readline().strip())
time.sleep(0.4)
target = w.get_root(child_id)
assert target, "could not resolve target HWND"
w.set_exstyle(target, w.get_exstyle(target) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(target, -4000, -4000, 300, 200, activate=False)
w.restore_foreground(_fg0)
time.sleep(0.2)

ov = dm.DarkModeOverlay()
assert ov.toggle_for(target), "dark overlay did not enable"
tgt = ov.targets[target]

positions = [(-4000, -4000), (-2200, -3200), (-3600, -2600),
             (-2400, -4000), (-4200, -2800), (-4000, -4000)]
max_lag = 0
for x, y in positions:
    for _ in range(6):  # rapid back-and-forth, like a mouse shake
        w.set_pos(target, x, y, 300, 200, activate=False)
        ov.sync()
    time.sleep(0.05)
    ov.sync()
    want = w.get_overlay_rect(target, margin=2)
    got = w.get_rect(tgt.host)
    lag = max(abs(want[0] - got[0]), abs(want[1] - got[1]))
    max_lag = max(max_lag, lag)
    print("target", w.get_rect(target), "want", want, "overlay", got, "lag", lag)
    assert lag == 0, "overlay lagged behind target after rapid move"

# A real mouse drag must move the existing inverted image only.  Full-screen
# captures on every LOCATIONCHANGE event used to block the Tk thread and made
# the dark effect temporarily detach from the window.
ov._on_winevent(None, dm.EVENT_SYSTEM_MOVESIZESTART, target, 0, 0, 0, 0)
assert tgt._dragging, "MOVESTART did not arm drag mode"
applies_before = tgt._applies
for x, y in positions[:4]:
    w.set_pos(target, x, y, 300, 200, activate=False)
    ov.sync()  # force=False: must take the move-only path
    want = w.get_overlay_rect(target, margin=2, raw=True)
    got = w.get_rect(tgt.host)
    assert got == want, (got, want)
assert tgt._applies == applies_before, "drag re-captured the whole window"
print("rapid drag uses move-only path, no capture:", applies_before)
ov._on_winevent(None, dm.EVENT_SYSTEM_MOVESIZEEND, target, 0, 0, 0, 0)
assert not tgt._dragging and tgt._drag_end_ticks > 0
# Let the short raw follow-up finish, so the failure test below compares
# frames of the same size instead of crossing a visible-edge resize.
for _ in range(3):
    ov.sync()
assert tgt._drag_end_ticks == 0
print("MOVEEND forces one final full sync with raw follow-up")

# Simulate the screen-capture failure that used to publish a WHITENESS-filled
# (all-black after inversion) bitmap.  The previous good image must survive.
good_sig = tgt._signature(tgt._w, tgt._h)
good_rect = w.get_rect(tgt.host)
real_bitblt = dm.gdi32.BitBlt

def failing_bitblt(dst, x, y, cw, ch, src, sx, sy, rop):
    if rop in (dm.SRCCOPY, dm.SRCCOPY | dm.CAPTUREBLT,
               dm.SRCINVERT, dm.SRCINVERT | dm.CAPTUREBLT):
        return 0
    return real_bitblt(dst, x, y, cw, ch, src, sx, sy, rop)

dm.gdi32.BitBlt = failing_bitblt
try:
    w.set_pos(target, -2600, -3400, 300, 200, activate=False)
    for _ in range(3):
        ov.sync()
    assert tgt._capture_failures >= 3, "capture failure was not detected"
    assert tgt._signature(tgt._w, tgt._h) == good_sig, "stale/black frame was published"
    assert w.get_rect(tgt.host) == good_rect, "overlay moved with a failed capture"
    assert tgt._hidden, "overlay should hide after repeated capture failures"
    print("7) failed capture keeps the last good frame and hides the overlay")
finally:
    dm.gdi32.BitBlt = real_bitblt

ov.sync()
assert not tgt._hidden, "overlay did not recover after capture succeeded again"
assert tgt._capture_failures == 0
assert w.get_rect(tgt.host) == w.get_overlay_rect(target, margin=2), (
    w.get_rect(tgt.host), w.get_overlay_rect(target, margin=2))
print("8) overlay recovers and realigns after capture succeeds")

# Drag-state hook: raw GetWindowRect is used while a real mouse drag is active.
ov._on_winevent(None, dm.EVENT_SYSTEM_MOVESIZESTART, target, 0, 0, 0, 0)
assert tgt._dragging, "MOVESTART did not arm drag mode"
ov._on_winevent(None, dm.EVENT_SYSTEM_MOVESIZEEND, target, 0, 0, 0, 0)
assert not tgt._dragging, "MOVEEND did not clear drag mode"
print("9) move/size bracket toggles raw-rect drag mode")

ov.stop()
proc.terminate()
proc.wait(timeout=5)
print("DARK SHAKE OK, max lag", max_lag)
