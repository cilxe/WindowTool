"""Test bilingual UI, window sizing and bottom hint (off-screen, no popups)."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import settings as settings_mod
import app as appmod
import i18n as tr
import winapi as w

# Use an isolated config so the user's real settings.json is never touched.
_tmp = tempfile.mkdtemp(prefix="wt_i18n_")
settings_mod.CONFIG_DIR = Path(_tmp)
settings_mod.CONFIG_FILE = Path(_tmp) / "settings.json"
appmod.Settings = settings_mod.Settings

_fg0 = w.get_foreground()
win = appmod.MainWindow()
win.update()
errors = []

# 1) window is large enough that the bottom row is visible, and not resizable.
geo = win.geometry()
parts = geo.split("+")[0].split("x")
width, height = int(parts[0]), int(parts[1])
print("1) geometry:", width, "x", height)
if width < 600 or height < 800:
    errors.append("window was not enlarged")
bottom_heights = [c.winfo_height() for c in win.winfo_children()
                  if isinstance(c, __import__("tkinter").Frame)]
print("   child frame heights:", bottom_heights)
if not any(h >= 30 for h in bottom_heights[-1:]):
    errors.append("bottom frame too short - refresh/hint may be clipped")
print("   resizable:", win.resizable())
if win.resizable() != (False, False):
    errors.append("window resizing was not disabled")

# 2) default language is Chinese; switch to English and verify all key texts.
if win.lang != tr.LANG_ZH:
    errors.append("default language is not Chinese")
print("2) default title:", win.title())
win.lang_var.set(tr.LANG_EN)
win._on_language_change()
win.update()
if win.title() != tr.translate("app_title", tr.LANG_EN):
    errors.append("English title not applied")
if win.refresh_button.cget("text") != tr.translate("refresh", tr.LANG_EN):
    errors.append("English refresh button not applied")
if win._tray_check.cget("text") != tr.translate("close_to_tray", tr.LANG_EN):
    errors.append("English tray toggle not applied")
if "Left-drag" not in win._hint.cget("text"):
    errors.append("English crop-drag hint missing")
if win.action_buttons["crop"].cget("text") != tr.translate("act_crop", tr.LANG_EN):
    errors.append("English action buttons not applied")
# Long English button labels must wrap instead of being clipped: every action
# button carries a wraplength so text spills onto a second line if needed.
for k, b in win.action_buttons.items():
    if int(b.cget("wraplength")) < 100:
        errors.append(f"button {k} has no wrap length")
print("   EN title:", win.title())
print("   EN hint:", repr(win._hint.cget("text")))

# 3) language choice persists to settings.json.
saved = settings_mod.Settings.load().language
print("3) persisted language:", saved)
if saved != tr.LANG_EN:
    errors.append("language not persisted")

# 4) The list panel keeps the same width in both languages, and the long
#    English caption wraps to two lines instead of widening the panel.
import tkinter as _tk
body = [c for c in win.winfo_children() if isinstance(c, _tk.Frame)][1]
frames = [c for c in body.winfo_children() if isinstance(c, _tk.Frame)]
left_en, right_en = frames[0], frames[1]
left_w_en = left_en.winfo_width()
caption = [c for c in left_en.winfo_children() if isinstance(c, _tk.Label)][0]
if caption.winfo_height() < 45:
    errors.append("English list caption did not wrap to two lines")
# The whole hint must sit on its own second line ("Windows\n(hint)").
cap_lines = caption.cget("text").split("\n")
if len(cap_lines) != 2 or cap_lines[0] != "Windows" \
        or not cap_lines[1].startswith("(double-click to pin"):
    errors.append(f"English caption lines wrong: {cap_lines}")
for b in [c for c in right_en.winfo_children() if isinstance(c, _tk.Button)]:
    if b.winfo_width() < b.winfo_reqwidth() - 2:
        errors.append(f"English button clipped: {b.cget('text')}")
print("   EN left panel width:", left_w_en, "caption h:", caption.winfo_height())

# switch back to Chinese and confirm the panel width is unchanged.
win.lang_var.set(tr.LANG_ZH)
win._on_language_change()
win.update()
body = [c for c in win.winfo_children() if isinstance(c, _tk.Frame)][1]
frames = [c for c in body.winfo_children() if isinstance(c, _tk.Frame)]
left_w_zh = frames[0].winfo_width()
if abs(left_w_zh - left_w_en) > 2:
    errors.append(f"list panel width changed with language: {left_w_zh} vs {left_w_en}")
print("   ZH left panel width:", left_w_zh)
if win.title() != tr.translate("app_title", tr.LANG_ZH):
    errors.append("Chinese title not restored")
if win.action_buttons["crop"].cget("text") != tr.translate("act_crop", tr.LANG_ZH):
    errors.append("Chinese action buttons not restored")
print("4) restored title:", win.title(), "| crop btn:", win.action_buttons["crop"].cget("text"))

# 5) bottom hint contains the crop-drag shortcut in both languages.
if "Ctrl+Alt+左键" not in win._hint.cget("text"):
    errors.append("Chinese crop-drag hint missing")
print("5) zh hint:", repr(win._hint.cget("text")))

win._quit()  # stops overlays, saves settings and destroys the Tk root
w.restore_foreground(_fg0)

if errors:
    print("RESULT: FAIL", errors)
    raise SystemExit(1)
print("I18N TEST OK")
