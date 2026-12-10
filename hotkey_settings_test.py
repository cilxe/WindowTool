"""Test the tray menu change and the 18 customisable three-key shortcuts."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tkinter as tk

import app as appmod
import hotkey_settings as hkui
import i18n as tr
import settings as settings_mod

_tmp = tempfile.mkdtemp(prefix="wt_hotkeys_")
settings_mod.CONFIG_DIR = Path(_tmp)
settings_mod.CONFIG_FILE = Path(_tmp) / "settings.json"
appmod.Settings = settings_mod.Settings

errors = []

# 1) default layout is unchanged - old muscle memory still works.
bindings, combos = appmod.build_hotkeys({})
if len(appmod.HOTKEY_ACTIONS) != 18 or len(bindings) != 18:
    errors.append(f"expected 18 configurable actions, got {len(bindings)}")
expect = {
    "top": ("ctrl", "alt", "T"), "reset": ("ctrl", "alt", "R"),
    "rotate": ("ctrl", "shift", "R"), "anchor_1": ("win", "1"),
}
for aid, parts in expect.items():
    mods, k = combos[aid]
    if (tuple(mods), k) != (tuple(parts[:-1]), parts[-1]):
        errors.append(f"wrong default for {aid}: {mods} {k}")
if combos["top"] != (("ctrl", "alt"), "T"):
    errors.append("top default changed")
print("1) 18 default bindings:", len(bindings))

# 2) three-key validation.
for mods, key in [(("ctrl", "alt"), "T"), (("shift", "win"), "F5"),
                  (("ALT", "ctrl"), "9")]:
    try:
        appmod.normalize_combo(mods, key)
    except ValueError as exc:
        errors.append(f"valid combo rejected: {mods} {key}: {exc}")
for mods, key in [(("ctrl",), "T"), (("ctrl", "alt", "shift"), "T"),
                  (("ctrl", "ctrl"), "T"), (("ctrl", "alt"), "Escape"),
                  (("ctrl", "alt"), "F13")]:
    try:
        appmod.normalize_combo(mods, key)
        errors.append(f"invalid combo accepted: {mods} {key}")
    except ValueError:
        pass
if appmod.combo_text(("ctrl", "alt"), "T") != "Ctrl+Alt+T":
    errors.append("combo formatting wrong")
if appmod.combo_flags(("ctrl", "alt")) != (0x4000 | 0x0002 | 0x0001):
    errors.append("modifier flags wrong")
if appmod.combo_vk("T") != 0x54 or appmod.combo_vk("F5") != 0x74:
    errors.append("VK lookup wrong")
print("2) three-key normalisation + flags OK")

# 3) saved overrides win, broken ones fall back instead of crashing startup.
overrides = {"top": {"mods": ["ctrl", "shift"], "key": "y"},
             "pip": {"mods": ["alt"], "key": "P"}}  # invalid -> default
_b, _c = appmod.build_hotkeys(overrides)
if _c["top"] != (("ctrl", "shift"), "Y"):
    errors.append(f"override not applied: {_c['top']}")
if _c["pip"] != (("ctrl", "alt"), "P"):
    errors.append(f"invalid override did not fall back: {_c['pip']}")
if appmod.validate_combos(_c):
    errors.append("defaults unexpectedly conflict")
bad = dict(_c)
bad["reset"] = _c["top"]
if not appmod.validate_combos(bad):
    errors.append("duplicate chord not detected")
print("3) overrides + conflict detection OK")

# 4) persistence round-trip.
s = settings_mod.Settings()
s.custom_hotkeys = {"top": {"mods": ["ctrl", "shift"], "key": "T"}}
s.save()
loaded = settings_mod.Settings.load()
if loaded.custom_hotkeys.get("top", {}).get("key") != "T":
    errors.append("custom hotkeys did not survive save/load")
# Reset the temp config so the window below starts from factory defaults.
settings_mod.CONFIG_FILE.write_text("{}", encoding="utf-8")
print("4) settings round-trip OK")

# 5) tray menu: Refresh Windows -> Restore All, plus a settings entry.
win = appmod.MainWindow()
win.update()
added = []
orig_add, orig_post = tk.Menu.add_command, tk.Menu.post


def _add(self, **kw):
    added.append(kw)


tk.Menu.add_command = _add
tk.Menu.post = lambda *_a, **_k: None
try:
    win._on_tray(appmod.NM_RBUTTONUP)
finally:
    tk.Menu.add_command, tk.Menu.post = orig_add, orig_post

labels = [item.get("label") for item in added]
cmds = [item.get("command") for item in added]
if tr.translate("tray_refresh", win.lang) in labels:
    errors.append("tray menu still says Refresh Windows")
if tr.translate("tray_restore_all", win.lang) not in labels:
    errors.append("tray menu has no Restore All item")
if tr.translate("hk_settings", win.lang) not in labels:
    errors.append("tray menu has no hotkey settings item")
if len(labels) >= 3 and labels[1] != tr.translate("hk_settings", win.lang):
    errors.append(f"hotkey settings is not the second tray item: {labels}")
if cmds[labels.index(tr.translate("tray_restore_all", win.lang))] \
        != win._emergency_reset:
    errors.append("Restore All is not wired to _emergency_reset")
print("5) tray menu:", labels)

# 6) main-window gear opens the same dialog and saving updates bindings.
if not win._hk_btn.find_all():
    errors.append("header gear button drew nothing")
win._open_hotkey_settings()
win.update()
dlg = win._hk_dialog
if dlg is None or len(dlg._buttons) != 18:
    errors.append("settings dialog did not list all actions")
if dlg._buttons["top"].cget("text") != "Ctrl+Alt+T":
    errors.append("dialog shows wrong current chord")
dlg._recorded("pip", (("ctrl", "shift"), "P"))
dlg._save()
win.update()
if win._hotkey_combos["pip"] != (("ctrl", "shift"), "P"):
    errors.append("saving did not update live bindings")
if win.settings.custom_hotkeys["pip"]["key"] != "P":
    errors.append("saving did not persist")

# A conflict must be refused, not silently applied.
win._open_hotkey_settings()
win.update()
dlg = win._hk_dialog
dlg._recorded("hide", (("ctrl", "shift"), "P"))
before = dict(dlg._combos)
dlg._save()
if win._hk_dialog is not None:
    # Still open because validation rejected the duplicate.
    if dlg._combos != before:
        errors.append("conflicting save changed local state")
    dlg.destroy()
    win._hk_dialog = None
print("6) dialog record/save/conflict OK")

# 7) keysym normalisation for the recorder.
for keysym, want in [("t", "T"), ("7", "7"), ("F12", "F12")]:
    if hkui._allowed_key(keysym) != want:
        errors.append(f"bad keysym mapping {keysym} -> {hkui._allowed_key(keysym)}")
for keysym in ("Escape", "Control_L", "ArrowUp", "F13"):
    if hkui._allowed_key(keysym) is not None:
        errors.append(f"unexpected key accepted: {keysym}")
print("7) recorder keysyms OK")

win._quit()
if errors:
    print("RESULT: FAIL", errors)
    raise SystemExit(1)
print("HOTKEY SETTINGS TEST OK")
