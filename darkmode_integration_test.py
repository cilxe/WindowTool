"""Integration test: UI button toggles the dark overlay and labels update."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"  # keep test window off the desktop

import sys
import time
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app as appmod
import winapi as w

# Scratch target window, mapped completely off-screen: no visible popup and
# no foreground focus change during the test.
_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)
scratch = tk.Toplevel(root)
scratch.title("DarkTestTarget")
scratch.geometry("300x200+-2000+-2000")
scratch.update_idletasks()
target = w.get_root(scratch.winfo_id())
w.set_exstyle(target, w.get_exstyle(target) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(target, -2000, -2000, 300, 200, activate=False)
w.restore_foreground(_fg0)

win = appmod.MainWindow()
win.update()


def select_scratch():
    """MainWindow hides same-process windows; re-add scratch after refresh()."""
    win.refresh()
    win._window_ids.append(target)
    win.listbox.insert("end", "DarkTestTarget")
    win.listbox.selection_clear(0, "end")
    win.listbox.selection_set(len(win._window_ids) - 1)
    win._paint_selection()
    win._update_action_labels()


select_scratch()
sel_idx = win.listbox.curselection()[0]
assert win.listbox.itemcget(sel_idx, "background") == "#2f6fe0", (
    "selected row lost its forced background",
    win.listbox.itemcget(sel_idx, "background"))
print("selected row keeps highlight after refresh")
print("button initial:", win.action_buttons["dark"].cget("text"))
win._action("dark")
select_scratch()
print("after enable: active=", win.dark.is_active_for(target),
      "button=", win.action_buttons["dark"].cget("text"))
assert win.dark.is_active_for(target)
assert win.action_buttons["dark"].cget("text") == "取消暗黑界面"
win.update()
time.sleep(0.3)
win._poll_dark()

win._action("dark")
select_scratch()
print("after disable: active=", win.dark.is_active_for(target),
      "button=", win.action_buttons["dark"].cget("text"))
assert not win.dark.is_active_for(target)

# dark and dim are mutually exclusive on the same window
select_scratch()
win._action("dim")
select_scratch()
assert win.dim.is_active_for(target)
win._action("dark")
select_scratch()
assert win.dark.is_active_for(target)
assert not win.dim.is_active_for(target)
win._action("dim")
select_scratch()
assert win.dim.is_active_for(target)
assert not win.dark.is_active_for(target)
print("dark/dim mutual exclusion: OK")

# toggle on then emergency reset must clear it
win._action("dark")
assert win.dark.is_active_for(target)
win._emergency_reset()
assert not win.dark.available
assert not win.dim.available
print("emergency reset cleared dark mode")

win._quit()
scratch.destroy()
root.destroy()
print("INTEGRATION OK")
