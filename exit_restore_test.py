"""Verify: quitting restores all windows; minimizing to tray does not.

Runs entirely off-screen (no popup, no focus steal).
"""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import settings as settings_mod
import app as appmod
import winapi as w

# Isolated config: never touch the user's real settings.json.
_tmp = tempfile.mkdtemp(prefix="wt_exit_")
settings_mod.CONFIG_DIR = Path(_tmp)
settings_mod.CONFIG_FILE = Path(_tmp) / "settings.json"
appmod.Settings = settings_mod.Settings

_fg0 = w.get_foreground()
root = appmod.MainWindow()
root.update()
errors = []


def make_scratch():
    import tkinter as tk
    win = tk.Toplevel(root)
    win.title("ExitRestoreTarget")
    win.geometry("240x160+-4000+-4000")
    win.update_idletasks()
    hwnd = w.get_root(win.winfo_id())
    w.set_exstyle(hwnd, w.get_exstyle(hwnd) |
                  w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
    w.set_pos(hwnd, -4000, -4000, 240, 160, activate=False)
    win.update_idletasks()
    return hwnd


hwnd = make_scratch()
try:
    # Apply effects that WindowTool persists, and register the state as the
    # controller would (so _restore_all_windows knows to undo them).
    w.set_topmost(hwnd, True)
    w.set_opacity(hwnd, 120)
    w.set_click_through(hwnd, True)
    st = settings_mod.WindowState(hwnd=hwnd, topmost=True, opacity=120,
                                  click_through=True)
    root.settings.windows[str(hwnd)] = st
    assert w.is_topmost(hwnd)
    assert w.get_opacity(hwnd) == 120
    assert str(hwnd) in root.settings.windows
    print("1) effects applied to scratch window")

    # Minimizing to tray must NOT restore anything.
    root.settings.close_to_tray = True
    root._on_close()
    root.update()
    assert w.is_topmost(hwnd), "tray minimize must not restore windows"
    assert w.get_opacity(hwnd) == 120, "tray minimize changed opacity"
    print("2) minimize-to-tray kept effects intact")

    # Real exit must restore everything and clear persisted state.
    # Prevent _quit() from destroying the Tk root so we can assert afterwards.
    real_destroy, real_quit = root.destroy, root.quit
    root.destroy = lambda: None
    root.quit = lambda: None
    try:
        root.settings.close_to_tray = False
        root._on_close()
    finally:
        root.destroy, root.quit = real_destroy, real_quit
    assert not w.is_topmost(hwnd), "exit did not clear topmost"
    # get_opacity returns 255 for a fully opaque window; on some builds the
    # layered-attribute query yields -1 after removing WS_EX_LAYERED, which
    # also means fully opaque. Either way it must no longer be 120.
    opacity_after = w.get_opacity(hwnd)
    assert opacity_after in (255, -1), \
        f"exit did not restore opacity (got {opacity_after})"
    assert not w.is_click_through(hwnd), "exit did not clear click-through"
    assert str(hwnd) not in root.settings.windows, "exit did not clear persisted state"
    print("3) exit restored window + cleared persisted state")
finally:
    # Clean up without re-triggering the restore path (already exited).
    try:
        w.set_topmost(hwnd, False)
        w.set_opacity(hwnd, 255)
        w.set_click_through(hwnd, False)
    except Exception:
        pass
    if _fg0 and w.is_window(_fg0):
        w.restore_foreground(_fg0)
    try:
        real_destroy
    except NameError:
        root.destroy()
        root.quit()

print("RESULT:", "FAIL " + "; ".join(errors) if errors else "ALL PASS")
if errors:
    raise SystemExit(1)
print("EXIT RESTORE TEST OK")
