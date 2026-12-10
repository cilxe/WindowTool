"""Free-drag of a cropped window: maximized + multi-child-window targets."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app as appmod
import winapi as w
from settings import Settings
from windowctl import WindowController

_fg = w.get_foreground()
root = tk.Tk()
root.withdraw()
top = tk.Toplevel(root)
top.geometry("300x200+-4000+-4000")
top.update_idletasks()
hwnd = w.get_root(top.winfo_id())
w.set_exstyle(hwnd, w.get_exstyle(hwnd) |
              w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(hwnd, -4000, -4000, 300, 200, activate=False)
top.update_idletasks()
w.restore_foreground(_fg)

ctl = WindowController(Settings())
cl, ct, cw, ch = w.get_client_offset(hwnd)
crop = (cl + 10, ct + 10, cl + 110, ct + 90)
assert ctl.set_crop(hwnd, crop)

# 1) window_from_point can return 0 (desktop / crop edge): get_root must be safe.
assert w.get_root(0) == 0, "get_root(0) must return 0, not crash"
print("1) get_root(0) is safe")

# 2) A normal-size cropped window moves as a whole with SetWindowPos, and the
#    move must NOT pass width/height (SWP_NOSIZE) -- a sized move redraws the
#    DWM title bar / invisible border on cropped native windows (black lines).
before = w.get_rect(hwnd)
calls = []
old_set_pos = w.set_pos
w.set_pos = lambda h, x, y, ww=None, hh=None, **kw: (
    calls.append((h, x, y, ww, hh)) or old_set_pos(h, x, y, ww, hh, **kw))
try:
    assert ctl.move_window_by(hwnd, 30, 20)
finally:
    w.set_pos = old_set_pos
assert calls and calls[-1][3] is None and calls[-1][4] is None, \
    "move must be NOSIZE (no width/height), got %r" % (calls,)
after = w.get_rect(hwnd)
assert (after[0] - before[0], after[1] - before[1]) == (30, 20), \
    (before, after)
assert ctl.state(hwnd).crop_client_rect == (10, 10, 110, 90), \
    ctl.state(hwnd).crop_client_rect
print("2) whole window moved by (30, 20) with SWP_NOSIZE; crop unchanged")

# Move back so the crop box is at the known screen position again.
w.set_pos(hwnd, -4000, -4000, 300, 200, activate=False)
top.update_idletasks()

# 3) Hit detection: a child HWND whose GA_ROOT is the cropped top-level window
#    must start the drag (Notepad++ / Explorer are multi-child windows).
class FakePanel:
    _closing = False
    _crop_drag = None
    settings = ctl.settings
    controller = ctl
    after = lambda self, *a: None

panel = FakePanel()
poll = appmod.MainWindow._poll_crop_drag.__get__(panel)
panel._poll_crop_drag = poll
old = (w.get_cursor_pos, w.get_async_key_state, w.get_pid,
       w.window_from_point, w.get_root)
keys = {0x01: 0x8000, 0x11: 0x8000, 0x12: 0x8000}
# Mouse inside the clipped region: current client origin + canonical crop + 2.
_r = w.get_rect(hwnd)
_cacl, _cact, _, _ = w.get_client_offset(hwnd)
_cbox = ctl.state(hwnd).crop_client_rect
pos = [_r[0] + _cacl + _cbox[0] + 2, _r[1] + _cact + _cbox[1] + 2]
w.get_cursor_pos = lambda: (pos[0], pos[1])
w.get_async_key_state = lambda vk: keys.get(vk, 0)
w.get_pid = lambda h: 999 if h in (hwnd, 0x1234) else 0
w.window_from_point = lambda x, y: 0x1234       # a nested child window
w.get_root = lambda h: hwnd if h == 0x1234 else (h or 0)
try:
    poll()
    assert panel._crop_drag == (hwnd, pos[0], pos[1]), \
        (panel._crop_drag, w.get_rect(hwnd))
finally:
    (w.get_cursor_pos, w.get_async_key_state, w.get_pid,
     w.window_from_point, w.get_root) = old
print("3) child-window hit resolves to target; drag starts")

# 4) Even if hit-testing misses entirely (window_from_point -> 0 / another
#    process), a click inside a visible crop region must still start a drag.
panel._crop_drag = None
old = (w.get_cursor_pos, w.get_async_key_state, w.get_pid,
       w.window_from_point, w.get_root)
w.get_cursor_pos = lambda: (pos[0], pos[1])
w.get_async_key_state = lambda vk: keys.get(vk, 0)
w.get_pid = lambda h: 999 if h == hwnd else 0
w.window_from_point = lambda x, y: 0
w.get_root = lambda h: (h or 0)
try:
    poll()
    assert panel._crop_drag == (hwnd, pos[0], pos[1]), \
        (panel._crop_drag, w.get_rect(hwnd))
finally:
    (w.get_cursor_pos, w.get_async_key_state, w.get_pid,
     w.window_from_point, w.get_root) = old
print("4) empty hit-test still starts drag from crop-region geometry")

ctl.clear_crop(hwnd)
for child in list(root.winfo_children()):
    child.destroy()
root.destroy()
print("DRAG TEST OK")
