"""Dark overlay follow/occlusion test - all windows stay off-screen.

Verifies:
  * overlay rect follows the target when it moves, even when pixels are static
  * overlay is immediately above the target, not permanently topmost
  * a window above the target stays above the overlay (no darkened overlap)
  * overlay is hidden while the target is minimized
No window is mapped on the visible desktop and no foreground focus is stolen.
"""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import ctypes
import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import darkmode as dm
import winapi as w

GW_HWNDPREV = 3
user32 = ctypes.windll.user32
user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
user32.GetWindow.restype = ctypes.c_void_p

_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)

target = tk.Toplevel(root)
target.geometry("300x200+-2000+-2000")
target.update_idletasks()
th = w.get_root(target.winfo_id())
w.set_exstyle(th, w.get_exstyle(th) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(th, -2000, -2000, 300, 200, activate=False)
target.update_idletasks()
w.restore_foreground(_fg0)

# Let the off-screen coordinates pass through the work-area clamp so the
# movement test can use negative coordinates without appearing on the desktop.
w.get_work_area = lambda hwnd=0: (-5000, -5000, 5000, 5000)

ov = dm.DarkModeOverlay()
assert ov.toggle_for(th), "dark overlay did not enable"
tgt = ov.targets[th]
r1 = w.get_overlay_rect(th, margin=2)
ov.sync()
assert tgt._last_rect == r1, (tgt._last_rect, r1)
assert w.get_rect(tgt.host) == r1, (w.get_rect(tgt.host), r1)
print("1) initial rect:", r1)

# Move far off-screen; pixels in the new location are identical desktop
# background, but the overlay must still follow the new rectangle.
w.set_pos(th, -1500, -1500, 300, 200, activate=False)
target.update_idletasks()
r2 = w.get_overlay_rect(th, margin=2)
assert r2 != r1, (r1, r2)
ov.sync()
assert tgt._last_rect == r2, (tgt._last_rect, r2)
assert w.get_rect(tgt.host) == r2, (w.get_rect(tgt.host), r2)
print("2) moved rect:", r2, "followed OK")

# A second window above the target must stay above the overlay.
other = tk.Toplevel(root)
other.geometry("200x100+-3000+-3000")
other.update_idletasks()
oh = w.get_root(other.winfo_id())
w.set_exstyle(oh, w.get_exstyle(oh) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(oh, -3000, -3000, 200, 100, activate=False)
w.restore_foreground(_fg0)
w.set_topmost(oh, True)
ov.sync()
above = int(user32.GetWindow(th, GW_HWNDPREV))
assert above == tgt.host, ("overlay not directly above target", above, tgt.host)
assert not w.is_topmost(tgt.host), "overlay must not be permanently topmost"
seen, cur = False, above
for _ in range(5000):  # desktop may have many topmost windows
    if cur == oh:
        seen = True
        break
    nxt = int(user32.GetWindow(cur, GW_HWNDPREV))
    if not nxt or nxt == cur:
        break
    cur = nxt
assert seen, "window above target is not above the overlay"
print("3) z-order: overlay directly above target, other window above overlay")

w.show_window(th, w.SW_MINIMIZE)
ov.sync()
assert tgt._hidden, "overlay not hidden when target minimized"
w.show_window(th, w.SW_RESTORE)
ov.sync()
assert not tgt._hidden, "overlay not restored when target comes back"
print("4) minimize hides overlay, restore shows it")

ov.stop()
assert not ov.available
for child in root.winfo_children():
    child.destroy()
root.destroy()
print("DARK MOVE OK")
