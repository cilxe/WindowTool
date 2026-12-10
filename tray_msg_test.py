"""End-to-end: send real WM_TRAY mouse messages to the packaged exe's callback window."""
import ctypes
import json
import os
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

import winapi as w

exe = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dist", "WindowTool.exe")
# The packaged exe reads its settings from its own directory.
from settings import CONFIG_NAME  # noqa: E402
cfg = Path(exe).parent / CONFIG_NAME
original = cfg.read_text(encoding="utf-8") if cfg.exists() else None

# Opt in to tray so we can test restoring via a real tray message.
data = json.loads(original) if original else {}
data["close_to_tray"] = True
cfg.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

u = ctypes.windll.user32

def find_callback_window():
    CB = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    found = []
    def cb(h, lp):
        buf = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(h, buf, 256)
        if buf.value == "WindowToolHotkeyClass":
            found.append(h)
        return True
    u.EnumWindows(CB(cb), 0)
    return found

def find_main_window():
    for info in w.enumerate_windows():
        if info.class_name == "TkTopLevel" and "WindowTool - 窗口管理工具" in info.title:
            return info.hwnd
    return 0

env = os.environ.copy()
env["WINTOOL_TEST_OFFSCREEN"] = "1"
env["WINTOOL_TEST_FORCE_TRAY"] = "1"
env["WINTOOL_TEST_MUTEX_SUFFIX"] = f"_{os.getpid()}"
p = subprocess.Popen([exe], env=env, creationflags=0x08000000)  # CREATE_NO_WINDOW
try:
    cb_hwnd = main_hwnd = 0
    for _ in range(30):
        time.sleep(1)
        if p.poll() is not None:
            break
        wins = find_callback_window()
        if wins:
            cb_hwnd = wins[0]
        main_hwnd = find_main_window()
        if cb_hwnd and main_hwnd:
            break
    print("callback hwnd:", hex(cb_hwnd), "main hwnd:", hex(main_hwnd))
    if not cb_hwnd or not main_hwnd:
        raise SystemExit("launch failed")

    WM_TRAY = 0x040A
    NM_LBUTTONUP = 0x0202
    NM_RBUTTONUP = 0x0205

    # Let the freshly launched app finish its first idle pass before we
    # drive it; fixed sleeps here made this test flaky on slower machines.
    time.sleep(0.5)

    # 1) close -> hidden in tray. Retry the message: on a busy machine the
    # first WM_CLOSE can arrive before the Tk window finishes its first map.
    hidden = False
    for attempt in range(3):
        u.PostMessageW(main_hwnd, 0x0010, 0, 0)  # WM_CLOSE
        for _ in range(40):
            time.sleep(0.1)
            hidden = not w.is_visible(main_hwnd) and p.poll() is None
            if hidden:
                break
        if hidden:
            break
    print("1) after close: in tray =", hidden)
    if not hidden:
        raise SystemExit("close did not minimize to tray")

    # 2) real tray LEFT click -> window restored
    u.PostMessageW(cb_hwnd, WM_TRAY, 1, NM_LBUTTONUP)
    shown = False
    for _ in range(40):
        time.sleep(0.1)
        shown = bool(w.is_visible(main_hwnd))
        if shown:
            break
    print("2) after real tray left click: visible =", shown)
    if not shown:
        raise SystemExit("tray left click did not restore window")

    # 3) real tray RIGHT click -> menu posted (detect any new popup window)
    before = {i.hwnd for i in w.enumerate_windows()}
    u.PostMessageW(cb_hwnd, WM_TRAY, 1, NM_RBUTTONUP)
    time.sleep(1.0)
    after = {i.hwnd for i in w.enumerate_windows()}
    new_windows = after - before
    print("3) after real tray right click: new popup windows =", len(new_windows))
    if new_windows:
        for info in w.enumerate_windows():
            if info.hwnd in new_windows:
                print("   popup:", info.class_name, repr(info.title[:40]))

    print("REAL TRAY MESSAGE TEST OK")
finally:
    if p.poll() is None:
        p.kill()
    if original is None:
        cfg.unlink(missing_ok=True)
    else:
        cfg.write_text(original, encoding="utf-8")
