"""Click-through toggles off reliably, even when state is desynced.

Uses an off-screen scratch window only; never touches the user's windows.
"""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import tkinter as tk

import app as appmod
import winapi as w

w.get_work_area = lambda hwnd=0: (-5000, -5000, 5000, 5000)
_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)
scratch = tk.Toplevel(root)
scratch.title("WindowTool ClickThroughTarget")
scratch.geometry("200x150+-4000+-4000")
scratch.update_idletasks()
t = w.get_root(scratch.winfo_id())
w.set_exstyle(t, w.get_exstyle(t) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(t, -4000, -4000, 200, 150, activate=False)
w.restore_foreground(_fg0)

win = appmod.MainWindow()
win.update()
# The scratch window belongs to this process; treat it as an external target
# so the hotkey path selects it instead of skipping it as "our own window".
_real_own = win._own_hwnds
win._own_hwnds = lambda: _real_own() - {t}
errors = []


def select():
    win._window_ids.append(t)
    win.listbox.insert("end", "WindowTool ClickThroughTarget")
    win.listbox.selection_clear(0, "end")
    win.listbox.selection_set(len(win._window_ids) - 1)
    win._update_action_labels()


select()
# 1) on then off
win._action("click")
on1 = w.is_click_through(t)
select()
win._action("click")
off1 = w.is_click_through(t)
print("1) on/off:", on1, "->", off1)
if not on1 or off1:
    errors.append("basic toggle failed")

# 2) desync: style ON but saved state OFF -> one click must turn it OFF
w.set_click_through(t, True)
win.controller.state(t).click_through = False
select()
label_before = win.action_buttons["click"].cget("text")
win._action("click")
off2 = w.is_click_through(t)
print("2) desync recovery:", label_before, "-> off =", not off2)
if off2:
    errors.append("desync click-through could not be cancelled")

# 3) hotkey path also clears it
w.set_click_through(t, True)
select()
win._on_hotkey(6)  # click-through hotkey
off3 = w.is_click_through(t)
print("3) hotkey toggle clears:", not off3)
if off3:
    errors.append("hotkey could not cancel click-through")

win._emergency_reset()
win._quit()
scratch.destroy()
root.destroy()
print("RESULT:", "FAIL " + "; ".join(errors) if errors else "ALL PASS")
if errors:
    raise SystemExit(1)
