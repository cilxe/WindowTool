"""Self-test for the ctypes Win32 layer - read-only, no popups, no focus change."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import tkinter as tk

import winapi as w
from settings import Settings
from windowctl import WindowController

print("Windows:", w.IS_WINDOWS)
wins = w.enumerate_windows()
print(f"Visible windows: {len(wins)}")
for info in wins[:8]:
    print(f"  0x{info.hwnd:08X}  {info.title[:52]!r}  class={info.class_name}")

s = Settings.load()
c = WindowController(s)
print("Settings file exists:", s.__class__.__name__)

# Use our own off-screen window for state reads; never touch a real window.
_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)
scratch = tk.Toplevel(root)
scratch.title("WindowTool SelfTestTarget")
scratch.geometry("200x150+-4000+-4000")
scratch.update_idletasks()
hwnd = w.get_root(scratch.winfo_id())
w.set_exstyle(hwnd, w.get_exstyle(hwnd) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(hwnd, -4000, -4000, 200, 150, activate=False)
w.restore_foreground(_fg0)
st = c.state(hwnd)
print("State for test window:", st.title, "opacity", st.opacity)
print("Foreground window:", hex(w.get_foreground()))
scratch.destroy()
root.destroy()
print("SELFTEST OK")
