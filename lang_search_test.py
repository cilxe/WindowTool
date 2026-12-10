"""Regression test: the search placeholder must never filter the list.

Bug: the placeholder was written into the Entry as real text and the filter
decided "is this a query?" by comparing against the *current* language's
placeholder.  Switching zh -> en left the Chinese placeholder behind, which
then acted as a search term and emptied the whole window list.
"""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import settings as settings_mod
import app as appmod
import i18n as tr

_tmp = tempfile.mkdtemp(prefix="wt_lang_search_")
settings_mod.CONFIG_DIR = Path(_tmp)
settings_mod.CONFIG_FILE = Path(_tmp) / "settings.json"
appmod.Settings = settings_mod.Settings

win = appmod.MainWindow()
win.update()
errors = []

zh_ph = tr.translate("win_search", tr.LANG_ZH)
en_ph = tr.translate("win_search", tr.LANG_EN)

# 1) fresh window shows the placeholder and treats it as "no query".
if win.search_entry.get() != zh_ph:
    errors.append(f"initial placeholder is {win.search_entry.get()!r}, want {zh_ph!r}")
if win._search_query() != "":
    errors.append(f"placeholder treated as a query: {win._search_query()!r}")
print("1) initial placeholder:", repr(win.search_entry.get()))

# 2) switching language re-renders the placeholder and keeps the list intact.
win.refresh()
win.update()
rows_before = win.listbox.size()
baseline_ids = set(win._window_ids)


def no_rows_lost(tag):
    """The bug drops rows; unrelated windows may appear during the test."""
    now = set(win._window_ids)
    lost = baseline_ids - now
    if lost:
        errors.append(f"{tag}: rows disappeared: {sorted(hex(h) for h in lost)}")
    if win.listbox.size() < len(baseline_ids):
        errors.append(f"{tag}: fewer rows than baseline "
                      f"({win.listbox.size()} < {len(baseline_ids)})")


win.lang_var.set(tr.LANG_EN)
win._on_language_change()
win.update()
rows_after = win.listbox.size()
if win.search_entry.get() != en_ph:
    errors.append(f"placeholder not translated: {win.search_entry.get()!r} != {en_ph!r}")
if win._search_query() != "":
    errors.append("stale placeholder still filters after zh->en")
no_rows_lost("language switch")
print(f"2) zh->en: placeholder {en_ph!r}, rows {rows_before} -> {rows_after}")

# 3) and back again.
win.lang_var.set(tr.LANG_ZH)
win._on_language_change()
win.update()
if win.search_entry.get() != zh_ph:
    errors.append(f"placeholder not translated back: {win.search_entry.get()!r}")
no_rows_lost("en->zh round-trip")
print("3) en->zh round-trip OK")

# 4) a stale placeholder written by any code path is still ignored.
win.search_entry.delete(0, "end")
win.search_entry.insert(0, en_ph)
if win._search_query() != "":
    errors.append("en placeholder ignored only in the active language")
win.refresh()
win.update()
no_rows_lost("foreign placeholder")
print("4) foreign-language placeholder ignored")

# 5) focus clears the placeholder, a real query filters, blur restores it.
win._on_search_focus_in()
if win.search_entry.get() != "":
    errors.append("focus did not clear the placeholder")
if win._search_ph:
    errors.append("placeholder flag not cleared on focus")
win.search_entry.insert(0, "zzzz-no-such-window")
win.refresh()
win.update()
if win.listbox.size() != 0:
    errors.append(f"real query did not filter: {win.listbox.size()} rows")
win.search_entry.delete(0, "end")
win._on_search_focus_out()
if win.search_entry.get() != zh_ph or not win._search_ph:
    errors.append("blur did not restore the placeholder")
win.refresh()
win.update()
no_rows_lost("restored placeholder")
print("5) focus/typing/blur lifecycle OK")

# 6) the placeholder colour follows the theme (dim text on both themes).
win._on_theme_change()
win.update()
P = appmod.UI_THEMES[win.ui_theme]
if win.search_entry.cget("fg") != P["text3"]:
    errors.append(f"placeholder colour {win.search_entry.cget('fg')} != {P['text3']}")
win._on_theme_change()
win.update()
print("6) placeholder colour tracks the theme")

win._quit()
if errors:
    print("RESULT: FAIL", errors)
    raise SystemExit(1)
print("LANG SEARCH TEST OK")
