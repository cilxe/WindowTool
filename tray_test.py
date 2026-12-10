"""Test: assets, labels, top-right close-mode toggle, tray menu rename."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"  # keep test window off the desktop

import os
import time
import app as appmod
import settings as settingsmod
import winapi as w

win = appmod.MainWindow()
errors = []

# 1) icon assets exist
ico = appmod._resource_path("assets/icon.ico")
png = appmod._resource_path("assets/icon.png")
print("1) icon assets:", os.path.exists(ico), os.path.exists(png))
if not (os.path.exists(ico) and os.path.exists(png)):
    errors.append("icon assets missing")

# 2) reset button renamed
texts = []
def walk(widget):
    try:
        t = widget.cget("text")
        if isinstance(t, str) and t:
            texts.append(t)
    except Exception:
        pass
    for ch in widget.winfo_children():
        walk(ch)
walk(win)
joined = " | ".join(texts)
print("2) '恢复全部' present:", "恢复全部" in joined,
      "; '紧急恢复' gone:", "紧急恢复" not in joined)
if "恢复全部" not in joined or "紧急恢复" in joined:
    errors.append("label rename incorrect")

# 3) top-right toggle exists with correct default from Settings class
has_toggle = hasattr(win, "close_to_tray_var")
default_off = settingsmod.Settings().close_to_tray is False
toggle_off = has_toggle and (win.close_to_tray_var.get() is False)
print("3) top-right toggle:", has_toggle, "class default off:", default_off,
      "toggle default off:", toggle_off)
if not (has_toggle and default_off and toggle_off):
    errors.append("close-to-tray toggle default wrong")
print("   toggle text present:", "关闭后最小化到托盘" in joined)
if "关闭后最小化到托盘" not in joined:
    errors.append("toggle label missing")

# 3b) tray right-click menu exposes "退出应用"
captured = []
class FakeMenu:
    def __init__(self, *a, **k):
        pass
    def add_command(self, **kw):
        captured.append(kw.get("label"))
    def add_separator(self):
        pass
    def post(self, *a):
        pass
orig_menu = appmod.tk.Menu
appmod.tk.Menu = FakeMenu
try:
    win._on_tray(appmod.NM_RBUTTONUP)
finally:
    appmod.tk.Menu = orig_menu
print("3b) tray menu labels:", captured)
if "退出应用" not in captured or "退出" in captured:
    errors.append("tray menu exit label not renamed to 退出应用")

# 4) default close exits (mock _quit so the test window survives)
quit_called = [False]
orig_quit = win._quit
def fake_quit():
    quit_called[0] = True
win._quit = fake_quit
win.settings.close_to_tray = False
win._on_close()
time.sleep(0.1)
# In test mode the main window is withdrawn from startup, so we only assert
# that the default close path calls _quit(); it must not be shown or focused.
print("4) default close calls quit:", quit_called[0])
if not quit_called[0]:
    errors.append("default close did not exit")

# 5) opt-in close minimizes to tray, and setting persists
win.settings.close_to_tray = True
win.close_to_tray_var.set(True)
win._on_close_mode_change()
win.update()
win._on_close()
time.sleep(0.2)
hidden = win.state() == "withdrawn"
reloaded = settingsmod.Settings.load().close_to_tray
print("5) opt-in close hidden to tray:", hidden, "; persisted:", reloaded)
if not hidden or not reloaded:
    errors.append("opt-in close-to-tray failed")

# 6) tray restore runs, but test mode keeps the window off-screen so it
# never pops up on the user's desktop or steals foreground focus.
fg_before = w.get_foreground()
win._on_tray(appmod.NM_LBUTTONUP)
time.sleep(0.2)
still_hidden = win.state() == "withdrawn"
fg_after = w.get_foreground()
print("6) tray restore stays hidden in test mode:", still_hidden,
      "; focus unchanged:", fg_before == fg_after)
if not still_hidden or fg_before != fg_after:
    errors.append("tray restore popped a window or stole focus")

# restore default config for subsequent runs
win.settings.close_to_tray = False
win._quit = orig_quit
win._quit()
print("RESULT:", "FAIL " + "; ".join(errors) if errors else "ALL PASS")
if errors:
    raise SystemExit(1)
