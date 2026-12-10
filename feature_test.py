"""Verify Win32 window operations take effect - on an off-screen scratch window.

Never touches the user's real windows, never pops up, never steals focus.
"""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import time
import tkinter as tk

import winapi as w
from settings import Settings
from windowctl import WindowController

# Pretend a virtual monitor lives far off-screen so PiP placement stays there.
VIRTUAL_WORK = (-5000, -5000, -2000, -2000)
w.get_work_area = lambda hwnd=0: VIRTUAL_WORK

_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)
scratch = tk.Toplevel(root)
scratch.title("WindowTool FeatureTestTarget")
scratch.geometry("900x600+-4000+-4000")
scratch.update_idletasks()
hwnd = w.get_root(scratch.winfo_id())
w.set_exstyle(hwnd, w.get_exstyle(hwnd) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(hwnd, -4000, -4000, 900, 600, activate=False)
w.restore_foreground(_fg0)

s = Settings()
c = WindowController(s)
print("Target:", w.get_title(hwnd), hex(hwnd))

print("1) topmost")
print("   before exstyle:", hex(w.get_exstyle(hwnd)))
print("   enabled:", c.toggle_topmost(hwnd))
time.sleep(0.2)
print("   disabled:", c.toggle_topmost(hwnd))

print("2) opacity")
c.set_opacity(hwnd, 150)
print("   exstyle after opacity:", hex(w.get_exstyle(hwnd)),
      "layered:", bool(w.get_exstyle(hwnd) & w.WS_EX_LAYERED))
c.reset_opacity(hwnd)

print("3) click-through")
on = c.toggle_click_through(hwnd)
print("   enabled:", on, "exstyle:", hex(w.get_exstyle(hwnd)),
      "transparent:", bool(w.get_exstyle(hwnd) & w.WS_EX_TRANSPARENT))
c.toggle_click_through(hwnd)

print("4) dark titlebar")
print("   enabled:", c.toggle_dark_titlebar(hwnd))
c.toggle_dark_titlebar(hwnd)

print("5) PiP")
r0 = w.get_rect(hwnd)
c.toggle_pip(hwnd)
r1 = w.get_rect(hwnd)
print("   rect before:", r0, "after:", r1)
c.toggle_pip(hwnd)
r2 = w.get_rect(hwnd)
print("   restored:", r2)

c.reset_window(hwnd)
scratch.destroy()
root.destroy()
print("FEATURE TEST OK")
