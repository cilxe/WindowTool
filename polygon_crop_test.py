"""Freehand (hand-drawn line) crop test: off-screen, no popup / focus steal."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import tempfile
import tkinter as tk
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app as appmod
import settings as settings_mod
import winapi as w
from settings import Settings
from windowctl import WindowController

_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)

win = tk.Toplevel(root)
win.title("CropTarget")
win.geometry("300x200+-4000+-4000")
win.update_idletasks()
hwnd = w.get_root(win.winfo_id())
w.set_exstyle(hwnd, w.get_exstyle(hwnd) |
              w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(hwnd, -4000, -4000, 300, 200, activate=False)
win.update_idletasks()
w.restore_foreground(_fg0)

ctl = WindowController(Settings())
# Crop coords must be inside the client area (test window client is ~ (9,38,282,153)).
cl, ct, cw, ch = w.get_client_offset(hwnd)
points = [(cl + 10, ct + 10), (cl + cw - 10, ct + 10),
          (cl + cw // 2, ct + ch - 10)]
bbox = (cl + 10, ct + 10, cl + cw - 10, ct + ch - 10)
assert ctl.set_crop_polygon(hwnd, points, bbox)
assert w.has_window_region(hwnd)
st = ctl.state(hwnd)
assert st.crop and st.crop_mode == "polygon"
local_points = [(x - cl, y - ct) for x, y in points]
local_bbox = (bbox[0] - cl, bbox[1] - ct, bbox[2] - cl, bbox[3] - ct)
assert st.crop_client_points == local_points, \
    (st.crop_client_points, local_points)
assert st.crop_client_rect == local_bbox, (st.crop_client_rect, local_bbox)
wl, wt, _, _ = w.get_rect(hwnd)
live = st.crop_rect
expected_box = (wl + live[0], wt + live[1], wl + live[2], wt + live[3])
actual = w.get_window_region_box(hwnd)
assert actual == expected_box, (actual, expected_box)
print("1) hand-drawn polygon applied as window region:", actual)

assert ctl.clear_crop(hwnd)
assert not w.has_window_region(hwnd)
assert not ctl.state(hwnd).crop and ctl.state(hwnd).crop_points is None
print("2) freehand crop cleared, full window restored")

# Persistence: the polygon must survive a settings round-trip.
with tempfile.TemporaryDirectory() as tmp:
    cfg = Path(tmp) / "settings.json"
    old_dir, old_file = settings_mod.CONFIG_DIR, settings_mod.CONFIG_FILE
    settings_mod.CONFIG_DIR, settings_mod.CONFIG_FILE = Path(tmp), cfg
    try:
        s = Settings()
        s.state_for(hwnd, "CropTarget").crop_mode = "polygon"
        s.state_for(hwnd).crop_points = points
        s.state_for(hwnd).crop_rect = bbox
        s.state_for(hwnd).crop = True
        s.save()
        loaded = Settings.load()
        rst = loaded.state_for(hwnd)
        assert rst.crop_mode == "polygon" and rst.crop_points == points
        print("3) polygon crop persisted in settings.json")
    finally:
        settings_mod.CONFIG_DIR, settings_mod.CONFIG_FILE = old_dir, old_file

# Selector freehand handlers (test harness keeps it withdrawn).
rect = w.get_rect(hwnd)
selector = appmod.CropSelector(root, rect, freehand=True)
selector.withdraw()

class Ev:
    def __init__(self, x, y):
        self.x_root, self.y_root = x, y

l, t, _, _ = rect
selector._free_press(Ev(l + 20, t + 20))
for x, y in ((l + 100, t + 22), (l + 160, t + 150),
             (l + 40, t + 160), (l + 20, t + 20)):
    selector._free_drag(Ev(x, y))
selector._free_release(Ev(l + 20, t + 20))
assert selector.result_mode == "polygon"
assert selector.result_points and len(selector.result_points) >= 3
assert selector.result and selector.result[2] - selector.result[0] >= 100
print("4) lasso drag produced a closed polygon:", len(selector.result_points), "points")
selector.destroy()

# Ctrl+Alt+left-drag moves the cropped WINDOW, keeping the crop region intact.
crop2 = (cl + 10, ct + 10, cl + 110, ct + 90)
assert ctl.set_crop(hwnd, crop2)
rect_before = w.get_rect(hwnd)

class FakePanel:
    _closing = False
    _crop_drag = None
    settings = ctl.settings
    controller = ctl
    after = lambda self, *args: None

panel = FakePanel()
poll = appmod.MainWindow._poll_crop_drag.__get__(panel)
panel._poll_crop_drag = poll
old_pos, old_key, old_pid, old_point = (
    w.get_cursor_pos, w.get_async_key_state, w.get_pid, w.window_from_point)
# mouse inside the crop region: current client origin + canonical crop
_cacl, _cact, _, _ = w.get_client_offset(hwnd)
_cbox = ctl.state(hwnd).crop_client_rect
pos = [rect_before[0] + _cacl + _cbox[0] + 2,
       rect_before[1] + _cact + _cbox[1] + 2]
keys = {0x01: 0x8000, 0x11: 0x8000, 0x12: 0x8000}
w.get_cursor_pos = lambda: (pos[0], pos[1])
w.get_async_key_state = lambda vk: keys.get(vk, 0)
w.get_pid = lambda h: 999 if h == hwnd else 0
w.window_from_point = lambda x, y: hwnd
start = tuple(pos)
try:
    poll()
    assert panel._crop_drag == (hwnd, start[0], start[1]), panel._crop_drag
    pos[0], pos[1] = start[0] + 10, start[1] + 5  # drag 10 right, 5 down
    poll()
    assert panel._crop_drag == (hwnd, pos[0], pos[1])
    rect_after = w.get_rect(hwnd)
    assert (rect_after[0] - rect_before[0], rect_after[1] - rect_before[1]) == (10, 5), \
        (rect_before, rect_after)
    assert ctl.state(hwnd).crop_client_rect == (10, 10, 110, 90), \
        ctl.state(hwnd).crop_client_rect
    print("5) Ctrl+Alt+drag moved the whole window by (10, 5), crop kept")
finally:
    w.get_cursor_pos, w.get_async_key_state = old_pos, old_key
    w.get_pid, w.window_from_point = old_pid, old_point

assert ctl.move_window_by(hwnd, -10, -5)
assert (w.get_rect(hwnd)[0] - rect_before[0],
        w.get_rect(hwnd)[1] - rect_before[1]) == (0, 0)
print("6) window drag API moves the window, not the crop rect")

ctl.clear_crop(hwnd)
for child in list(root.winfo_children()):
    child.destroy()
root.destroy()
print("POLYGON CROP OK")
