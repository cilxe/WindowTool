"""Test: dark action toggles the full-window overlay on an off-screen target.

Never touches the user's real windows; no popups, no focus changes.
"""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import ctypes
from ctypes import wintypes
import tkinter as tk

import app as appmod
import winapi as w

# Suppress the informational popup that the old dark-titlebar path used.
appmod.messagebox.showinfo = lambda *a, **k: None

w.get_work_area = lambda hwnd=0: (-5000, -5000, 5000, 5000)

_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)
target = tk.Toplevel(root)
target.title("WindowTool DarkTestTarget")
target.geometry("300x200+-4000+-4000")
target.update_idletasks()
t = w.get_root(target.winfo_id())
w.set_exstyle(t, w.get_exstyle(t) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(t, -4000, -4000, 300, 200, activate=False)
w.restore_foreground(_fg0)

win = appmod.MainWindow()
win.update()
errors = []

def select_target():
    # _action() refreshes the list, so re-inject and re-select each time.
    win._window_ids.append(t)
    win.listbox.insert("end", "WindowTool DarkTestTarget")
    win.listbox.selection_clear(0, "end")
    win.listbox.selection_set(len(win._window_ids) - 1)
    win._update_action_labels()

select_target()

# 1) the button flips the full-window overlay, not the old dark titlebar
win._action("dark")
after_on = win.dark.is_active_for(t)
select_target()
label_on = win.action_buttons["dark"].cget("text")
win._action("dark")
after_off = win.dark.is_active_for(t)
print("1) dark overlay toggle:", after_on, "->", after_off, "| label on:", label_on)
if not (after_on and not after_off and label_on == "取消暗黑界面"):
    errors.append("dark overlay toggle failed")

# 2) DWM attribute still works when explicitly requested
dwm = ctypes.windll.dwmapi
dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                      wintypes.LPCVOID, wintypes.DWORD]
dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                      wintypes.LPVOID, wintypes.DWORD]
w.set_dark_titlebar(t, True)
val = ctypes.c_int(-1)
dwm.DwmGetWindowAttribute(t, 20, ctypes.byref(val), ctypes.sizeof(val))
print("2) DWM attr readback:", val.value)
if val.value != 1:
    errors.append("DWM dark attribute not applied")
w.set_dark_titlebar(t, False)

# 3) custom-titlebar detection is read-only
chrome = [i for i in w.enumerate_windows() if i.class_name == "Chrome_WidgetWin_1"]
detected = bool(chrome) and w.has_custom_titlebar(chrome[0].hwnd)
print("3) custom titlebar detected for Electron/Chrome:", detected)
if chrome and not detected:
    errors.append("custom titlebar detection failed")

win._emergency_reset()
win._quit()
target.destroy()
root.destroy()
print("RESULT:", "FAIL " + "; ".join(errors) if errors else "ALL PASS")
if errors:
    raise SystemExit(1)
