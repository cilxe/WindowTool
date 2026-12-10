"""Multi-window dark mode + crop + button-state test (fully off-screen)."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app as appmod
import darkmode as dm
import winapi as w
from settings import Settings
from windowctl import WindowController

VIRTUAL_WORK = (-5000, -5000, -2000, -2000)
w.get_work_area = lambda hwnd=0: VIRTUAL_WORK

_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)


def make_window(title):
    win = tk.Toplevel(root)
    win.title(title)
    win.geometry("300x200+-4000+-4000")
    win.update_idletasks()
    hwnd = w.get_root(win.winfo_id())
    w.set_exstyle(hwnd, w.get_exstyle(hwnd) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
    w.set_pos(hwnd, -4000, -4000, 300, 200, activate=False)
    win.update_idletasks()
    w.restore_foreground(_fg0)
    return hwnd


h1, h2 = make_window("DarkOne"), make_window("DarkTwo")
ov = dm.DarkModeOverlay()
assert ov.toggle_for(h1)
assert ov.toggle_for(h2), "second window could not get dark overlay"
assert ov.available and len(ov.targets) == 2
assert ov.targets[h1].host != ov.targets[h2].host
ov.sync()
assert ov.is_active_for(h1) and ov.is_active_for(h2)
print("1) dark mode active on two windows:", ov.active_hwnds())

ov.stop(h1)
assert not ov.is_active_for(h1) and ov.is_active_for(h2), "stop(hwnd) killed both"
ov.sync()
print("2) stopping one keeps the other active:", ov.active_hwnds())
ov.stop()
assert not ov.available

# Crop via window region.  Coordinates are window-relative and must live in
# the client area (the selector spans GetWindowRect, but the frame is clamped
# off so native apps keep their original painting surface).
controller = WindowController(Settings())
cl, ct, cw, ch = w.get_client_offset(h2)
crop = (cl + 10, ct + 10, cl + 150, ct + 120)
assert not w.has_window_region(h2)
assert controller.set_crop(h2, crop)
assert w.has_window_region(h2)
assert controller.state(h2).crop
assert controller.state(h2).crop_client_rect == (10, 10, 150, 120), \
    controller.state(h2).crop_client_rect
print("3) crop applied, region active")

# Clear must restore the full window (NULL region == no region).
assert controller.clear_crop(h2)
assert not w.has_window_region(h2), "clear did not remove window region"
assert not controller.state(h2).crop
print("4) crop cleared, full window restored")

# UI labels / active background.
win = appmod.MainWindow()
win.update()
win._window_ids.append(h2)
win.listbox.insert("end", "DarkTwo")
win.listbox.selection_clear(0, "end")
win.listbox.selection_set(len(win._window_ids) - 1)

assert win.dark.toggle_for(h2)  # UI reads its own manager
assert win.controller.set_crop(h2, crop)
win._update_action_labels()
dark_btn = win.action_buttons["dark"]
crop_btn = win.action_buttons["crop"]
assert dark_btn.cget("text") == "取消暗黑界面"
assert crop_btn.cget("text") == "取消裁剪"
assert dark_btn.cget("bg") == win.ACTIVE_BG
assert crop_btn.cget("bg") == win.ACTIVE_BG
print("5) active buttons flip text and get highlight background")

win.controller.clear_crop(h2)
win.dark.stop()
win._update_action_labels()
assert dark_btn.cget("text") == "暗黑界面"
assert crop_btn.cget("text") == "裁剪"
assert dark_btn.cget("bg") == "white"
print("6) inactive buttons return to normal text/background")

# Auto-refresh poll must invoke refresh when the panel is visible.
calls = []
real_refresh = win.refresh
win.refresh = lambda: calls.append(1)
win.winfo_viewable = lambda: True
win._poll_refresh()
assert calls, "auto-refresh did not call refresh()"
win.refresh = real_refresh
print("7) 3s auto-refresh poll calls refresh()")

# Refresh should select the window under the cursor (without focus changes).
if len(win._window_ids) >= 2:
    first, second = win._window_ids[0], win._window_ids[1]
    win.listbox.selection_clear(0, "end")
    win.listbox.selection_set(1)
    old_cursor, old_point = w.get_cursor_pos, w.window_from_point
    w.get_cursor_pos = lambda: (0, 0)
    w.window_from_point = lambda x, y: first
    try:
        win.refresh()
        assert win._selected_hwnd() == first, "cursor window was not selected"
    finally:
        w.get_cursor_pos, w.window_from_point = old_cursor, old_point
    print("8) refresh selects the window under the mouse cursor")

# Overlay follows target Z-order; a window in front stays in front.
import ctypes
u = ctypes.windll.user32
u.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
u.GetWindow.restype = ctypes.c_void_p
sheet = tk.Toplevel(root)
sheet.geometry("200x100+-4500+-4000")
sheet.update_idletasks()
sh = w.get_root(sheet.winfo_id())
w.set_exstyle(sh, w.get_exstyle(sh) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(sh, -4500, -4000, 200, 100, activate=False)
w.restore_foreground(_fg0)
assert w.follow_target_zorder(sh, h2)
above = int(u.GetWindow(h2, 3))
assert above == sh, (above, sh)
assert not w.is_topmost(sh)
print("9) dim-style overlay follows target Z-order")

win._quit()
for child in list(root.winfo_children()):
    child.destroy()
root.destroy()
print("MULTI CROP OK")
