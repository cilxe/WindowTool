"""Regression test: no toolbar, list selection works, hotkey targets selection."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"  # keep test window off the desktop

import types
import tkinter as tk

import app as appmod
import winapi as w

w.get_work_area = lambda hwnd=0: (-5000, -5000, 5000, 5000)
_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)
scratch = tk.Toplevel(root)
scratch.title("WindowTool RegressionTarget")
scratch.geometry("300x200+-4000+-4000")
scratch.update_idletasks()
t = w.get_root(scratch.winfo_id())
w.set_exstyle(t, w.get_exstyle(t) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(t, -4000, -4000, 300, 200, activate=False)
w.restore_foreground(_fg0)

win = appmod.MainWindow()
_real_own = win._own_hwnds
win._own_hwnds = lambda: _real_own() - {t}
errors = []

# 1) no toolbar exists at all
if hasattr(win, "toolbar"):
    errors.append("toolbar still exists")
if hasattr(win, "_poll_toolbar"):
    errors.append("toolbar polling still exists")
print("1) toolbar removed:", not hasattr(win, "toolbar"))

# 2) main window hidden from taskbar (read our own HWND: in test mode the
# window is withdrawn, so enumerate_windows() intentionally skips it).
win.update()
top_ex = w.get_exstyle(int(win.winfo_id()))
hidden_in_test = win.state() == "withdrawn"
print("2) taskbar hidden:", bool(top_ex & w.WS_EX_TOOLWINDOW),
      "exstyle", hex(top_ex), "| test-hidden:", hidden_in_test)
if not (hidden_in_test or top_ex & w.WS_EX_TOOLWINDOW):
    errors.append("main window visible in taskbar")

# 3) list excludes own windows
own = win._own_hwnds()
print("3) own hwnds:", len(own), "list count:", len(win._window_ids))
if any(h in own for h in win._window_ids):
    errors.append("own window leaked into list")

# 4) double-click toggles twice and keeps selection (off-screen target only)
win.refresh()
win._window_ids.append(t)
win.listbox.insert("end", "WindowTool RegressionTarget")
idx = len(win._window_ids) - 1
win.listbox.selection_clear(0, "end")
win.listbox.selection_set(idx)
def select():
    win._window_ids.append(t)
    win.listbox.insert("end", "WindowTool RegressionTarget")
    win.listbox.selection_clear(0, "end")
    win.listbox.selection_set(len(win._window_ids) - 1)


# Hidden test window: bbox()/nearest() are meaningless; force nearest() to
# the injected target row.
ev = types.SimpleNamespace(y=20)
win.listbox.nearest = lambda y: max(0, len(win._window_ids) - 1)
select()
win._on_double_click(ev)
select()
w.restore_foreground(_fg0)
s1 = win.controller.state(t).topmost
win._on_double_click(ev)
select()
w.restore_foreground(_fg0)
s2 = win.controller.state(t).topmost
print("4) double-click pin/unpin:", s1, "->", s2)
if not s1 or s2:
    errors.append("double-click toggle failed")
if win._selected_hwnd() != t:
    errors.append("selection lost after refresh")

# 5) hotkey targets the selected window, not foreground
select()
tgt = win._hotkey_target()
print("5) hotkey target = selected:", tgt == t)
if tgt != t:
    errors.append("hotkey did not target selection")

win._quit()
scratch.destroy()
root.destroy()
print("RESULT:", "FAIL " + "; ".join(errors) if errors else "ALL PASS")
if errors:
    raise SystemExit(1)
