"""Rotation feature test (off-screen target, no popup / no focus steal)."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import app as appmod
import rotation as rot
import winapi as w
from settings import Settings
from windowctl import WindowController

_fg0 = w.get_foreground()
root = tk.Tk()
root.withdraw()
w.restore_foreground(_fg0)

# --- geometry helpers -------------------------------------------------------
assert rot.rotated_size(200, 100, 0) == (200, 100)
assert rot.rotated_size(200, 100, 90) == (100, 200)
assert rot.rotated_size(200, 100, 45)[0] > 200
# A 90-degree rotation maps host top-left to target bottom-left.
assert rot.map_to_target(0, 0, 200, 100, 100, 200, 90) == (0, 100)
assert rot.map_to_target(100, 200, 200, 100, 100, 200, 90) == (200, 0)
assert rot.map_to_target(100, 100, 200, 100, 200, 100, 0) == (100, 100)
print("1) rotation geometry + inverse mouse mapping OK")


def make_window():
    win = tk.Toplevel(root)
    win.title("RotateTarget")
    win.geometry("300x200+-4000+-4000")
    win.update_idletasks()
    hwnd = w.get_root(win.winfo_id())
    w.set_exstyle(hwnd, w.get_exstyle(hwnd) |
                  w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
    w.set_pos(hwnd, -4000, -4000, 300, 200, activate=False)
    win.update_idletasks()
    w.restore_foreground(_fg0)
    return hwnd, win


hwnd, target_win = make_window()
alpha_before = w.get_opacity(hwnd)
mgr = rot.RotationManager(root)

assert mgr.start(hwnd, 90), "could not start rotation"
assert mgr.is_active_for(hwnd) and mgr.angle_for(hwnd) == 90
assert w.get_opacity(hwnd) == 0, "original window must be hidden while rotated"
tgt = mgr.targets[hwnd]
assert tgt.sync(), "rotation frame failed"
# The preview is built from the VISIBLE rectangle, not the raw rect that
# includes DWM's black resize border.  This is what removes the black edge.
expected = rot.rotated_size(tgt._vis_w, tgt._vis_h, 90)
assert (tgt._dst_w, tgt._dst_h) == expected, (tgt._dst_w, tgt._dst_h, expected)
assert tgt._src_w == 300 and tgt._src_h == 200, "raw capture size"
assert tgt._vis_w < tgt._src_w and tgt._vis_h < tgt._src_h, \
    "DWM resize border must be cropped out of the rotated preview"
assert tgt.host and w.is_window(tgt.host)
print("2) rotation enabled: alpha hidden, host follows, frame published")
print("   visible crop", (tgt._vis_w, tgt._vis_h), "offset",
      (tgt._off_x, tgt._off_y), "-> preview", (tgt._dst_w, tgt._dst_h))

# The real fix is the low-level hook: it must remap the ORIGINAL mouse event
# from the preview to the inverse-rotated point inside the target window.
assert mgr._hook_active, "low-level mouse hook was not installed"
assert w.get_exstyle(tgt.host) & w.WS_EX_TRANSPARENT, \
    "rotated preview must be click-through while the hook is active"
hr = w.get_rect(tgt.host)
mapped = mgr._map_mouse_point(hr[0] + 10, hr[1] + 10, hwnd)
assert mapped, "hook did not map a point over the rotated preview"
assert -4000 <= mapped[0] <= -3700 and -4000 <= mapped[1] <= -3800, mapped
assert mgr._map_mouse_point(hr[0] + 10, hr[1] + 10, 0x12345678) is None, \
    "hook must not hijack clicks meant for a window above the preview"
print("2a) low-level hook maps preview input to target:", mapped)

# Pixel-level check: paint the capture red/green, rotate 90 degrees, and read
# the result back.  Source left (red) must become the TOP of the rotated image.
import ctypes
from ctypes import wintypes
g = ctypes.windll.gdi32
g.CreateSolidBrush.argtypes = [wintypes.COLORREF]
g.CreateSolidBrush.restype = wintypes.HBRUSH
g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
g.SelectObject.restype = wintypes.HGDIOBJ
g.Rectangle.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                        ctypes.c_int, ctypes.c_int]
g.GetPixel.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
g.GetPixel.restype = wintypes.COLORREF
g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
g.PatBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int,
                     ctypes.c_int, ctypes.c_int, wintypes.DWORD]
red = g.CreateSolidBrush(0x0000FF)
old = g.SelectObject(tgt._src_dc, red)
g.Rectangle(tgt._src_dc, 0, 0, 150, 200)
g.SelectObject(tgt._src_dc, old)
g.DeleteObject(red)
green = g.CreateSolidBrush(0x00FF00)
old = g.SelectObject(tgt._src_dc, green)
g.Rectangle(tgt._src_dc, 150, 0, 300, 200)
g.SelectObject(tgt._src_dc, old)
g.DeleteObject(green)
# GDI brushes reset the DIB alpha to 0; real PrintWindow captures leave 255.
_buf = (ctypes.c_ubyte * (300 * 200 * 4)).from_address(tgt._src_bits)
_buf[3::4] = b"\xff" * (300 * 200)
assert rot._gdiplus_ready, "GDI+ high quality rotation unavailable"
assert rot._draw_rotated_gdiplus(tgt._src_bmp, tgt._dst_dc,
                                 0, 0, 300, 200, 200, 300, 90)
top = g.GetPixel(tgt._dst_dc, 100, 20)
bottom = g.GetPixel(tgt._dst_dc, 100, 280)
assert top == 0x0000FF and bottom == 0x00FF00, (hex(top), hex(bottom))
print("2b) rotated pixels verified: source left -> top, source right -> bottom")

# Dark mode inverted pixels must go through the same GDI+ rotation, with
# alpha untouched so the color-key background stays transparent.
assert rot._draw_rotated_gdiplus(tgt._src_bmp, tgt._dst_dc,
                                 0, 0, 300, 200, 200, 300, 90,
                                 invert=True)
inv_top = g.GetPixel(tgt._dst_dc, 100, 20)
inv_bottom = g.GetPixel(tgt._dst_dc, 100, 280)
assert inv_top == 0xFFFF00 and inv_bottom == 0xFF00FF, (
    hex(inv_top), hex(inv_bottom))
print("2b-dark) rotated preview pixels inverted (RGB only, alpha kept)")

# Four quadrants catch a vertical mirror (raw DIB bits read top-down by GDI+).
for color, x1, y1, x2, y2 in (
        (0x0000FF, 0, 0, 150, 100), (0x00FF00, 150, 0, 300, 100),
        (0xFF0000, 0, 100, 150, 200), (0x00FFFF, 150, 100, 300, 200)):
    g.SelectObject(tgt._src_dc, g.CreateSolidBrush(color))
    g.Rectangle(tgt._src_dc, x1, y1, x2, y2)
_buf = (ctypes.c_ubyte * (300 * 200 * 4)).from_address(tgt._src_bits)
_buf[3::4] = b"\xff" * (300 * 200)
assert rot._draw_rotated_gdiplus(tgt._src_bmp, tgt._dst_dc,
                                 0, 0, 300, 200, 200, 300, 90)
# After a true clockwise 90 degrees:
# dest TL=src BL(blue), TR=src TL(red), BL=src BR(yellow), BR=src TR(green)
quad = (g.GetPixel(tgt._dst_dc, 50, 75), g.GetPixel(tgt._dst_dc, 150, 75),
        g.GetPixel(tgt._dst_dc, 50, 225), g.GetPixel(tgt._dst_dc, 150, 225))
assert quad == (0xFF0000, 0x0000FF, 0x00FFFF, 0x00FF00), \
    ("rotation is mirrored!", [hex(v) for v in quad])
print("2c) no mirror: four quadrants map like a true clockwise 90-degree turn")

# Cropped window: PrintWindow only paints the crop region and returns black
# outside it.  Rotation must intersect the visible rect with the crop region
# so no black frame appears around the rotated content.
raw_r = w.get_rect(hwnd)
crop_box = (raw_r[0] + 40, raw_r[1] + 30,
            raw_r[0] + 40 + 120, raw_r[1] + 30 + 90)
real_grb = rot.w.get_window_region_box
rot.w.get_window_region_box = lambda h: crop_box if h == hwnd else None
try:
    assert tgt.sync(), "sync on cropped target failed"
    # The rotated source rect is the crop (120x90), not the whole window.
    assert (tgt._vis_w, tgt._vis_h) == (120, 90), \
        ("crop area not used for capture", tgt._vis_w, tgt._vis_h)
    assert (tgt._off_x, tgt._off_y) == (40, 30), \
        ("crop offset wrong", tgt._off_x, tgt._off_y)
    assert (tgt._dst_w, tgt._dst_h) == rot.rotated_size(120, 90, 90), \
        ("rotated preview must be crop-sized", tgt._dst_w, tgt._dst_h)
finally:
    rot.w.get_window_region_box = real_grb
    tgt.sync()  # restore a clean, uncropped frame for later checks
print("2d) cropped rotation captures only crop area (no black surround)")

# Freeform crops use a real polygon HRGN (SetWindowRgn).  PrintWindow paints
# the region's bounding box black OUTSIDE the polygon; masking must replace
# those pixels with the color key so they stay transparent after rotation.
# A small rectangle region inside the window simulates a crop: everything
# outside it is what used to show up as a black wedge after rotation.
cap_r = w.get_rect(hwnd)
cap_w, cap_h = cap_r[2] - cap_r[0], cap_r[3] - cap_r[1]
inner_region = (cap_r[0] + 20, cap_r[1] + 20,
                cap_r[0] + 120, cap_r[1] + 100)
assert w.set_window_region(hwnd, inner_region), "failed to set test window region"
try:
    tgt.set_dark(False)  # normal (non-inverted) key
    assert tgt._capture(cap_w, cap_h), "capture with region failed"
    out_x, out_y = cap_w - 6, cap_h - 6  # a point outside the region
    before = rot.gdi32.GetPixel(tgt._src_dc, out_x, out_y) & 0xFFFFFF
    tgt._mask_crop_region_outside(cap_w, cap_h)
    after = rot.gdi32.GetPixel(tgt._src_dc, out_x, out_y) & 0xFFFFFF
    assert after == rot.COLORKEY, \
        ("region-outside pixel not masked transparent", hex(before), hex(after))
    # Dark mode paints the inverse of the key; GDI+ inversion turns it back.
    tgt.set_dark(True)
    tgt._capture(cap_w, cap_h)
    tgt._mask_crop_region_outside(cap_w, cap_h)
    after_dark = rot.gdi32.GetPixel(tgt._src_dc, out_x, out_y) & 0xFFFFFF
    assert after_dark == 0x0000FF00, \
        ("dark region-outside pixel wrong", hex(after_dark))
    tgt.set_dark(False)
finally:
    w.clear_window_region(hwnd)
    tgt.sync()  # restore a clean frame for later checks
print("2e) region outside masked transparent (normal + dark inverse)")

# Mouse clicks on the rotated preview must be forwarded to the target.  A
# down/up pair must keep the preview click-through and the cursor at the
# mapped target point until the matching up event is sent.
posted = []
clickthrough = []
real_click = rot._send_real_click
rot._send_real_click = lambda x, y, button, down, restore_to=None: posted.append(
    (x, y, button, down, restore_to))
real_ct = tgt._host_click_through
tgt._host_click_through = lambda enabled: clickthrough.append(enabled)
real_focus = rot.w.focus_window
rot.w.focus_window = lambda h: None
# Exercise the fallback WndProc path explicitly; the primary path is the
# low-level hook verified above.
hook_was_active = mgr._hook_active
mgr._hook_active = False
try:
    assert tgt._on_message(rot.WM_LBUTTONDOWN, 1, (10 << 16) | 10)
    press_point = tgt._press_point
    assert tgt._input_active and clickthrough == [True]
    assert posted[-1][2] == "left" and posted[-1][3] is True
    assert posted[-1][4] is None, "cursor must stay at target during mouse-down"
    assert tgt._on_message(rot.WM_LBUTTONUP, 1, (10 << 16) | 10)
    assert not tgt._input_active and clickthrough == [True, False]
    assert posted[-1][3] is False and posted[-1][4] == press_point, (
        "mouse-up must restore the physical cursor on the preview", posted)
finally:
    rot._send_real_click = real_click
    tgt._host_click_through = real_ct
    rot.w.focus_window = real_focus
    mgr._hook_active = hook_was_active
assert -4000 <= posted[0][0] <= -3700 and -4000 <= posted[0][1] <= -3800
print("3) real down/up pair forwarded to target coords:", posted[0])

# Wheel / hover messages must be routed to the child under the mapped point,
# not just to the top-level window.
routed = []
real_post_child = tgt._post_mouse_to_child
tgt._post_mouse_to_child = lambda msg, wp, x, y: routed.append((msg, wp, x, y))
try:
    assert tgt._on_message(rot.WM_MOUSEWHEEL, 120 << 16, (10 << 16) | 10)
    assert tgt._on_message(rot.WM_MOUSEMOVE, 0, (10 << 16) | 10)
finally:
    tgt._post_mouse_to_child = real_post_child
assert len(routed) == 2 and routed[0][0] == rot.WM_MOUSEWHEEL
assert routed[1][0] == rot.WM_MOUSEMOVE
for _msg, _wp, x, y in routed:
    assert -4000 <= x <= -3700 and -4000 <= y <= -3800, (x, y)
print("3b) wheel + hover routed to mapped target child:", routed)

mgr.start(hwnd, 270)
assert mgr.angle_for(hwnd) == 270 and mgr.targets[hwnd].sync()
print("4) angle updated live through the slider path")

# Restoring must nudge alpha to a non-zero value and back so DWM drops the
# cached fully-transparent frame (fixes "rotate back to 0 -> window gone").
alpha_calls = []
real_set_opacity = w.set_opacity
w.set_opacity = lambda h, a: (alpha_calls.append(a) if h == hwnd else None,
                              real_set_opacity(h, a))[1]
try:
    mgr.stop(hwnd)
finally:
    w.set_opacity = real_set_opacity
assert any(0 < a < 255 for a in alpha_calls), \
    ("restore never nudged alpha to a visible intermediate value", alpha_calls)
assert alpha_calls[-1] == alpha_before, ("restore did not finish at original alpha", alpha_calls)
assert not mgr.available
assert w.get_opacity(hwnd) == alpha_before, "original alpha was not restored"
assert not (w.get_exstyle(hwnd) & w.WS_EX_LAYERED), \
    "temporary WS_EX_LAYERED was not removed"
print("5) rotation stopped, original window restored (layered style removed)")

# Controller state + hidden UI wiring.
ctl = WindowController(Settings())
assert ctl.set_rotation(hwnd, 180) == 180
assert ctl.state(hwnd).rotation == 180
ctl.set_rotation(hwnd, 0)
assert ctl.state(hwnd).rotation == 0
print("6) rotation angle persists in window state")

win = appmod.MainWindow()
win.update()
win._closing = True  # freeze background polls; this test drives actions directly
win._window_ids.append(hwnd)
win.listbox.insert("end", "RotateTarget")
win.listbox.selection_clear(0, "end")
win.listbox.selection_set(len(win._window_ids) - 1)
assert win._selected_hwnd() == hwnd
win._set_rotation(hwnd, 90)
assert win.rotation.is_active_for(hwnd)
assert int(float(win.rotation_slider.get())) == 90
assert win.action_buttons["rotate"].cget("bg") == win.ACTIVE_BG
win._rotate_step(hwnd, 90)
assert win.rotation.angle_for(hwnd) == 180
assert int(float(win.rotation_slider.get())) == 180
win._hotkey_target = lambda: hwnd  # own offscreen test window is not a real target
win._on_hotkey(9)  # Ctrl+Shift+R
assert win.rotation.angle_for(hwnd) == 270, "hotkey did not rotate 90 degrees"
win._set_rotation(hwnd, 0)
assert not win.rotation.is_active_for(hwnd)
assert int(float(win.rotation_slider.get())) == 0
print("7) button / slider / Ctrl+Shift+R wiring OK")

# Four consecutive 90-degree clicks must end with a VISIBLE window.
for expected in (90, 180, 270, 0):
    win._rotate_step(hwnd, 90)
    assert win.rotation.angle_for(hwnd) == expected
    alpha = w.get_opacity(hwnd)
    print("   cycle", expected, "alpha", alpha,
          "saved", win.rotation.targets[hwnd]._saved_alpha if expected else "-")
    if expected == 0:
        assert alpha == 255, f"window invisible after full rotation cycle: {alpha}"
print("8) four 90-degree steps restore the window")

# Slider now spans -180..180 with 0 as the true original.  Negative angles
# (counter-clockwise) must be preserved in state while the engine sees the
# equivalent modulo-360 value.
assert int(float(win.rotation_slider.cget("from"))) == -180
assert int(float(win.rotation_slider.cget("to"))) == 180
# Normalization folds any angle into -180..180 (0 = original).
assert win._normalize_rotation(-90) == -90
assert win._normalize_rotation(270) == -90
assert win._normalize_rotation(180) == 180
assert win._normalize_rotation(-180) == -180
assert win._normalize_rotation(360) == 0
# Controller persists negative angles verbatim (no % 360 that turns -90->270).
assert win.controller.set_rotation(hwnd, -90) == -90
assert win.controller.set_rotation(hwnd, -180) == -180
assert win.controller.set_rotation(hwnd, 180) == 180
assert win.controller.set_rotation(hwnd, 0) == 0
# The engine receives the equivalent modulo-360 value.
win._set_rotation(hwnd, -90)
assert win.rotation.angle_for(hwnd) == 270, "negative angle not mapped to engine"
# The opacity slider syncs _saved_alpha while rotated; restoring from that
# low value made the window look almost transparent.  0 degrees must always
# return a fully opaque window regardless of the saved alpha.
tgt = win.rotation.targets[hwnd]
tgt.set_saved_alpha(30)
win._set_rotation(hwnd, 0)
assert w.get_opacity(hwnd) == 255, (
    "0-degree restore left window near-transparent:", w.get_opacity(hwnd))
print("8b) -180..180 slider, negative angles and opaque 0 restore OK")

# Emergency reset while rotated must restore the window on the FIRST press.
win._set_rotation(hwnd, 90)
assert w.get_opacity(hwnd) == 0
win._emergency_reset()
assert w.get_opacity(hwnd) == 255, (
    "emergency reset left window invisible:", w.get_opacity(hwnd))
assert not (w.get_exstyle(hwnd) & w.WS_EX_LAYERED)
assert not win.rotation.available
print("9) Ctrl+Alt+R restores a rotated window on first press")

# Rotation and dark mode must be able to run together: the dark image is
# painted into the rotated preview, while the screen overlay is only
# suspended (still active) and comes back when rotation returns to 0.
win._set_rotation(hwnd, 0)
if win.dark.is_active_for(hwnd):
    win.dark.stop(hwnd)
if hwnd not in win._window_ids:
    win._window_ids.append(hwnd)
    win.listbox.insert("end", "RotateTarget")
win.listbox.selection_clear(0, "end")
win.listbox.selection_set(win._window_ids.index(hwnd))
win._paint_selection()
# Keep the off-screen test window selected: the real refresh() enumerates
# windows and would drop this tool window / hover another window.
real_refresh = win.refresh
win.refresh = lambda: win._update_action_labels()
win._action("dark")
assert win.dark.is_active_for(hwnd)
dt = win.dark.targets[hwnd]
assert not dt.suspended
win._set_rotation(hwnd, 90)
assert win.rotation.is_active_for(hwnd)
assert win.dark.is_active_for(hwnd), "rotation must not disable dark mode"
assert dt.suspended and dt._hidden, "dark overlay must hide while rotated"
assert win.rotation.targets[hwnd]._dark, "preview must render inverted pixels"
assert win.action_buttons["dark"].cget("bg") == win.ACTIVE_BG
# Toggling dark off/on while rotated updates the preview, not the screen.
win._action("dark")
assert not win.dark.is_active_for(hwnd)
assert not win.rotation.targets[hwnd]._dark
win._action("dark")
assert win.dark.is_active_for(hwnd)
dt = win.dark.targets[hwnd]
assert dt.suspended and win.rotation.targets[hwnd]._dark
# Returning to 0 restores the original and resumes the screen overlay.
win._set_rotation(hwnd, 0)
assert not win.rotation.is_active_for(hwnd)
assert win.dark.is_active_for(hwnd) and not dt.suspended
assert win.action_buttons["dark"].cget("bg") == win.ACTIVE_BG
win.refresh = real_refresh
win.dark.stop(hwnd)
print("9b) rotation + dark coexist, suspend/resume keeps dark active")

# A failed capture must never leave the original window invisible.
mgr2 = rot.RotationManager(root)
t2 = rot._RotationTarget(mgr2, hwnd, 90)
t2._capture = lambda width, height: False
assert not t2.start(), "start must fail when the first frame cannot be made"
assert w.get_opacity(hwnd) == 255
assert not (w.get_exstyle(hwnd) & w.WS_EX_LAYERED)
t2.stop()
print("10) failed start leaves the original window visible")

mgr3 = rot.RotationManager(root)
assert mgr3.start(hwnd, 90)
t3 = mgr3.targets[hwnd]
assert w.get_opacity(hwnd) == 0
t3._capture = lambda width, height: False
assert not t3.sync(), "sync must report the failed frame"
assert w.get_opacity(hwnd) == 255, "failed frame hid the original window"
assert not (w.get_exstyle(hwnd) & w.WS_EX_LAYERED)
mgr3.stop()
print("11) failed frame restores the original window immediately")

mgr4 = rot.RotationManager(root)
assert mgr4.start(hwnd, 90)
t4 = mgr4.targets[hwnd]
real_rotate_frame = t4._rotate_into_dst
def blank_frame(width, height, ow, oh):
    g.SelectObject(t4._dst_dc, g.CreateSolidBrush(rot.COLORKEY))
    g.PatBlt(t4._dst_dc, 0, 0, ow, oh, 0x00F00021)
    return True
t4._rotate_into_dst = blank_frame
assert not t4.sync(), "a fully transparent preview must be treated as failure"
assert w.get_opacity(hwnd) == 255
t4._rotate_into_dst = real_rotate_frame
mgr4.stop()
print("12) blank preview restores the original window")

win._quit()
for child in list(root.winfo_children()):
    child.destroy()
root.destroy()
print("ROTATION OK")
