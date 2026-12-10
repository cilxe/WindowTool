"""Smoke test: create the full UI, run 2 seconds, then exit cleanly."""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"  # keep test window off the desktop

import sys
import traceback
import app as appmod

errors = []


def excepthook(t, v, tb):
    errors.append("".join(traceback.format_exception(t, v, tb)))


sys.excepthook = excepthook

try:
    win = appmod.MainWindow()
    win.after(2000, win._quit)
    win.mainloop()
except Exception:
    traceback.print_exc()
    sys.exit(1)

if errors:
    print("SMOKE TEST ERRORS:")
    for e in errors:
        print(e)
    sys.exit(1)
print("SMOKE TEST OK")
