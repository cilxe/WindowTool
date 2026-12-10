"""Crop must strip the DWM frame WITHOUT moving the painted client area.

Two independent bugs are guarded here:

* Keeping WS_CAPTION / WS_THICKFRAME makes DWM draw a title bar and a ring of
  black lines around a cropped native window.  The styles must be removed.
* Simply removing the styles enlarges the client area, but native apps keep
  painting to their old client rect.  The exposed top strip is then unpainted
  and shows the desktop (text looks "dyed" the wallpaper colour).  Therefore
  the window must be resized so its CLIENT rectangle in screen coordinates is
  exactly the same as before the style change.

Both were verified pixel-by-pixel on a real Notepad window.
"""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import winapi as w
from settings import Settings
from windowctl import WindowController

fg = w.get_foreground()
root = tk.Tk(); root.withdraw()
top = tk.Toplevel(root)
top.geometry("400x300+-4000+-4000")
top.update_idletasks()
hwnd = w.get_root(top.winfo_id())
w.set_exstyle(hwnd, w.get_exstyle(hwnd) |
              w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(hwnd, -4000, -4000, 400, 300, activate=False)
top.update_idletasks()
w.restore_foreground(fg)

orig_style = w.get_style(hwnd)
frame_style = orig_style | w.WS_CAPTION | w.WS_THICKFRAME
w.set_style(hwnd, frame_style)
w.refresh_style(hwnd)
assert w.get_style(hwnd) & w.WS_CAPTION
print("1) test window has caption + thick frame")

ctl = WindowController(Settings())
cl, ct, cw, ch = w.get_client_offset(hwnd)
l, t, _, _ = w.get_rect(hwnd)
client_screen = (l + cl, t + ct, cw, ch)

raw = (0, 0, 200, 160)  # a selection drawn over GetWindowRect, incl. caption
assert ctl.set_crop(hwnd, raw)
assert w.has_window_region(hwnd)
style_cropped = w.get_style(hwnd)
assert not (style_cropped & w.WS_FRAME_MASK), \
    "crop must strip DWM frame styles: %s" % hex(style_cropped)
print("2) crop stripped DWM frame styles")

acl, act, acw, ach = w.get_client_offset(hwnd)
al, at, _, _ = w.get_rect(hwnd)
assert (al + acl, at + act, acw, ach) == client_screen, \
    ((al + acl, at + act, acw, ach), client_screen)
print("3) client rectangle unchanged in screen coordinates")
assert ctl.state(hwnd).crop_client_rect == (0, 0, min(200, cw) - cl,
                                             min(160, ch) - ct), \
    ctl.state(hwnd).crop_client_rect
print("4) canonical crop stored in client-relative coordinates")

# Repeated crop must not lose the saved original style.
assert ctl.set_crop(hwnd, (cl + 5, ct + 5, cl + 105, ct + 95))
assert not (w.get_style(hwnd) & w.WS_FRAME_MASK)
print("5) repeated crop keeps frame stripped")

# Clear: styles and client geometry restored exactly.
assert ctl.clear_crop(hwnd)
assert not w.has_window_region(hwnd)
assert w.get_style(hwnd) == frame_style, \
    (hex(w.get_style(hwnd)), hex(frame_style))
rcl, rct, rcw, rch = w.get_client_offset(hwnd)
rl, rt, _, _ = w.get_rect(hwnd)
assert (rl + rcl, rt + rct, rcw, rch) == client_screen, \
    ((rl + rcl, rt + rct, rcw, rch), client_screen)
print("6) clear_crop restored styles and client geometry")

ctl.clear_crop(hwnd)
top.destroy(); root.destroy()
print("FRAME TEST OK")
