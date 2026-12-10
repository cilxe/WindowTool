"""Dark overlay must keep following after MOVEEND fires prematurely.

Windows can send EVENT_SYSTEM_MOVESIZEEND while a window is still being
dragged - notably when it crosses the screen edge and is dragged back.  In
that case the overlay used to leave drag mode mid-drag and follow DWM's
lagging visible bounds, so the real window became visible next to a stale
dark image.  This test reproduces that event order.

The target only moves toward negative (top-left, off-screen) coordinates,
so it never covers the user's foreground window.
"""
import os
os.environ["WINTOOL_TEST_HIDDEN"] = "1"

import sys
import time
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import darkmode as dm
import winapi as w

OBJID_WINDOW = 0
errors = []

_fg = w.get_foreground()
root = tk.Tk()
root.withdraw()
target = tk.Toplevel(root)
target.title("DarkOffscreenRegression")
target.geometry("300x200+0+0")
target.update_idletasks()
th = w.get_root(int(target.winfo_id()))
w.set_exstyle(th, w.get_exstyle(th) | w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
w.set_pos(th, 0, 0, 300, 200, activate=False)
w.restore_foreground(_fg)

ov = dm.DarkModeOverlay()
if not ov.toggle_for(th):
    errors.append("dark overlay did not enable")
else:
    t = ov.targets[th]

    def fire(event):
        ov._handle_winevent(event, th, OBJID_WINDOW)

    def check(label):
        # While moving, the overlay deliberately follows GetWindowRect (DWM's
        # visible bounds lag).  At rest it follows DWM's visible bounds so the
        # invisible resize border stays uncovered.
        want = w.get_overlay_rect(th, margin=2, raw=t.is_moving())
        if want[2] <= want[0] or want[3] <= want[1]:
            return  # fully off-screen: overlay is intentionally hidden
        got = w.get_rect(t.host)
        if got != want:
            errors.append(f"{label}: host {got} != wanted {want}")
        if t._hidden:
            errors.append(f"{label}: overlay hidden while target is on-screen")

    fire(dm.EVENT_SYSTEM_MOVESIZESTART)
    check("start")

    for x, y in ((0, 0), (-40, -30), (-90, -70), (-160, -120), (-250, -180)):
        w.set_pos(th, x, y, 300, 200, activate=False)
        fire(dm.EVENT_OBJECT_LOCATIONCHANGE)
        check(f"moving out to ({x},{y})")
    print("1) moved off-screen:", "OK" if not errors else errors[-1])

    # Premature END while the drag is really still going on.
    w.set_pos(th, -400, -300, 300, 200, activate=False)
    fire(dm.EVENT_SYSTEM_MOVESIZEEND)
    before = len(errors)
    print("2) premature MOVEEND:", "OK" if len(errors) == before else errors[-1])

    for x, y in ((-300, -250), (-200, -160), (-120, -90), (-60, -40), (0, 0)):
        w.set_pos(th, x, y, 300, 200, activate=False)
        fire(dm.EVENT_OBJECT_LOCATIONCHANGE)
        check(f"moving back to ({x},{y})")
    print("3) moved back:", "OK" if len(errors) == before else errors[-1])

    # The movement tail must expire so a resting window goes back to DWM's
    # accurate visible bounds and a periodic full capture can refresh content.
    time.sleep(0.2)
    if t.is_moving():
        errors.append("is_moving() stayed true after the drag stopped")
    ov.sync()
    check("after movement tail expired")
    print("4) tail expired:", "OK" if not errors else errors[-1])

    t._dragging = False
    ov.stop()

target.destroy()
root.destroy()

if errors:
    print("RESULT: FAIL", errors)
    raise SystemExit(1)
print("DARK OFFSCREEN REGRESSION OK")
