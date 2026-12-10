"""Verify the packaged exe's close button via WM_CLOSE (title-based lookup)."""
import ctypes
import os
import subprocess
import time

import winapi as w

exe = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dist", "WindowTool.exe")
# Keep the exe's top-level window off-screen: it stays enumerable but never
# pops up on the desktop or steals foreground focus.
env = os.environ.copy()
env["WINTOOL_TEST_OFFSCREEN"] = "1"
# This test expects WM_CLOSE to exit, regardless of the user's saved tray
# preference.  The override is in-memory only and does not rewrite settings.
env["WINTOOL_TEST_FORCE_TRAY"] = "0"
env["WINTOOL_TEST_MUTEX_SUFFIX"] = f"_{os.getpid()}"
p = subprocess.Popen([exe], env=env, creationflags=0x08000000)  # CREATE_NO_WINDOW

target = None
# Wait until the window has been stable for two consecutive polls: the HWND
# appears a moment before Tk finishes wiring WM_DELETE_WINDOW, and closing it
# in that window of time just destroys the HWND and leaves the process alive
# with nothing left to receive WM_CLOSE (the "Close did not work" flake).
seen = None
for _ in range(25):
    time.sleep(0.5)
    if p.poll() is not None:
        break
    found = 0
    for info in w.enumerate_windows():
            # Ignore same-titled windows owned by this test process; the
            # packaged exe runs its UI in a child process, so do not compare
            # against p.pid (PyInstaller onefile spawns a second process).
            if (info.class_name == "TkTopLevel"
                    and "WindowTool - 窗口管理工具" in info.title
                    and w.get_pid(info.hwnd) != os.getpid()):
                found = info.hwnd
                break
    if found and found == seen:
        target = found
        break
    seen = found

print("poll:", p.poll(), "target:", hex(target) if target else None)
if not target:
    p.kill()
    raise SystemExit("Could not find window")

# Extra settle time: onefile boot + Tk attribute passes finish here.
time.sleep(1.5)
for attempt in range(6):
    if not w.is_window(target):
        # The HWND went away without the process exiting; re-resolve it.
        for info in w.enumerate_windows():
            if (info.class_name == "TkTopLevel"
                    and "WindowTool - 窗口管理工具" in info.title
                    and w.get_pid(info.hwnd) != os.getpid()):
                target = info.hwnd
                break
    if w.is_window(target):
        ctypes.windll.user32.PostMessageW(target, 0x0010, 0, 0)  # WM_CLOSE
    time.sleep(1.5)
    rc = p.poll()
    if rc is not None:
        break
    print("retry close, attempt", attempt + 1)
print("Exit code after WM_CLOSE:", rc)
if rc is None:
    p.kill()
    raise SystemExit("Close did not work")
print("Close exit OK")
