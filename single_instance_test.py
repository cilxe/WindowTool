"""Verify single-instance mutex and existing-window lookup (no popups/focus)."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import app as appmod
import winapi as w

first, handle = w.acquire_single_instance()
assert first, "first instance should acquire the mutex"
second, handle2 = w.acquire_single_instance()
assert not second, "second instance must be rejected"
assert handle2 is None
print("1) named mutex rejects a second instance")

win = appmod.MainWindow()
win.update()
existing = w.find_window_by_title("WindowTool - 窗口管理工具")
assert existing and w.is_window(existing), (existing, win.title())
print("2) existing instance window found:", hex(existing))

win._quit()
print("SINGLE INSTANCE OK")
