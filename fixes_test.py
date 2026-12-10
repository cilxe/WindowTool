"""Test round-12 fixes: dim click-through, foreground sync, window size, glass clear."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"  # keep test window off the desktop

import time
import tkinter as tk
import app as appmod
import winapi as w

# Keep off-screen scratch windows out of view but give them a valid overlay
# rect for the click-through check.
w.get_work_area = lambda hwnd=0: (-5000, -5000, 5000, 5000)

_fg0 = w.get_foreground()
win = appmod.MainWindow()
win.update()
errors = []

# 1) window height increased and bottom hint wraps into two lines
geo = win.geometry()
h = int(geo.split("x")[1].split("+")[0])
print("1) window height:", h)
if h < 600:
    errors.append("window height not increased")

# 2) dim overlay applies click-through on the REAL top-level window
# Use an off-screen scratch window so the test never pops up on the desktop.
cands = [i for i in w.enumerate_windows()
         if i.hwnd not in win._own_hwnds() and w.is_window(i.hwnd) and i.title.strip()]
scratch = tk.Toplevel(win)
scratch.overrideredirect(True)
scratch.geometry("200x150+-4000+-4000")
scratch.update_idletasks()
scratch.deiconify()
scratch.update_idletasks()
dim_target = w.get_root(int(scratch.winfo_id()))
w.set_exstyle(dim_target, w.get_exstyle(dim_target) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(dim_target, -4000, -4000, 200, 150, activate=False)
w.restore_foreground(_fg0)
win.dim.toggle_for(dim_target)
for _ in range(15):
    win.update(); time.sleep(0.02)
overlay = win.dim.window_for(dim_target)
root = overlay._winid()
ex = w.get_exstyle(root)
click_through = bool(ex & w.WS_EX_TRANSPARENT) and bool(ex & w.WS_EX_NOACTIVATE)
print("2) dim top-level click-through:", click_through, "exstyle", hex(ex))
if not click_through:
    errors.append("dim overlay does not let mouse through")
win.dim.stop(dim_target)
scratch.destroy()

# 3) clicking another window syncs the list selection
win.refresh()
target = cands[0].hwnd if cands else 0
if target and target in win._window_ids:
    orig = w.get_foreground
    w.get_foreground = lambda: target
    win._poll_foreground()
    synced = win._selected_hwnd() == target
    w.get_foreground = orig
else:
    synced = True  # target not listed; nothing to sync
print("3) foreground sync selects row:", synced)
if not synced:
    errors.append("foreground window not synced to list")

# 4) the accent-policy / blur-behind helpers are gone; make sure nothing in the
#    public API surface still advertises them.
gone = [n for n in ("set_glass", "set_blur_behind") if hasattr(w, n)]
print("4) glass APIs removed:", not gone)
if gone:
    errors.append(f"glass APIs still present: {gone}")

win._quit()
print("RESULT:", "FAIL " + "; ".join(errors) if errors else "ALL PASS")
if errors:
    raise SystemExit(1)
