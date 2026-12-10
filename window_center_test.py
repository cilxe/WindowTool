"""Test that the main window opens centred and secondary windows use our icon."""
import ctypes
import os

os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tkinter as tk

import app as appmod
import ui_widgets as uw
import winapi as w
import settings as settings_mod

_tmp = tempfile.mkdtemp(prefix="wt_center_")
settings_mod.CONFIG_DIR = Path(_tmp)
settings_mod.CONFIG_FILE = Path(_tmp) / "settings.json"
appmod.Settings = settings_mod.Settings

errors = []


def parse_xy(geometry: str):
    tail = geometry.rsplit("+", 2)
    return int(tail[-2]), int(tail[-1])


class FakeParent:
    """A parent at a known position, without mapping a real window."""

    def __init__(self, x, y, width, height):
        self.x, self.y = x, y
        self.width, self.height = width, height

    def winfo_rootx(self):
        return self.x

    def winfo_rooty(self):
        return self.y

    def winfo_width(self):
        return self.width

    def winfo_height(self):
        return self.height


def icon_handle(widget):
    hwnd = w.get_root(int(widget.winfo_id()))
    user32 = ctypes.windll.user32
    user32.SendMessageW.restype = ctypes.c_void_p
    return user32.SendMessageW(hwnd, 0x007F, 1, 0) or 0  # WM_GETICON / ICON_BIG


win = appmod.MainWindow()
win.update()

# 1) centre on a parent window (the "secondary window" case).
child = tk.Toplevel(win)
child.geometry("400x300")
uw.center_window(child, 400, 300, parent=FakeParent(100, 80, 800, 600))
x, y = parse_xy(child.geometry())
if (x, y) != (300, 230):
    errors.append(f"parent-centred window at ({x},{y}), expected (300,230)")
print("1) parent-centred:", child.geometry())

# 1b) No update_idletasks() (it maps a fresh window at the default top-left
#     before the new geometry arrives -> the startup flash), and one atomic
#     geometry call carrying both size and position.
orig_update = tk.Misc.update_idletasks
orig_geometry = child.geometry
calls = []


def _no_update(_self):
    raise AssertionError("center_window must not call update_idletasks")


def _record_geometry(geom=None):
    if geom is None:
        return orig_geometry()
    calls.append(geom)
    return orig_geometry(geom)


tk.Misc.update_idletasks = _no_update
child.geometry = _record_geometry
try:
    uw.center_window(child, 400, 300, parent=FakeParent(100, 80, 800, 600))
finally:
    tk.Misc.update_idletasks = orig_update
    child.geometry = orig_geometry
if len(calls) != 1 or "400x300+" not in calls[0]:
    errors.append(f"geometry must be one atomic call with size, got {calls}")
print("1b) atomic geometry:", calls)

# 2) centre on the screen and clamp so a dialog never lands off-display.
uw.center_window(child, 400, 300)
sx, sy = parse_xy(child.geometry())
sw, sh = child.winfo_screenwidth(), child.winfo_screenheight()
if sx != (sw - 400) // 2 or sy != (sh - 300) // 2:
    errors.append(f"screen-centred window at ({sx},{sy})")
uw.center_window(child, 400, 300, parent=FakeParent(-4000, -4000, 620, 880))
cx, cy = parse_xy(child.geometry())
if cx < 0 or cy < 0:
    errors.append(f"offscreen parent not clamped: ({cx},{cy})")
child.destroy()
print("2) screen-centred:", (sx, sy), "clamped:", (cx, cy))

# 3) settings dialog inherits the application icon and sits over the main one.
win._open_hotkey_settings()
win.update()
dlg = win._hk_dialog
if not icon_handle(dlg):
    errors.append("settings dialog still uses the default Tk icon")
if not icon_handle(win):
    errors.append("main window has no icon")
print("3) dialog icon:", hex(icon_handle(dlg)))

# 4) the recording popup does the same over the settings dialog.
dlg._record("top")
dlg.update()
recorder = getattr(dlg, "_recorder", None)
if recorder is None or not icon_handle(recorder):
    errors.append("key recorder still uses the default Tk icon")
else:
    rx, ry = parse_xy(recorder.geometry())
    dx, dy = parse_xy(dlg.geometry())
    # With the off-screen test main window the dialog is clamped to 0,0;
    # the recorder must still land within the screen.
    if not (0 <= rx <= recorder.winfo_screenwidth() - 400):
        errors.append(f"recorder off-screen horizontally: {rx}")
    if not (0 <= ry <= recorder.winfo_screenheight() - 170):
        errors.append(f"recorder off-screen vertically: {ry}")
    print("4) recorder icon:", hex(icon_handle(recorder)),
          "geometry:", recorder.geometry())
    recorder.destroy()
    dlg._recorder = None

dlg.destroy()
win._hk_dialog = None
win._quit()

if errors:
    print("RESULT: FAIL", errors)
    raise SystemExit(1)
print("WINDOW CENTER TEST OK")
