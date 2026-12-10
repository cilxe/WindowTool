"""Regression test for PiP placement - windows stay on a virtual off-screen monitor.

Covers the original Explorer bug: a window with a minimum size larger than the
requested PiP size must still land fully inside the usable area and restore.
No real window is mapped on the visible desktop and no focus is stolen.
"""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import time
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import winapi as w
from settings import Settings
from windowctl import WindowController

# Pretend the target lives on a large monitor located entirely off-screen.
VIRTUAL_WORK = (-5000, -5000, -2000, -2000)
w.get_work_area = lambda hwnd=0: VIRTUAL_WORK

_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)


def make_window(title, width=900, height=600, minsize=(480, 304)):
    win = tk.Toplevel(root)
    win.title(title)
    win.geometry(f"{width}x{height}+-4000+-4000")
    if minsize:
        win.wm_minsize(*minsize)
    win.update_idletasks()
    hwnd = w.get_root(win.winfo_id())
    w.set_exstyle(hwnd, w.get_exstyle(hwnd) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
    w.set_pos(hwnd, -4000, -4000, width, height, activate=False)
    win.update_idletasks()
    w.restore_foreground(_fg0)
    return hwnd


def check(hwnd, label, controller):
    before = w.get_rect(hwnd)
    controller.toggle_pip(hwnd)
    time.sleep(0.3)
    after = w.get_rect(hwnd)
    l, t, r, b = w.get_work_area(hwnd)
    inside = after[0] >= l and after[1] >= t and after[2] <= r and after[3] <= b
    print(f"{label}: before={before} pip={after} work={(l, t, r, b)} inside={inside}")
    assert inside, f"{label} is not fully inside the usable screen area"
    controller.toggle_pip(hwnd)
    time.sleep(0.3)
    restored = w.get_rect(hwnd)
    print(f"{label}: restored={restored} maximized={w.is_maximized(hwnd)}")
    assert restored == before, f"{label} did not restore its original rect"


controller = WindowController(Settings())

notepad = make_window("PipTestNotepad", minsize=None)
check(notepad, "Notepad", controller)

# Explorer-like window: minimum size forces a larger real rect than requested.
explorer = make_window("PipTestExplorer", minsize=(480, 304))
check(explorer, "Explorer", controller)

for child in list(root.winfo_children()):
    child.destroy()
root.destroy()
print("ALL OK")
