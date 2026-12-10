"""Double-click can both set and clear topmost on an off-screen window."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import tkinter as tk
import types

import app as appmod
import winapi as w

w.get_work_area = lambda hwnd=0: (-5000, -5000, 5000, 5000)
_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)
scratch = tk.Toplevel(root)
scratch.title("WindowTool ToggleTarget")
scratch.geometry("300x200+-4000+-4000")
scratch.update_idletasks()
target = w.get_root(scratch.winfo_id())
w.set_exstyle(target, w.get_exstyle(target) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(target, -4000, -4000, 300, 200, activate=False)
w.restore_foreground(_fg0)

win = appmod.MainWindow()
_real_own = win._own_hwnds
win._own_hwnds = lambda: _real_own() - {target}
win.refresh()
win._window_ids.append(target)
win.listbox.insert("end", "WindowTool ToggleTarget")
idx = len(win._window_ids) - 1
win.listbox.selection_clear(0, "end")
win.listbox.selection_set(idx)

print("initial topmost:", win.controller.state(target).topmost)
def select():
    win._window_ids.append(target)
    win.listbox.insert("end", "WindowTool ToggleTarget")
    win.listbox.selection_clear(0, "end")
    win.listbox.selection_set(len(win._window_ids) - 1)


# The hidden test window has no real listbox layout: bbox()/nearest() are
# meaningless, so force nearest() to the row we just injected.
ev = types.SimpleNamespace(y=20)
win.listbox.nearest = lambda y: max(0, len(win._window_ids) - 1)

select()
win._on_double_click(ev)
select()  # refresh() rebuilt the list; restore our injected row
st1 = win.controller.state(target).topmost
sel1 = win._selected_hwnd()
print("after 1st double-click: topmost=", st1, "selection kept=", sel1 == target)

select()
win._on_double_click(ev)
select()
st2 = win.controller.state(target).topmost
sel2 = win._selected_hwnd()
print("after 2nd double-click: topmost=", st2, "selection kept=", sel2 == target)

errors = []
if not st1:
    errors.append("first double-click did not pin")
if st2:
    errors.append("second double-click did not unpin")
if sel2 != target:
    errors.append("selection lost after refresh")
print("actual topmost flag cleared:", not w.is_topmost(target))
if w.is_topmost(target):
    errors.append("actual window still pinned")

win._quit()
scratch.destroy()
root.destroy()
print("RESULT:", "FAIL " + "; ".join(errors) if errors else "ALL PASS")
if errors:
    raise SystemExit(1)
