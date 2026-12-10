"""Verify dim overlay click-through on FIRST activation.

All windows are hidden / off-screen; no popups, no focus changes.
"""
import ctypes
import os
import sys
import tkinter as tk

os.environ["WINTOOL_TEST_HIDDEN"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app as appmod
import winapi as w

# Let the off-screen scratch target keep a real overlay rect; never map it
# onto the visible desktop.
w.get_work_area = lambda hwnd=0: (-5000, -5000, 5000, 5000)

u = ctypes.windll.user32

# Create a fake target window OFF-SCREEN (invisible, never focused)
_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)
target = tk.Toplevel(root)
target.overrideredirect(True)
target.geometry("200x150+-4000+-4000")  # mapped, but far off-screen
target.update_idletasks()
target.deiconify()
target.update_idletasks()
target_hwnd = w.get_root(int(target.winfo_id()))
w.set_exstyle(target_hwnd, w.get_exstyle(target_hwnd) |
              w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(target_hwnd, -4000, -4000, 200, 150, activate=False)
w.restore_foreground(_fg0)
print("target hwnd (off-screen):", target_hwnd)

# Build the real app window (hidden via WINTOOL_TEST_HIDDEN)
app = appmod.MainWindow()
dim = app.dim

# FIRST activation on the first window - this is what used to fail
print("first toggle:", dim.toggle_for(target_hwnd))
overlay = dim.window_for(target_hwnd)
assert overlay is not None, "no dim window created for target"
# emulate the tick that runs right after
overlay._sync()
overlay.update_idletasks()
overlay._sync()

real_top = overlay._winid()
ex = w.get_exstyle(real_top)
click_through = bool(ex & w.WS_EX_TRANSPARENT)
layered = bool(ex & w.WS_EX_LAYERED)
print("overlay real top HWND:", real_top)
print("exstyle:", hex(ex))
print("click-through on real top:", click_through, "| layered:", layered)
print("tracked hwnd:", overlay._clickthrough_hwnd)

assert real_top != int(overlay.winfo_id()), "GA_ROOT should differ from winfo_id after mapping"
assert click_through, "FIRST activation failed to apply click-through!"
assert layered, "overlay not layered"

# stop cleanly
dim.stop(target_hwnd)
app._quit()
target.destroy()
root.destroy()
print("VERIFY OK: first dim activation applies click-through correctly")
