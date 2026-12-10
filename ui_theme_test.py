"""Test the redesigned UI: theme switch, search filter, status markers, icons.

Uses an off-screen scratch window; no popups, no focus changes, no real windows.
"""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tkinter as tk
import settings as settings_mod
import app as appmod
import i18n as tr
import ui_icons

_tmp = tempfile.mkdtemp(prefix="wt_ui_theme_")
settings_mod.CONFIG_DIR = Path(_tmp)
settings_mod.CONFIG_FILE = Path(_tmp) / "settings.json"
appmod.Settings = settings_mod.Settings

win = appmod.MainWindow()
win.update()
errors = []

# 1) icons are embedded and usable at both states.
for name in ["pin", "pip", "click", "dark", "dim",
             "crop", "freecrop", "rotate", "refresh", "search"]:
    for active in (False, True):
        data = ui_icons.get(name, active)
        if not data or len(data) < 100:
            errors.append(f"missing icon data: {name} active={active}")
print("1) icon data OK")

# 2) theme starts light in headless mode and toggles.
if win.ui_theme != "light":
    errors.append("headless theme not light")
header_bg_light = win._theme_widgets[0][0].cget("bg")
win._on_theme_change()
win.update()
if win.ui_theme != "dark":
    errors.append("theme did not switch to dark")
header_bg_dark = win._theme_widgets[0][0].cget("bg")
if header_bg_light == header_bg_dark:
    errors.append("theme colours did not change")
# The toggle is a drawn icon now: it must expose the current theme and
# actually paint something in a visible colour.
if not getattr(win._theme_btn, "dark", False):
    errors.append("theme toggle did not switch to the sun (dark) icon")
if not win._theme_btn.find_all():
    errors.append("theme toggle drew no icon")
print("2) theme light->dark:", header_bg_light, "->", header_bg_dark)
win._on_theme_change()
win.update()
if win.ui_theme != "light":
    errors.append("theme did not switch back to light")
if getattr(win._theme_btn, "dark", True):
    errors.append("theme toggle did not switch back to the moon icon")
print("3) theme dark->light OK")

# 3) action buttons carry an image and keep exact text.
for key, btn in win.action_buttons.items():
    if not btn.cget("image"):
        errors.append(f"no icon on button {key}")
    if tr.translate("act_" + key, win.lang) != btn.cget("text") and \
       tr.translate("act_" + key + "_on", win.lang) != btn.cget("text"):
        if tr.translate("act_rotate_idle", win.lang) != btn.cget("text"):
            errors.append(f"unexpected label on {key}: {btn.cget('text')}")
print("4) action button icons + labels OK")

# 4) search box filters the list by title.
win.search_entry.delete(0, "end")
win.search_entry.insert(0, "zzzz-no-such-window")
win.refresh()
win.update()
if win.listbox.size() != 0:
    errors.append(f"search filter failed: {win.listbox.size()} rows remain")
print("5) search filter excludes non-matching windows")
win.search_entry.delete(0, "end")
win.search_entry.insert(0, tr.translate("win_search", win.lang))
win.refresh()
win.update()

# 6) rich-list row builder produces avatar/title/subtitle/dots.
class _Info:
    hwnd = 0
    title = "Demo Window"
    class_name = "DemoClass"
    pid = 1234
row = win._row_for(_Info(), None)
if not row.get("title") or "initials" not in row or "color" not in row:
    errors.append(f"row builder incomplete: {row}")
if row["initials"] != "DW":
    errors.append(f"avatar initials wrong: {row['initials']}")
print("6) row builder:", row["initials"], row["color"], repr(row["sub"]))

win._quit()
if errors:
    print("RESULT: FAIL", errors)
    raise SystemExit(1)
print("UI THEME TEST OK")
