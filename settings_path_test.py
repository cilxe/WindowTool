"""Settings file lives next to the app as windowTool_settings.json.

Legacy %APPDATA% and WindowTool_setting configs migrate once. All paths are
temporary - the real user settings are never touched.
"""
import json
import sys
import tempfile
from pathlib import Path

import settings as sm

ok = True


def check(label, cond, detail=""):
    global ok
    print(("OK   " if cond else "FAIL ") + label + (f"  {detail}" if detail else ""))
    ok = ok and bool(cond)


check("config name is windowTool_settings.json",
      sm.CONFIG_NAME == "windowTool_settings.json", sm.CONFIG_NAME)
check("default file sits next to source",
      sm.CONFIG_FILE.parent == Path(sm.__file__).resolve().parent,
      str(sm.CONFIG_FILE))

with tempfile.TemporaryDirectory() as td:
    root = Path(td)

    # 1) Frozen build resolves to the exe's directory, not _MEIPASS or cwd.
    dist = root / "dist"
    dist.mkdir()
    fake_exe = dist / "WindowTool.exe"
    fake_exe.write_bytes(b"")
    was_frozen = getattr(sys, "frozen", False)
    old_exe = sys.executable
    try:
        sys.frozen = True
        sys.executable = str(fake_exe)
        check("frozen exe directory", sm._app_dir() == dist, str(sm._app_dir()))
    finally:
        if was_frozen:
            sys.frozen = True
        elif hasattr(sys, "frozen"):
            del sys.frozen
        sys.executable = old_exe

    # 2) save/load use the redirected file name.
    old_file, old_dir = sm.CONFIG_FILE, sm.CONFIG_DIR
    cfg = root / sm.CONFIG_NAME
    sm.CONFIG_FILE, sm.CONFIG_DIR = cfg, root
    try:
        sm.Settings(language="en", ui_theme="dark").save()
        check("settings saved to app dir",
              cfg.is_file() and cfg.name == "windowTool_settings.json")
        check("language persisted", sm.Settings.load().language == "en")
    finally:
        sm.CONFIG_FILE, sm.CONFIG_DIR = old_file, old_dir

    # 3) WindowTool_setting is renamed to the new name, not duplicated.
    rename_dir = root / "renamed"
    rename_dir.mkdir()
    renamed = rename_dir / sm.CONFIG_NAME
    old_name = rename_dir / sm.OLD_CONFIG_NAME
    old_name.write_text(json.dumps({"language": "zh", "close_to_tray": True}),
                        encoding="utf-8")
    old_default, old_legacy, old_old = (
        sm.DEFAULT_CONFIG_FILE, sm.LEGACY_CONFIG_FILE, sm.OLD_CONFIG_FILE)
    sm.DEFAULT_CONFIG_FILE, sm.OLD_CONFIG_FILE = renamed, old_name
    sm.CONFIG_FILE, sm.LEGACY_CONFIG_FILE = renamed, root / "unused_legacy.json"
    try:
        sm._migrate_legacy_config()
        check("old name renamed", renamed.exists() and not old_name.exists())
        check("renamed values kept",
              json.loads(renamed.read_text(encoding="utf-8"))["close_to_tray"] is True)

        # If both names exist, the new one wins and the duplicate is retired.
        old_name.write_text(json.dumps({"language": "en"}), encoding="utf-8")
        sm._migrate_legacy_config()
        check("duplicate old name retired",
              not old_name.exists() and
              json.loads(renamed.read_text(encoding="utf-8"))["language"] == "zh")

        # 4) %APPDATA%/WindowTool/settings.json still migrates when no app-dir file exists.
        legacy = root / "legacy.json"
        legacy.write_text(json.dumps({"language": "zh", "close_to_tray": False}),
                          encoding="utf-8")
        legacy_dir = root / "from_legacy"
        legacy_dir.mkdir()
        target = legacy_dir / sm.CONFIG_NAME
        sm.DEFAULT_CONFIG_FILE, sm.OLD_CONFIG_FILE = target, legacy_dir / sm.OLD_CONFIG_NAME
        sm.LEGACY_CONFIG_FILE, sm.CONFIG_FILE = legacy, target
        sm._migrate_legacy_config()
        check("legacy config copied", target.exists())
        check("legacy values kept",
              json.loads(target.read_text(encoding="utf-8"))["close_to_tray"] is False)
        legacy.write_text(json.dumps({"language": "en", "close_to_tray": True}),
                          encoding="utf-8")
        sm._migrate_legacy_config()
        check("legacy migration runs once only",
              json.loads(target.read_text(encoding="utf-8"))["language"] == "zh")

        # 5) Tests that redirect CONFIG_FILE must not trigger migration.
        other = root / "isolated" / sm.CONFIG_NAME
        sm.CONFIG_FILE = other
        sm._migrate_legacy_config()
        check("redirected config never migrates", not other.exists())
    finally:
        sm.CONFIG_FILE = old_file
        sm.DEFAULT_CONFIG_FILE, sm.OLD_CONFIG_FILE, sm.LEGACY_CONFIG_FILE = (
            old_default, old_old, old_legacy)

print("SETTINGS PATH TEST OK" if ok else "SETTINGS PATH TEST FAILED")
raise SystemExit(0 if ok else 1)
