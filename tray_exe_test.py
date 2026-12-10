"""Verify packaged exe: opt-in close minimizes to tray (process stays, window hides)."""
import ctypes
import json
import os
import subprocess
import time
from pathlib import Path

import winapi as w

exe = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dist", "WindowTool.exe")
# The packaged exe reads its settings from its own directory.
from settings import CONFIG_NAME  # noqa: E402
cfg = Path(exe).parent / CONFIG_NAME

# Preserve the user's real config while we test the opt-in behaviour.
original = cfg.read_text(encoding="utf-8") if cfg.exists() else None
data = json.loads(original) if original else {}
data["close_to_tray"] = True
cfg.parent.mkdir(parents=True, exist_ok=True)
cfg.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

env = os.environ.copy()
env["WINTOOL_TEST_OFFSCREEN"] = "1"
env["WINTOOL_TEST_FORCE_TRAY"] = "1"
env["WINTOOL_TEST_MUTEX_SUFFIX"] = f"_{os.getpid()}"
p = subprocess.Popen([exe], env=env, creationflags=0x08000000)  # CREATE_NO_WINDOW
try:
    target = None
    for _ in range(25):
        time.sleep(1)
        if p.poll() is not None:
            break
        for info in w.enumerate_windows():
            if info.class_name == "TkTopLevel" and "WindowTool - 窗口管理工具" in info.title:
                target = info.hwnd
                break
        if target:
            break

    print("window:", hex(target) if target else None)
    if not target:
        raise SystemExit("launch failed")

    # With the toggle on, X should hide the window but keep the process alive.
    ctypes.windll.user32.PostMessageW(target, 0x0010, 0, 0)
    time.sleep(2)
    alive = p.poll() is None
    visible = w.is_visible(target)
    print("after close: process alive =", alive, "; window visible =", visible)
    if not alive or visible:
        raise SystemExit("opt-in close did not minimize to tray")
    print("TRAY EXE TEST OK")
finally:
    if p.poll() is None:
        p.kill()
    if original is None:
        cfg.unlink(missing_ok=True)
    else:
        cfg.write_text(original, encoding="utf-8")
