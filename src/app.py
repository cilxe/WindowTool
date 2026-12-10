"""WindowTool - an independent Windows window manager built with the stdlib.

UI: tkinter (bundled with CPython on Windows)
Window control: ctypes Win32 APIs
No third-party GUI dependency, no code from WindowTop.

Features: always-on-top, opacity, click-through, PiP, crop, anchors,
multi-window full-window dark mode, dim overlay, tray icon,
global hotkeys.
"""
from __future__ import annotations

import ctypes
import os
import queue
import sys
import time
import threading
import webbrowser
from ctypes import wintypes

import tkinter as tk
from tkinter import ttk, messagebox

import winapi as w
import i18n as tr
import ui_icons
import ui_widgets as uw
import hotkey_settings as hkui
from darkmode import DarkModeOverlay
from rotation import RotationManager
from settings import Settings
from windowctl import WindowController

# ---- Visual design tokens (light / dark) ---------------------------------
# Keys map to Tk colour options.  Themes are applied to every registered
# widget by _apply_theme(); action buttons are handled separately so their
# active/inactive colours stay consistent with the tests' expectations.
UI_THEMES = {
    "light": {
        "root": "#F4F6FA", "surface": "#FFFFFF", "surface2": "#F8FAFD",
        "border": "#E3E8F0", "text": "#1B2436", "text2": "#64708A",
        "text3": "#9AA5BC", "header": "#F8FAFD", "sel_bg": "#E8F0FE",
        "sel_fg": "#1D4ED8", "list_bg": "#FFFFFF", "btn_bg": "#FFFFFF",
        "btn_fg": "#1B2436", "slot": "#F1F4F9", "accent": "#2f6fe0",
        "danger": "#E5484D", "danger_soft": "#FDECEC",
        "track": "#D6DEEA",
        # Theme-toggle icon colours: the moon is drawn dark on the light
        # header, the sun warm-amber on the dark header.
        "sun": "#BA7517", "moon": "#5A6480",
    },
    "dark": {
        "root": "#161B26", "surface": "#1E2532", "surface2": "#232B3A",
        "border": "#2E3849", "text": "#E6EBF5", "text2": "#9AA5BC",
        "text3": "#6B7690", "header": "#1E2532", "sel_bg": "#2B4570",
        "sel_fg": "#BBD4FF", "list_bg": "#1A202C", "btn_bg": "#2A3444",
        "btn_fg": "#E6EBF5", "slot": "#242D3D", "accent": "#5B8DEF",
        "danger": "#FF6369", "danger_soft": "#3A2026",
        "track": "#3A465A",
        # Bright amber so the "back to light" sun reads clearly on #1E2532.
        "sun": "#F5C451", "moon": "#AEB8CC",
    },
}

ACTION_ICONS = {
    "top": "pin", "pip": "pip", "crop": "crop", "freecrop": "freecrop",
    "dark": "dark", "click": "click", "dim": "dim",
    "rotate": "rotate",
}

# ------------------------------------------------------------ custom hotkeys ---
# Every action can be rebound to a three-key chord: two modifiers + one key.
# Defaults deliberately match the long-standing built-in shortcuts so an
# upgrade never silently changes how the tool behaves.
MOD_FLAGS = {
    "ctrl": w.MOD_CONTROL, "alt": w.MOD_ALT,
    "shift": w.MOD_SHIFT, "win": w.MOD_WIN,
}
MOD_ORDER = ("ctrl", "alt", "shift", "win")
EXTRA_VK = {f"F{i}": 0x6F + i for i in range(1, 13)}  # F1=0x70 .. F12=0x7B

# (action id, hotkey id, i18n label key, default (modifiers, key))
HOTKEY_ACTIONS = (
    ("top",      1,   "hk_top",     (("ctrl", "alt"),  "T")),
    ("pip",      2,   "hk_pip",     (("ctrl", "alt"),  "P")),
    ("hide",     3,   "hk_hide",    (("ctrl", "alt"),  "H")),
    ("op_down",  4,   "hk_op_down", (("ctrl", "alt"),  "O")),
    ("op_up",    5,   "hk_op_up",   (("ctrl", "alt"),  "I")),
    ("click",    6,   "hk_click",   (("ctrl", "alt"),  "C")),
    ("reset",    7,   "hk_reset",   (("ctrl", "alt"),  "R")),
    ("crop",     8,   "hk_crop",    (("ctrl", "alt"),  "X")),
    ("rotate",   9,   "hk_rotate",  (("ctrl", "shift"), "R")),
)
for _n in range(1, 10):
    HOTKEY_ACTIONS += ((f"anchor_{_n}", 99 + _n, "hk_anchor",
                        (("win",), str(_n))),)


def normalize_combo(mods, key):
    """Return a canonical ``((mod, mod), 'KEY')`` or raise ValueError."""
    got = []
    for m in (mods or ()):
        m = str(m).strip().lower()
        if m in MOD_FLAGS and m not in got:
            got.append(m)
    if len(got) != 2:
        raise ValueError("exactly two distinct modifiers are required")
    k = str(key or "").strip().upper()
    if k not in w.VK_MAP and k not in EXTRA_VK:
        raise ValueError("unsupported key")
    # Keep a stable, readable order (Ctrl, Alt, Shift, Win).
    return tuple(m for m in MOD_ORDER if m in got), k


def combo_flags(mods) -> int:
    return w.MOD_NOREPEAT | sum(MOD_FLAGS[m] for m in mods)


def combo_vk(key: str) -> int:
    return w.VK_MAP.get(key, EXTRA_VK.get(key, 0))


def combo_text(mods, key) -> str:
    return "+".join([*(m.capitalize() for m in mods), key])


def build_hotkeys(custom: dict | None = None):
    """Return ``(bindings, combos)`` from saved overrides.

    bindings: ``[(hid, flags, vk), ...]`` consumed by HotkeyThread.
    combos:   ``{action_id: ((mods), 'KEY')}`` for the settings dialog.
    """
    custom = custom if isinstance(custom, dict) else {}
    bindings, combos = [], {}
    for action_id, hid, _label, default in HOTKEY_ACTIONS:
        mods, key = default
        raw = custom.get(action_id)
        if isinstance(raw, dict):
            try:
                mods, key = normalize_combo(raw.get("mods"), raw.get("key"))
            except (ValueError, TypeError):
                pass  # a hand-edited bad entry must not break startup
        combos[action_id] = (tuple(mods), key)
        bindings.append((hid, combo_flags(mods), combo_vk(key)))
    return bindings, combos


def validate_combos(combos: dict) -> str | None:
    """Return an error message if two actions share the same chord."""
    seen = {}
    for action_id, (mods, key) in combos.items():
        signature = (tuple(sorted(mods)), key)
        if signature in seen:
            return f"conflict: {seen[signature]} / {action_id}"
        seen[signature] = action_id
    return None

# Tk maps its root before Python code can withdraw it, which briefly made the
# hidden test window the foreground window.  Remember the window that was
# focused when the test process imported us and give focus back after hiding.
_TEST_FOREGROUND_AT_IMPORT = (
    w.get_foreground()
    if w.IS_WINDOWS and (os.environ.get("WINTOOL_TEST_HIDDEN") == "1"
                         or os.environ.get("WINTOOL_TEST_OFFSCREEN") == "1") else 0)

# Single source of truth for the version shown in the header.  Bump these in
# one place instead of hunting through the UI text.
APP_VERSION = "v1.0"
APP_UPDATED = "2026-12-05 01:50"  # last update time (minute precision), shown after the version

# Held for the process lifetime by main(); prevents a second WindowTool.
_SINGLE_INSTANCE_MUTEX = None

# ---------------------------------------------------------------- tray icon ----
TRAY_ICON = None
WM_USER = 0x0400
WM_TRAY = WM_USER + 10
# Shell passes the mouse message identifier in LOWORD(lParam) of the
# callback message. These are the real WM_* values, not the NM_* codes.
NM_LBUTTONUP = 0x0202   # WM_LBUTTONUP
NM_RBUTTONUP = 0x0205   # WM_RBUTTONUP
NM_LBUTTONDBLCLK = 0x0203  # WM_LBUTTONDBLCLK

# Ctrl+Alt+left-drag pans the cropped area of a window.
VK_LBUTTON = 0x01
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD), ("Data4", ctypes.c_byte * 8)]


WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                             wintypes.WPARAM, wintypes.LPARAM)

# WinEvent hook: react to a target moving/resizing immediately instead of
# waiting for the next 30 ms timer tick, which is what leaves a light edge
# visible while a window is dragged.
EVENT_OBJECT_LOCATIONCHANGE = 0x800B
EVENT_SYSTEM_MOVESIZESTART = 0x0003
EVENT_SYSTEM_MOVESIZEEND = 0x0004
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002
OBJID_WINDOW = 0
WINEVENTPROC = ctypes.WINFUNCTYPE(
    None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
    wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)

if w.IS_WINDOWS:
    _u32 = ctypes.windll.user32
    _u32.SetWinEventHook.argtypes = [
        wintypes.UINT, wintypes.UINT, wintypes.HINSTANCE, WINEVENTPROC,
        wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
    _u32.SetWinEventHook.restype = wintypes.HANDLE
    _u32.UnhookWinEvent.argtypes = [wintypes.HANDLE]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uTimeoutOrVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
        ("guidItem", GUID),
        ("hBalloonIcon", wintypes.HICON),
    ]


NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NIM_ADD = 0x00000000
NIM_DELETE = 0x00000002


def _resource_path(relative: str) -> str:
    """Resolve a bundled asset path for both source runs and PyInstaller."""
    import os
    import sys
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative)


def make_default_icon():
    """Load our custom icon; fall back to the system application icon."""
    user32 = ctypes.windll.user32
    user32.LoadImageW.restype = wintypes.HICON
    user32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR,
                                  wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    icon_path = _resource_path("assets/icon.ico")
    IMAGE_ICON = 1
    LR_LOADFROMFILE = 0x00000010
    if os.path.exists(icon_path):
        h = user32.LoadImageW(None, icon_path, IMAGE_ICON, 32, 32, LR_LOADFROMFILE)
        if h:
            return h
    user32.LoadIconW.restype = wintypes.HICON
    return user32.LoadIconW(None, ctypes.cast(1, wintypes.LPCWSTR))  # IDI_APPLICATION


def add_tray(hwnd: int, tip: str):
    global TRAY_ICON
    nid = NOTIFYICONDATAW()
    nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
    nid.hWnd = hwnd
    nid.uID = 1
    nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
    nid.uCallbackMessage = WM_TRAY
    nid.hIcon = make_default_icon()
    nid.szTip = tip[:127]
    TRAY_ICON = nid
    return ctypes.windll.shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))


def remove_tray():
    if TRAY_ICON is not None:
        ctypes.windll.shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(TRAY_ICON))


# ------------------------------------------------------------- hotkey thread ---
class HotkeyThread(threading.Thread):
    """Dedicated Win32 message loop for hotkeys and tray icon messages."""

    def __init__(self, callback, lang: str = tr.LANG_ZH, bindings=None):
        super().__init__(daemon=True)
        self.callback = callback
        self.lang = lang
        # (hid, modifier flags, virtual key) - built from saved settings so
        # re-binding an action does not require restarting the whole app.
        self.bindings = list(bindings) if bindings is not None else []
        self.events: queue.Queue[tuple] = queue.Queue()
        self._hwnd = 0

    def run(self):
        if not w.IS_WINDOWS:
            return
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        wc = WNDCLASSW()
        wc.lpfnWndProc = WNDPROC(lambda h, m, wp, lp: self._wndproc(h, m, wp, lp))
        wc.hInstance = kernel32.GetModuleHandleW(None)
        wc.lpszClassName = "WindowToolHotkeyClass"
        user32.RegisterClassW(ctypes.byref(wc))
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        self._hwnd = user32.CreateWindowExW(
            0, "WindowToolHotkeyClass", "WindowToolHotkey", 0,
            0, 0, 1, 1, None, None, wc.hInstance, None
        )
        add_tray(int(self._hwnd), tr.translate("tray_tooltip", self.lang))

        # Register whatever the user configured (defaults preserve the old
        # Ctrl+Alt+* / Ctrl+Shift+R / Win+1..9 layout).
        for hid, flags, vk in self.bindings:
            if vk:
                w.register_hotkey(int(self._hwnd), hid, flags, vk)

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _wndproc(self, hwnd, msg, wp, lp):
        if msg == w.WM_HOTKEY:
            self.events.put(("hotkey", int(wp)))
            return 0
        if msg == WM_TRAY:
            self.events.put(("tray", int(lp)))
            return 0
        user32 = ctypes.windll.user32
        user32.DefWindowProcW.restype = ctypes.c_ssize_t
        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT,
                                          wintypes.WPARAM, wintypes.LPARAM]
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def stop(self):
        remove_tray()
        if self._hwnd:
            for hid, _flags, _vk in self.bindings:
                w.unregister_hotkey(int(self._hwnd), hid)
            ctypes.windll.user32.PostMessageW(self._hwnd, 0x0010, 0, 0)  # WM_CLOSE


# ------------------------------------------------------------- dim overlay -----
class _DimWindow(tk.Toplevel):
    """One click-through dim sheet attached to one target window."""

    def __init__(self, master, manager: "DimOverlayManager", hwnd: int):
        super().__init__(master)
        self.manager = manager
        self.hwnd = hwnd
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", False, "-alpha", 0.43, "-toolwindow", True)
        self.configure(bg="#000000", bd=0, highlightthickness=0)
        self._job = None
        self._clickthrough_hwnd = 0
        self._dead = False
        self._dragging = False
        # MOVESIZESTART/END do not always pair (maximize/snap/fullscreen send
        # START without END).  Without a timeout the sheet stays in drag-only
        # mode and stops following, so remember when dragging began.
        self._drag_started = 0.0
        self._drag_end_ticks = 0
        # A WinEvent callback must never call Tk methods (geometry/deiconify/
        # update_idletasks re-enter Tk's event pump and can crash the process,
        # especially during a maximize/restore flood).  The callback only
        # marks this flag; _tick (a Tk after callback) does the real sync.
        self._pending_sync = False
        # Do NOT apply click-through here: while withdrawn, winfo_id() is not
        # yet tied to the real top-level HWND (GA_ROOT == winfo_id), so the
        # style would be applied to the wrong window and never take effect.

    def _winid(self) -> int:
        """Real top-level Win32 HWND of this overlay (GA_ROOT of winfo_id)."""
        inner = int(self.winfo_id())
        return w.get_root(inner)

    def _apply_click_through(self, force: bool = False):
        """Make the real top-level overlay window click-through."""
        if not w.IS_WINDOWS:
            return
        hwnd = self._winid()
        if not hwnd or (hwnd == self._clickthrough_hwnd and not force):
            return
        ex = w.get_exstyle(hwnd)
        need = w.WS_EX_TRANSPARENT | w.WS_EX_NOACTIVATE | w.WS_EX_LAYERED
        w.set_exstyle(hwnd, ex | need)
        self._clickthrough_hwnd = hwnd

    def _sync(self):
        """Position the sheet on the target without changing focus."""
        if self._dead:
            return
        if not self.hwnd or not w.is_window(self.hwnd):
            self.manager.stop(self.hwnd)
            return
        # Hide the sheet while the target is minimized/hidden instead of
        # leaving a dim rectangle trailing on the desktop.
        if w.is_minimized(self.hwnd) or not w.is_visible(self.hwnd):
            if self.state() != "withdrawn":
                self.withdraw()
            return

        # A two-pixel expansion covers DWM's light frame that used to show
        # around a dragged window; crop areas stay exact.  During a drag (and
        # for a few frames after it) use the raw rect: DWM's visible bounds
        # lag while the window is moving.
        use_raw = self._dragging or self._drag_end_ticks > 0
        r = w.get_overlay_rect(self.hwnd, margin=2, raw=use_raw)
        if self._drag_end_ticks:
            self._drag_end_ticks -= 1
        if r[2] <= r[0] or r[3] <= r[1]:
            if self.state() != "withdrawn":
                self.withdraw()
            return
        ww, hh = r[2] - r[0], r[3] - r[1]
        if self.state() == "withdrawn":
            # Give Tk a starting position BEFORE mapping so the sheet never
            # flashes at the desktop origin.
            self.geometry(f"{ww}x{hh}+{r[0]}+{r[1]}")
            self.deiconify()
            self.attributes("-topmost", False, "-alpha", 0.43)
            # Tk only creates the real top-level HWND after idle tasks run.
            self.update_idletasks()

        # Direct Win32 positioning avoids Tk's asynchronous geometry queue,
        # which otherwise lags one frame behind a dragged window.
        hwnd = self._winid()
        if not hwnd:
            return
        w.set_pos(hwnd, r[0], r[1], ww, hh, activate=False)
        self._apply_click_through(force=True)
        # Park directly above the target instead of staying topmost: a window
        # dragged over the target covers the sheet instead of being dimmed.
        w.follow_target_zorder(hwnd, self.hwnd)

    def _follow_win32_only(self):
        """Follow a target with pure Win32 calls - NO Tk method at all.

        WinEvent callbacks run inside Tk's message pump.  Calling geometry(),
        deiconify() or update_idletasks() there re-enters Tk and can crash the
        process during a maximize/restore event flood.  This method only moves
        an already-mapped sheet via SetWindowPos; if a size change or state
        change needs Tk work, it defers to _tick via _pending_sync.
        """
        if self._dead or not self.hwnd or not w.is_window(self.hwnd):
            return
        if w.is_minimized(self.hwnd) or not w.is_visible(self.hwnd):
            self._pending_sync = True
            return
        hwnd = self._clickthrough_hwnd
        if not hwnd or not w.is_window(hwnd):
            self._pending_sync = True  # not mapped yet -> let _tick do it
            return
        r = w.get_overlay_rect(self.hwnd, margin=2, raw=True)
        if r[2] <= r[0] or r[3] <= r[1]:
            self._pending_sync = True
            return
        ww, hh = r[2] - r[0], r[3] - r[1]
        cur = w.get_rect(hwnd)
        if (cur[2] - cur[0], cur[3] - cur[1]) != (ww, hh):
            self._pending_sync = True  # maximize/restore -> full sync in _tick
            return
        w.set_pos(hwnd, r[0], r[1], ww, hh, activate=False)
        w.follow_target_zorder(hwnd, self.hwnd)

    def _move_only(self):
        """Follow a dragged target with a lightweight Win32 SetWindowPos.

        The dim sheet is only a black rectangle, so a mouse drag never needs
        Tk geometry updates or Z-order churn on every LOCATIONCHANGE event.
        """
        if self._dead:
            return
        if not self.hwnd or not w.is_window(self.hwnd):
            self.manager.stop(self.hwnd)
            return
        # A maximize/snap may leave _dragging stuck; expire it here too so a
        # direct move-only call still returns to full sync.
        if self._drag_started > 0 and (time.monotonic() - self._drag_started) > 2.0:
            self._dragging = False
            self._drag_started = 0.0
            self._drag_end_ticks = 2
            self._sync()
            return
        if w.is_minimized(self.hwnd) or not w.is_visible(self.hwnd):
            if self.state() != "withdrawn":
                self.withdraw()
            return
        r = w.get_overlay_rect(self.hwnd, margin=2, raw=True)
        if r[2] <= r[0] or r[3] <= r[1]:
            if self.state() != "withdrawn":
                self.withdraw()
            return
        hwnd = self._winid()
        if not hwnd or self.state() == "withdrawn":
            self._sync()
            return
        ww, hh = r[2] - r[0], r[3] - r[1]
        # A maximize/restore during a drag changes the sheet size; re-run the
        # full sync so geometry, click-through and Z order are all reapplied.
        sheet = w.get_rect(hwnd)
        if (sheet[2] - sheet[0], sheet[3] - sheet[1]) != (ww, hh):
            self._sync()
            return
        w.set_pos(hwnd, r[0], r[1], ww, hh, activate=False)
        self._apply_click_through()
        w.follow_target_zorder(hwnd, self.hwnd)

    def _tick(self):
        if self._dead:
            return
        # Expire a stuck drag state: maximizing or snapping a window often
        # fires MOVESIZESTART but never MOVESIZEEND, which otherwise leaves
        # the sheet frozen in lightweight move-only mode.
        if (self._dragging and self._drag_started > 0
                and (time.monotonic() - self._drag_started) > 2.0):
            self._dragging = False
            self._drag_started = 0.0
            self._drag_end_ticks = 2
            self._pending_sync = True
        # _tick runs inside Tk's own after callback - the ONLY safe place to
        # call geometry()/deiconify()/update_idletasks().  Any Tk work queued
        # from WinEvent callbacks is drained here.
        if self._pending_sync:
            self._pending_sync = False
            self._sync()
        elif self._dragging:
            self._move_only()
        else:
            self._sync()
        if not self._dead:
            self._job = self.manager.master.after(30, self._tick)

    def stop(self):
        self._dead = True
        if self._job:
            try:
                self.manager.master.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        self._clickthrough_hwnd = 0
        try:
            self.destroy()
        except Exception:
            pass


class DimOverlayManager:
    """Independent dim sheets - allows several windows at the same time."""

    def __init__(self, master):
        self.master = master
        self.windows: dict[int, _DimWindow] = {}
        self._hook = None
        self._move_hook = None
        self._proc = None
        self._syncing = False
        # hwnd -> force; a MOVEEND force wins over queued move events.
        self._pending: dict[int, bool] = {}

    @property
    def available(self) -> bool:
        return bool(self.windows)

    @property
    def hwnd(self) -> int:
        """Legacy single-target accessor; returns the first active target."""
        return next(iter(self.windows), 0)

    def is_active_for(self, hwnd: int) -> bool:
        return bool(hwnd and hwnd in self.windows)

    def active_hwnds(self) -> list[int]:
        return list(self.windows)

    def window_for(self, hwnd: int) -> _DimWindow | None:
        return self.windows.get(hwnd)

    def toggle_for(self, hwnd: int) -> bool:
        if not hwnd:
            return False
        if hwnd in self.windows:
            self.stop(hwnd)
            return False
        self._install_hook()
        overlay = _DimWindow(self.master, self, hwnd)
        self.windows[hwnd] = overlay
        overlay._sync()
        if not overlay._dead:
            overlay._job = self.master.after(30, overlay._tick)
        return True

    def _install_hook(self):
        if not w.IS_WINDOWS or self._hook:
            return
        try:
            self._proc = WINEVENTPROC(self._on_winevent)
            self._hook = _u32.SetWinEventHook(
                EVENT_OBJECT_LOCATIONCHANGE, EVENT_OBJECT_LOCATIONCHANGE,
                None, self._proc, 0, 0,
                WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)
        except Exception:
            self._hook = None
        if self._hook:
            try:
                self._move_hook = _u32.SetWinEventHook(
                    EVENT_SYSTEM_MOVESIZESTART, EVENT_SYSTEM_MOVESIZEEND,
                    None, self._proc, 0, 0,
                    WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)
            except Exception:
                self._move_hook = None

    def _unhook(self):
        if w.IS_WINDOWS:
            for hook in (self._move_hook, self._hook):
                if hook:
                    try:
                        _u32.UnhookWinEvent(hook)
                    except Exception:
                        pass
        self._hook = None
        self._move_hook = None
        self._proc = None

    def _on_winevent(self, hook, event, hwnd, id_object, id_child, thread, evtime):
        # WinEvent callbacks must never let an exception escape: doing so can
        # crash the whole process during a drag/maximize.
        try:
            self._handle_winevent(event, int(hwnd or 0), id_object)
        except Exception:
            pass

    def _handle_winevent(self, event: int, hwnd: int, id_object: int) -> None:
        if event in (EVENT_SYSTEM_MOVESIZESTART, EVENT_SYSTEM_MOVESIZEEND):
            root = w.get_root(hwnd) if hwnd else 0
            overlay = self.windows.get(root) or self.windows.get(hwnd)
            if overlay:
                starting = event == EVENT_SYSTEM_MOVESIZESTART
                overlay._dragging = starting
                overlay._drag_started = time.monotonic() if starting else 0.0
                overlay._drag_end_ticks = 0 if starting else 2
                self._queue_sync(overlay.hwnd, force=not starting)
            return
        if id_object != OBJID_WINDOW:
            return
        root = w.get_root(hwnd) if hwnd else 0
        overlay = self.windows.get(root) or self.windows.get(hwnd)
        if not overlay:
            return
        self._queue_sync(overlay.hwnd, force=False)

    def _queue_sync(self, hwnd: int, force: bool = False):
        if self._syncing:
            self._pending[hwnd] = self._pending.get(hwnd, False) or force
            return
        self._syncing = True
        try:
            overlay = self.windows.get(hwnd)
            if overlay:
                # force events (MOVEEND / size change) need a full sync; do
                # it in the Tk tick, never inside the WinEvent callback.
                overlay._pending_sync = overlay._pending_sync or bool(force)
                if not overlay._pending_sync:
                    overlay._follow_win32_only()
        except Exception:
            pass
        finally:
            self._syncing = False
            pending = list(self._pending.items())
            self._pending.clear()
            for h, f in pending:
                overlay = self.windows.get(h)
                if not overlay:
                    continue
                try:
                    overlay._pending_sync = overlay._pending_sync or bool(f)
                except Exception:
                    pass

    def stop(self, hwnd: int | None = None):
        """Stop one target, or every target when *hwnd* is None."""
        if hwnd is None:
            for overlay in list(self.windows.values()):
                overlay.stop()
            self.windows.clear()
            self._pending.clear()
            self._unhook()
            return
        overlay = self.windows.pop(hwnd, None)
        if overlay:
            overlay.stop()
        self._pending.pop(hwnd, None)
        if not self.windows:
            self._unhook()

    def _stop(self):
        """Backward-compatible alias used by older tests."""
        self.stop()


# ------------------------------------------------------------- crop selector -----
class CropSelector(tk.Toplevel):
    """Full-screen selector: drag a rectangle or draw a freehand lasso."""

    def __init__(self, master, target_rect: tuple[int, int, int, int],
                 freehand: bool = False, lang: str = tr.LANG_ZH):
        super().__init__(master)
        self.lang = lang
        self.result: tuple[int, int, int, int] | None = None
        self.result_points: list[tuple[int, int]] | None = None
        self.result_mode = "rect"
        self._target = target_rect
        self._freehand = freehand
        self._start = None
        self._box = None
        self._points: list[tuple[int, int]] = []
        self._line = None

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.32)
        self.configure(bg="#101820")
        try:
            u = ctypes.windll.user32
            x = u.GetSystemMetrics(76)   # SM_XVIRTUALSCREEN
            y = u.GetSystemMetrics(77)   # SM_YVIRTUALSCREEN
            sw = u.GetSystemMetrics(78)  # SM_CXVIRTUALSCREEN
            sh = u.GetSystemMetrics(79)  # SM_CYVIRTUALSCREEN
        except Exception:
            x, y, sw, sh = 0, 0, self.winfo_screenwidth(), self.winfo_screenheight()
        self._origin = (x, y)
        self.geometry(f"{sw}x{sh}+{x}+{y}")
        # Test harness must never flash a full-screen selector on the desktop.
        if os.environ.get("WINTOOL_TEST_HIDDEN") == "1":
            self.withdraw()

        self.canvas = tk.Canvas(self, bg="#101820", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        l, t, r, b = target_rect
        self.canvas.create_rectangle(
            l - x, t - y, r - x, b - y, outline="#7fb2ff", width=2, dash=(6, 4))
        hint = (tr.translate("crop_hint_free", self.lang) if freehand else
                tr.translate("crop_hint_rect", self.lang))
        self.canvas.create_text(
            (l + r) // 2 - x, max(12, t - y - 16),
            text=hint, fill="#dbe8ff", font=("Segoe UI", 11), anchor="s")

        self.bind("<ButtonPress-1>", self._free_press if freehand else self._press)
        self.bind("<B1-Motion>", self._free_drag if freehand else self._drag)
        self.bind("<ButtonRelease-1>", self._free_release if freehand else self._release)
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self._default_rect())
        self.grab_set()
        self.focus_set()

    def _pos(self, event):
        return event.x_root - self._origin[0], event.y_root - self._origin[1]

    def _press(self, event):
        self._start = self._pos(event)

    def _drag(self, event):
        if not self._start:
            return
        x, y = self._pos(event)
        if self._box:
            self.canvas.coords(self._box, self._start[0], self._start[1], x, y)
        else:
            self._box = self.canvas.create_rectangle(
                self._start[0], self._start[1], x, y,
                outline="#ff5a5f", width=3, fill="#4aa3ff", stipple="gray25")

    def _release(self, event):
        if not self._start:
            return
        x, y = self._pos(event)
        l, t, r, b = self._target
        ox, oy = self._origin
        rect = (max(min(self._start[0], x) + ox, l),
                max(min(self._start[1], y) + oy, t),
                min(max(self._start[0], x) + ox, r),
                min(max(self._start[1], y) + oy, b))
        self._start = None
        if rect[2] - rect[0] >= 20 and rect[3] - rect[1] >= 20:
            self.result = rect
        self.destroy()

    def _default_rect(self):
        l, t, r, b = self._target
        ww, hh = r - l, b - t
        self.result = (l + int(ww * 0.2), t + int(hh * 0.2),
                       r - int(ww * 0.2), b - int(hh * 0.2))
        self.destroy()

    # ---- freehand lasso ----
    def _free_press(self, event):
        x, y = self._pos(event)
        l, t, r, b = self._target
        x, y = max(l, min(x, r)), max(t, min(y, b))  # stay on the target
        self._points = [(x, y)]
        self._line = self.canvas.create_line(
            x, y, x, y, fill="#ff5a5f", width=3, smooth=True)

    def _free_drag(self, event):
        if not self._points:
            return
        x, y = self._pos(event)
        l, t, r, b = self._target
        x, y = max(l, min(x, r)), max(t, min(y, b))
        px, py = self._points[-1]
        if abs(x - px) + abs(y - py) < 3:
            return  # throttle: keeps the polygon simple for GDI
        self._points.append((x, y))
        ox, oy = self._origin
        flat = [c for p in self._points for c in (p[0] - ox, p[1] - oy)]
        self.canvas.coords(self._line, *flat)

    def _free_release(self, event):
        if not self._points:
            return
        x, y = self._pos(event)
        l, t, r, b = self._target
        x, y = max(l, min(x, r)), max(t, min(y, b))
        if self._points[-1] != (x, y):
            self._points.append((x, y))
        if len(self._points) >= 3:
            xs = [p[0] for p in self._points]
            ys = [p[1] for p in self._points]
            if max(xs) - min(xs) >= 8 and max(ys) - min(ys) >= 8:
                self.result = (min(xs), min(ys), max(xs), max(ys))
                self.result_points = list(self._points)
                self.result_mode = "polygon"
        self.destroy()


# ------------------------------------------------------------------ main UI -----
class MainWindow(tk.Tk):
    ACTIVE_BG = "#d8f0dc"
    ACTIVE_FG = "#146c2e"

    def __init__(self):
        super().__init__()
        # Test harness: withdraw BEFORE any UI is built.  Creating widgets
        # maps the Tk top-level, so withdrawing at the end of __init__ still
        # showed a brief popup and stole foreground focus on every test run.
        self._test_hidden = os.environ.get("WINTOOL_TEST_HIDDEN") == "1"
        self._test_offscreen = os.environ.get("WINTOOL_TEST_OFFSCREEN") == "1"
        if not self._test_offscreen:
            # Tk maps the root at its default top-left position the moment
            # Tk() is constructed.  Hide it until the UI is fully built and
            # centred, otherwise the user sees a window flash at (0,0).
            self.withdraw()
        if self._test_hidden and not self._test_offscreen:
            # Return focus to whatever the user had before Tk's brief map.
            try:
                if (_TEST_FOREGROUND_AT_IMPORT
                        and w.is_window(_TEST_FOREGROUND_AT_IMPORT)
                        and _TEST_FOREGROUND_AT_IMPORT != int(self.winfo_id())):
                    w.restore_foreground(_TEST_FOREGROUND_AT_IMPORT)
            except Exception:
                pass
        self.settings = Settings.load()
        self.controller = WindowController(self.settings)
        self._hidden_windows: set[int] = set()
        self._closing = False
        self._admin_prompted = False
        # Test runs always start in Chinese: most tests assert Chinese button
        # labels, so a user's saved "en" choice must not break them.  i18n_test
        # explicitly switches language and verifies both, so English is still
        # fully covered.
        if self._test_hidden or self._test_offscreen:
            self.lang = tr.LANG_ZH
        else:
            self.lang = (self.settings.language
                         if self.settings.language in (tr.LANG_ZH, tr.LANG_EN)
                         else tr.LANG_ZH)
        self.title(tr.translate("app_title", self.lang))
        # The full UI needs ~756px of height.  The old 560x720 geometry clipped
        # the bottom refresh button / shortcut hint until the window was
        # enlarged; give it comfortable room instead.  Resizing is disabled so
        # the whole interface stays visible and the layout cannot be broken.
        # 620x880: the redesigned grouped panel needs ~30px more height than
        # the old flat layout so the fine-tune sliders stay fully visible.
        # Single atomic geometry call (see ui_widgets.center_window): no
        # top-left flash before the window is centred.
        uw.center_window(self, 620, 880)
        self.minsize(620, 880)
        self.resizable(False, False)
        if self._test_offscreen:
            # Packaged-exe tests still need a real, enumerable top-level
            # window, but it must never appear on the user's desktop or take
            # foreground focus.  Map it far off-screen instead.
            # Use Tk's own geometry: a direct Win32 SetWindowPos would be
            # overwritten by Tk's pending geometry on the next idle pass.
            self.geometry("620x880+-4000+-4000")
            hwnd = w.get_root(int(self.winfo_id()))
            w.set_exstyle(hwnd, w.get_exstyle(hwnd) |
                          w.WS_EX_NOACTIVATE | w.WS_EX_TOOLWINDOW)
            if _TEST_FOREGROUND_AT_IMPORT:
                w.restore_foreground(_TEST_FOREGROUND_AT_IMPORT)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.configure(bg="#f2f3f5")
        try:
            self.iconbitmap(_resource_path("assets/icon.ico"))
        except Exception:
            pass

        self.dim = DimOverlayManager(self)
        self.dark = DarkModeOverlay()
        self.rotation = RotationManager(self)
        self._rotation_slider_sync = False
        self._crop_drag: tuple[int, int, int] | None = None  # hwnd, last x, last y
        # Load saved custom chords before the tray/hotkey thread starts.
        self._hotkey_bindings, self._hotkey_combos = build_hotkeys(
            getattr(self.settings, "custom_hotkeys", None))
        self._hk_dialog = None
        self._build_ui()
        self.controller.reapply_all()
        self.rotation.reapply(
            (int(key), st.rotation) for key, st in self.settings.windows.items()
            if st.rotation)
        self.hotkeys = HotkeyThread(self._on_hotkey, self.lang,
                                    bindings=self._hotkey_bindings)
        self.hotkeys.start()
        self._poll_hotkeys()
        self._poll_foreground()
        self._poll_dark()
        self._poll_crop_drag()
        self._poll_refresh()
        # Show the main window on the taskbar by default: with -toolwindow the
        # panel vanished from the taskbar and became hard to find as soon as
        # another app was maximized.  The system tray remains an extra way in.
        # Test runs keep -toolwindow so off-screen scratch windows never add a
        # taskbar button or flash on screen.
        if self._test_hidden or self._test_offscreen:
            try:
                self.attributes("-toolwindow", True)
            except Exception:
                pass
        if self._test_offscreen:
            # Tk's -toolwindow attribute rewrites the extended style, so put
            # NOACTIVATE back afterwards.
            hwnd = w.get_root(int(self.winfo_id()))
            w.set_exstyle(hwnd, w.get_exstyle(hwnd) | w.WS_EX_NOACTIVATE)
        if self._test_hidden and _TEST_FOREGROUND_AT_IMPORT:
            # -toolwindow can briefly re-map the hidden window; restore focus
            # once more after all Tk attributes have been applied.
            w.restore_foreground(_TEST_FOREGROUND_AT_IMPORT)
        # Refreshing synchronously inside <Map> made the window show an
        # unpainted (see-through/black) client area for ~800ms when it was
        # restored from the taskbar: the rebuild ran before Tk had painted the
        # just-mapped window.  Let Tk paint first, then rebuild on idle.
        self.bind("<Map>", self._on_map_restored)
        self.refresh()
        # Already withdrawn at the top of __init__ for test runs.
        if self._test_hidden and not self._test_offscreen:
            # Some tests assert real widget geometry (caption wrap height,
            # button clipping).  A withdrawn window never lays out its
            # grandchildren, so map once far off-screen, let Tk compute
            # geometry, then hide again and give focus back.
            try:
                self.geometry("620x880+-4000+-4000")
                self.deiconify()
                self.update_idletasks()
                self.update()
                self.withdraw()
                self.geometry("620x880")
            except Exception:
                pass
            if _TEST_FOREGROUND_AT_IMPORT:
                try:
                    w.restore_foreground(_TEST_FOREGROUND_AT_IMPORT)
                except Exception:
                    pass
        elif not self._test_hidden and not self._test_offscreen:
            # Everything is laid out and centred; now show the real window.
            self.deiconify()

    def _hwnd(self) -> int:
        """Get the Win32 HWND for this Tk window via the Win32 API."""
        return int(self.winfo_id())

    def _own_hwnds(self) -> set[int]:
        """All top-level HWNDs belonging to this process (never act on them)."""
        import os
        pid = os.getpid()
        return {info.hwnd for info in w.enumerate_windows() if info.pid == pid}

    def _build_ui(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        lang = self.lang
        t = lambda key: tr.translate(key, lang)
        # Theme: honour the saved choice, but tests (headless) always start
        # light so their exact-colour assertions stay deterministic.
        if self._test_hidden or self._test_offscreen:
            self.ui_theme = "light"
        else:
            self.ui_theme = (self.settings.ui_theme
                             if getattr(self.settings, "ui_theme", "light") in ("light", "dark")
                             else "light")
        P = UI_THEMES[self.ui_theme]  # palette shorthand
        # Active/inactive button colours.  Tests assert active buttons use
        # self.ACTIVE_BG and inactive ones are literally "white" in headless
        # (light) mode, so keep that exact value for the light theme.
        self.ACTIVE_BG = P["sel_bg"]
        self.ACTIVE_FG = P["sel_fg"]
        self._inactive_bg = "white" if self.ui_theme == "light" else P["btn_bg"]
        self._inactive_fg = P["btn_fg"]

        # Widgets whose text depends on the UI language.  On a language switch
        # we reconfigure them in place instead of rebuilding the whole tree
        # (which would lose list selection, slider values and button states).
        self._i18n_widgets: list[tuple[tk.Widget, str]] = []
        # Widgets that need recolouring on a theme switch: (widget, {option: key}).
        self._theme_widgets: list[tuple[tk.Widget, dict]] = []
        # Keep PhotoImage refs alive for the lifetime of the UI.
        self._icon_images: dict[tuple[str, bool], tk.PhotoImage] = {}

        def icon(name, active=False):
            key = (name, active)
            if key not in self._icon_images:
                self._icon_images[key] = ui_icons.photo(name, active=active, master=self)
            return self._icon_images[key]

        def themed(widget, **opts):
            self._theme_widgets.append((widget, opts))
            return widget

        def labelled(master, key, **kwargs):
            widget = tk.Label(master, text=t(key), **kwargs)
            self._i18n_widgets.append((widget, key))
            return widget

        def button(master, key, **kwargs):
            widget = tk.Button(master, text=t(key), **kwargs)
            self._i18n_widgets.append((widget, key))
            return widget

        self.configure(bg=P["root"])

        # ---- header -------------------------------------------------------
        # A light surface card with a brand row and a settings row, mirroring
        # the mockup: rounded app-mark + title + version pill + theme button,
        # then a pill switch + label + segmented language control.
        header = themed(tk.Frame(self, bg=P["header"]),
                        bg="header")
        header.pack(fill="x")
        themed(tk.Frame(header, bg=P["border"], height=1), bg="border").pack(
            side="bottom", fill="x")

        row1 = themed(tk.Frame(header, bg=P["header"]), bg="header")
        row1.pack(fill="x", padx=14, pady=(10, 0))
        mark = tk.Canvas(row1, width=26, height=26, bg=P["header"],
                         highlightthickness=0, bd=0)
        uw.round_rect(mark, 1, 1, 25, 25, 7, fill=P["accent"], outline="")
        mark.create_rectangle(7, 8, 19, 17, outline="white", width=1.4)
        mark.create_line(7, 11, 19, 11, fill="white", width=1.4)
        themed(mark, bg="header")
        mark.pack(side="left")
        themed(tk.Label(row1, text="WindowTool", bg=P["header"], fg=P["text"],
                        font=("Segoe UI", 14, "bold")),
               bg="header", fg="text").pack(side="left", padx=(8, 6))
        themed(tk.Label(row1, text=f"{APP_VERSION} · {APP_UPDATED}",
                        bg=P["sel_bg"], fg=P["sel_fg"],
                        font=("Segoe UI", 8, "bold"), padx=7, pady=1),
               bg="sel_bg", fg="sel_fg").pack(side="left", pady=(2, 0))
        # Drawn sun/moon toggle: stays legible on both light and dark headers
        # (an emoji glyph turned into an invisible black-on-black icon in dark).
        self._theme_btn = uw.ThemeToggle(
            row1, dark=(self.ui_theme == "dark"),
            command=self._on_theme_change, bg=P["header"])
        self._theme_btn.refresh_palette(P)
        self._theme_btn.pack(side="right")
        # Gear opens the same hotkey recorder as the tray menu item.
        self._hk_btn = uw.SettingsButton(
            row1, command=self._open_hotkey_settings, bg=P["header"])
        self._hk_btn.refresh_palette(P)
        self._hk_btn.pack(side="right", padx=(0, 6))

        row2 = themed(tk.Frame(header, bg=P["header"]), bg="header")
        row2.pack(fill="x", padx=14, pady=(6, 10))
        self.close_to_tray_var = tk.BooleanVar(value=self.settings.close_to_tray)
        self._tray_switch = uw.PillSwitch(
            row2, self.close_to_tray_var, command=self._on_close_mode_change,
            bg=P["header"])
        self._tray_switch.refresh(P)
        self._tray_switch.pack(side="left")
        # The i18n test reads _tray_check.cget("text"); keep a Label with the
        # caption next to the pill switch (clicking it also toggles).
        self._tray_check = tk.Label(row2, text=t("close_to_tray"),
                                    bg=P["header"], fg=P["text2"],
                                    font=("Segoe UI", 9), cursor="hand2")
        self._i18n_widgets.append((self._tray_check, "close_to_tray"))
        themed(self._tray_check, bg="header", fg="text2")
        self._tray_check.pack(side="left", padx=(8, 0))
        self._tray_check.bind("<Button-1>", lambda _e: self._tray_switch._toggle())
        # Segmented language control (replaces the old radio pair).
        self.lang_var = tk.StringVar(value=lang)
        self._lang_seg = uw.Segmented(row2, list(tr.LANGUAGES), self.lang_var,
                                      command=self._on_language_change,
                                      bg=P["header"])
        self._lang_seg.refresh(P)
        themed(self._lang_seg, bg="header")
        self._lang_seg.pack(side="right")

        # ---- body ---------------------------------------------------------
        body = themed(tk.Frame(self, bg=P["root"]), bg="root")
        body.pack(fill="both", expand=True, padx=14, pady=12)

        # Create left before right so body.winfo_children() order stays
        # [left, right] (tests rely on it); but pack right first so the
        # expanding left card cannot starve the fixed-width right panel.
        left = themed(tk.Frame(body, bg=P["surface"]), bg="surface")
        right = themed(tk.Frame(body, bg=P["root"], width=248), bg="root")
        right.pack(side="right", fill="y", padx=(12, 0))
        right.pack_propagate(False)
        left.pack(side="left", fill="both", expand=True)
        # The caption must be the FIRST Label child of `left` (i18n test).
        caption = labelled(left, "window_list", bg=P["surface"], wraplength=306,
                           fg=P["text"], font=("Segoe UI", 10, "bold"),
                           justify="left")
        themed(caption, bg="surface", fg="text")
        caption.pack(anchor="w", padx=12, pady=(10, 2))
        self._count_badge = tk.Label(left, text="0", bg=P["sel_bg"],
                                     fg=P["sel_fg"], font=("Segoe UI", 8, "bold"),
                                     padx=7, pady=1)
        themed(self._count_badge, bg="sel_bg", fg="sel_fg")
        self._count_badge.place(relx=1.0, x=-12, y=12, anchor="ne")

        # Search row with a magnifier icon inside the field.
        search_row = themed(tk.Frame(left, bg=P["surface2"]), bg="surface2")
        search_row.pack(fill="x", padx=12, pady=(2, 8))
        mag = tk.Label(search_row, image=icon("search"), bg=P["surface2"])
        themed(mag, bg="surface2")
        mag.pack(side="left", padx=(8, 4), pady=5)
        self._search_var = tk.StringVar()
        self.search_entry = tk.Entry(
            search_row, textvariable=self._search_var, font=("Segoe UI", 9),
            bg=P["surface2"], fg=P["text"], insertbackground=P["text"],
            relief="flat", bd=0, highlightthickness=0)
        themed(self.search_entry, bg="surface2", fg="text",
               insertbackground="text")
        self.search_entry.pack(side="left", fill="x", expand=True, ipady=5,
                               padx=(0, 8))
        # The placeholder is real text inside the Entry, so it needs an
        # explicit "this is not a query" flag: after a language switch the
        # stale placeholder used to be treated as a search term, which
        # filtered every window out and emptied the list.
        self._search_ph = True
        self._set_search_placeholder()
        self.search_entry.bind("<FocusIn>", self._on_search_focus_in)
        self.search_entry.bind("<FocusOut>", self._on_search_focus_out)
        self.search_entry.bind("<KeyRelease>", lambda _e: self.refresh())

        # Rich list: a Listbox-compatible Canvas widget (see ui_widgets).
        self.listbox = uw.RichList(left, P, row_height=54, bg=P["list_bg"])
        self.listbox.pack(fill="both", expand=True, padx=6, pady=(0, 8))
        self.listbox.bind("<Double-Button-1>", self._on_double_click)
        self.listbox.bind("<Button-3>", self._context_menu)
        self.listbox.bind("<<ListboxSelect>>",
                          lambda _e: self.after_idle(self._paint_selection))
        self.listbox.bind("<FocusOut>",
                          lambda _e: self.after_idle(self._paint_selection))

        # Right panel contents (frame already created and packed above).
        qa_lbl = labelled(right, "quick_actions", bg=P["root"], fg=P["text"],
                          font=("Segoe UI", 10, "bold"))
        themed(qa_lbl, bg="root", fg="text")
        qa_lbl.pack(anchor="w", pady=(0, 4))

        groups = [
            ("grp_window", [("act_top", "top"), ("act_pip", "pip"), ("act_click", "click")]),
            ("grp_visual", [("act_dark", "dark"), ("act_dim", "dim")]),
            ("grp_geometry", [("act_crop", "crop"), ("act_freecrop", "freecrop"),
                              ("act_rotate", "rotate")]),
        ]
        self.action_buttons: dict[str, tk.Button] = {}
        for group_key, items in groups:
            gl = labelled(right, group_key, bg=P["root"], fg=P["text3"],
                          font=("Segoe UI", 8, "bold"))
            themed(gl, bg="root", fg="text3")
            gl.pack(anchor="w", pady=(5, 1))
            grid = themed(tk.Frame(right, bg=P["root"]), bg="root")
            grid.pack(fill="x")
            for col in (0, 1):
                grid.columnconfigure(col, weight=1, uniform="btn")
            for i, (label_key, key) in enumerate(items):
                b = tk.Button(
                    grid, text=t(label_key), image=icon(ACTION_ICONS[key]),
                    compound="top", wraplength=104, justify="center",
                    command=lambda k=key: self._action(k),
                    bg=P["btn_bg"], fg=P["btn_fg"], relief="flat",
                    font=("Segoe UI", 8), cursor="hand2", padx=2, pady=1,
                    bd=0, highlightthickness=1,
                    highlightbackground=P["border"])
                themed(b, bg="btn_bg", fg="btn_fg", activebackground="sel_bg",
                       highlightbackground="border")
                b.grid(row=i // 2, column=i % 2, sticky="nsew",
                       padx=2, pady=1)
                self.action_buttons[key] = b
                self._i18n_widgets.append((b, label_key))

        # Fine tune: opacity + rotation with live value readouts.
        fl = labelled(right, "fine_tune", bg=P["root"], fg=P["text"],
                      font=("Segoe UI", 9, "bold"))
        themed(fl, bg="root", fg="text")
        fl.pack(anchor="w", pady=(10, 2))
        op_head = themed(tk.Frame(right, bg=P["root"]), bg="root")
        op_head.pack(fill="x")
        op_lbl = labelled(op_head, "opacity", bg=P["root"], fg=P["text2"],
                          font=("Segoe UI", 8))
        themed(op_lbl, bg="root", fg="text2")
        op_lbl.pack(side="left")
        self._op_val = tk.Label(op_head, text="100%", bg=P["root"],
                                fg=P["text2"], font=("Segoe UI", 8))
        themed(self._op_val, bg="root", fg="text2")
        self._op_val.pack(side="right")
        self.opacity = tk.Scale(right, from_=10, to=255, orient="horizontal",
                                length=210, showvalue=False,
                                command=self._opacity_change, bg=P["root"],
                                fg=P["text2"], troughcolor=P["track"],
                                activebackground=P["accent"], highlightthickness=0)
        themed(self.opacity, bg="root", fg="text2", troughcolor="track",
               activebackground="accent")
        self.opacity.set(255)
        self.opacity.pack(fill="x")
        rot_head = themed(tk.Frame(right, bg=P["root"]), bg="root")
        rot_head.pack(fill="x", pady=(4, 0))
        rot_lbl = labelled(rot_head, "rotation_label", bg=P["root"], fg=P["text2"],
                           wraplength=176, font=("Segoe UI", 8), justify="left")
        themed(rot_lbl, bg="root", fg="text2")
        rot_lbl.pack(side="left")
        self._rot_val = tk.Label(rot_head, text="0°", bg=P["root"],
                                 fg=P["text2"], font=("Segoe UI", 8))
        themed(self._rot_val, bg="root", fg="text2")
        self._rot_val.pack(side="right")
        self.rotation_slider = tk.Scale(
            right, from_=-180, to=180, orient="horizontal", length=210,
            showvalue=False, command=self._rotation_change, bg=P["root"],
            fg=P["text2"], troughcolor=P["track"],
            activebackground=P["accent"], highlightthickness=0)
        themed(self.rotation_slider, bg="root", fg="text2", troughcolor="track",
               activebackground="accent")
        self.rotation_slider.set(0)
        self.rotation_slider.pack(fill="x")

        # Emergency reset at the bottom of the panel (danger tinted).
        reset_all = button(right, "act_reset", width=20, wraplength=196,
                           justify="center", command=self._emergency_reset,
                           bg=P["danger_soft"], fg=P["danger"],
                           activebackground=P["danger"],
                           relief="flat", font=("Segoe UI", 9, "bold"),
                           cursor="hand2")
        themed(reset_all, bg="danger_soft", fg="danger",
               activebackground="danger")
        reset_all.pack(fill="x", pady=(10, 0), ipady=3)
        self.reset_all_button = reset_all

        # ---- footer: shortcut chips + refresh -----------------------------
        bottom = themed(tk.Frame(self, bg=P["header"]), bg="header")
        bottom.pack(fill="x", padx=14, pady=(6, 12))
        themed(tk.Frame(bottom, bg=P["border"], height=1), bg="border").pack(
            side="top", fill="x")
        # The refresh button must be packed BEFORE the expanding chip host,
        # otherwise the host eats the whole row and squeezes the button down
        # to a few pixels (its label got truncated to "刷新" with no icon).
        # NB: with an `image` set, Tk measures -width in PIXELS, so a
        # width=10 here shrank the button to 10px and clipped the label.
        self.refresh_button = button(
            bottom, "refresh", command=self.refresh,
            image=icon("refresh"), compound="left",
            bg=P["surface"], fg=P["text"], relief="flat",
            font=("Segoe UI", 9), cursor="hand2", padx=9,
            highlightthickness=1, highlightbackground=P["border"],
            bd=0)
        themed(self.refresh_button, bg="surface", fg="text",
               activebackground="sel_bg", highlightbackground="border")
        self.refresh_button.pack(side="right", pady=(8, 8), ipady=2)
        self._chip_host = themed(tk.Frame(bottom, bg=P["header"]), bg="header")
        self._chip_host.pack(side="left", fill="x", expand=True, pady=(8, 8),
                             padx=(4, 8))
        # `_hint` keeps the crop-drag shortcut line (i18n tests read it); the
        # chips above render the primary shortcut list.
        self._hint = tk.Label(bottom, text=t("hint_line2"), bg=P["header"],
                              fg=P["text3"], font=("Segoe UI", 8))
        themed(self._hint, bg="header", fg="text3")
        self._rebuild_chips()

        # Reflect current state on the freshly built buttons.
        self._update_action_labels()

    def _rebuild_chips(self):
        """Render the shortcut chips from hint_line1 (one pill per shortcut)."""
        P = UI_THEMES.get(getattr(self, "ui_theme", "light"), UI_THEMES["light"])
        host = getattr(self, "_chip_host", None)
        if host is None:
            return
        for w in list(host.winfo_children()):
            w.destroy()
        line1 = tr.translate("hint_line1", self.lang)
        for part in [p.strip() for p in line1.split("·") if p.strip()]:
            chip = tk.Label(host, text=part, bg=P["surface"], fg=P["text2"],
                            font=("Segoe UI", 8), padx=6, pady=1,
                            bd=0, highlightthickness=1,
                            highlightbackground=P["border"])
            chip.pack(side="left", padx=(0, 4))

    def _on_double_click(self, event):
        # Select the clicked row first, so the action always targets it even
        # after the list was rebuilt by a previous refresh.
        idx = self.listbox.nearest(event.y)
        if 0 <= idx < self.listbox.size():
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(idx)
        self._action("top")

    def _paint_selection(self):
        """Keep the selected row highlighted even when the listbox loses focus."""
        try:
            P = UI_THEMES.get(getattr(self, "ui_theme", "light"), UI_THEMES["light"])
            sel_bg, sel_fg = P["accent"], "white"
            row_bg, row_fg = P["list_bg"], P["text"]
            selected = set(self.listbox.curselection())
            for i in range(self.listbox.size()):
                if i in selected:
                    self.listbox.itemconfig(i, background=sel_bg, foreground=sel_fg)
                else:
                    self.listbox.itemconfig(i, background=row_bg, foreground=row_fg)
        except (tk.TclError, IndexError):
            pass

    # ---- theme / search ---------------------------------------------------
    def _apply_theme(self):
        """Recolour every registered widget after a light/dark switch."""
        P = UI_THEMES[self.ui_theme]
        for widget, opts in getattr(self, "_theme_widgets", []):
            try:
                widget.configure(**{opt: P[key] for opt, key in opts.items()})
            except (tk.TclError, KeyError):
                pass
        self.ACTIVE_BG = P["sel_bg"]
        self.ACTIVE_FG = P["sel_fg"]
        self._inactive_bg = "white" if self.ui_theme == "light" else P["btn_bg"]
        self._inactive_fg = P["btn_fg"]
        try:
            self.configure(bg=P["root"])
        except tk.TclError:
            pass
        # Custom-drawn widgets keep their own palette.
        for attr in ("_theme_btn", "_hk_btn", "_tray_switch", "_lang_seg",
                     "listbox"):
            widget = getattr(self, attr, None)
            if widget is not None and hasattr(widget, "refresh_palette"):
                try:
                    widget.refresh_palette(P)
                except Exception:
                    pass
            elif widget is not None and hasattr(widget, "refresh"):
                try:
                    widget.refresh(P)
                except Exception:
                    pass
        # Keep the sun/moon icon in sync with the active theme.
        try:
            self._theme_btn.set_dark(self.ui_theme == "dark")
        except Exception:
            pass
        self._rebuild_chips()
        self._paint_selection()
        self._sync_search_color()
        self._update_action_labels()

    def _on_theme_change(self):
        """Toggle the window colour theme and persist it."""
        self.ui_theme = "dark" if self.ui_theme == "light" else "light"
        try:
            self.settings.ui_theme = self.ui_theme
            self.settings.save()
        except Exception:
            pass
        self._apply_theme()

    # ---- search placeholder ----------------------------------------------
    @staticmethod
    def _placeholder_texts() -> set:
        """Placeholder strings in every language (both count as "empty")."""
        return {tr.translate("win_search", code)
                for code in (tr.LANG_ZH, tr.LANG_EN)}

    def _set_search_placeholder(self):
        """Show the localised placeholder and flag it as non-query text."""
        self._search_ph = True
        try:
            self.search_entry.delete(0, "end")
            self.search_entry.insert(0, tr.translate("win_search", self.lang))
        except Exception:
            return
        self._sync_search_color()

    def _clear_search_placeholder(self):
        """Remove the placeholder so the user can type a real query."""
        self._search_ph = False
        try:
            self.search_entry.delete(0, "end")
        except Exception:
            pass
        self._sync_search_color()

    def _sync_search_color(self):
        """Dim the placeholder, use the normal text colour for real input."""
        P = UI_THEMES.get(getattr(self, "ui_theme", "light"), UI_THEMES["light"])
        try:
            self.search_entry.configure(
                fg=P["text3"] if getattr(self, "_search_ph", False) else P["text"])
        except Exception:
            pass

    def _search_query(self) -> str:
        """Current filter query, or "" when the box only shows a placeholder."""
        try:
            raw = self._search_var.get().strip()
        except Exception:
            return ""
        if not raw:
            return ""
        # Placeholder text counts as "empty" in every language, so a stale
        # placeholder can never filter the list down to nothing.
        if raw in self._placeholder_texts():
            return ""
        return raw.lower()

    def _on_search_focus_in(self, _event=None):
        """Clear the placeholder when the user focuses the search box."""
        if getattr(self, "_search_ph", False):
            self._clear_search_placeholder()

    def _on_search_focus_out(self, _event=None):
        """Restore the placeholder when search is left empty."""
        if not self._search_var.get().strip():
            self._set_search_placeholder()

    def _selected_hwnd(self):
        """HWND of the highlighted list row, or 0 when nothing is selected."""
        sel = self.listbox.curselection()
        if not sel:
            return 0
        idx = sel[0]
        if idx >= len(self._window_ids):
            return 0
        return self._window_ids[idx]

    def _select_hwnd(self, hwnd: int):
        """Select and scroll to a window row so its state (star) is visible."""
        if hwnd and hwnd in self._window_ids:
            idx = self._window_ids.index(hwnd)
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(idx)
            self.listbox.see(idx)
            self._paint_selection()

    def _ensure_access(self, hwnd: int) -> bool:
        """Check UIPI privileges; offer an elevated restart for admin windows.

        Returns True when the operation may proceed. If the target belongs to a
        higher-integrity process and we are not elevated, ask the user once per
        session whether to relaunch as administrator.
        """
        if not hwnd or not w.IS_WINDOWS:
            return False
        if not w.window_needs_admin(hwnd):
            return True
        if w.is_admin():
            return True  # already elevated; UIPI no longer blocks us
        if getattr(self, "_admin_prompted", False):
            return False  # already asked this session; user declined
        self._admin_prompted = True
        title = w.get_title(hwnd)[:60] or tr.translate("fallback_title", self.lang)
        answer = messagebox.askyesno(
            tr.translate("dialog_admin_title", self.lang),
            tr.translate("dialog_admin_body", self.lang).format(title=title),
            parent=self,
        )
        if answer:
            if w.run_as_admin():
                self._quit()  # exit the non-elevated instance
            else:
                messagebox.showerror(
                    "WindowTool", tr.translate("dialog_admin_fail", self.lang), parent=self)
        return False

    def _action(self, key):
        """Dispatch a button / right-click-menu / hotkey action.

        Every path resolves the target from the CURRENT list selection, so an
        action always hits the row the user last touched even if refresh()
        rebuilt the list in the meantime.  Privilege checks and the shared
        "mutually exclusive effects" rules live here in one place.
        """
        hwnd = self._selected_hwnd()
        if not hwnd or not w.is_window(hwnd):
            messagebox.showinfo("WindowTool", tr.translate("dialog_select_window", self.lang))
            return
        if not self._ensure_access(hwnd):
            return
        if key == "top":
            self.controller.toggle_topmost(hwnd)
        elif key == "pip":
            self.controller.toggle_pip(hwnd)
        elif key in ("crop", "freecrop"):
            st = self.controller.state(hwnd)
            if st and st.crop or w.has_window_region(hwnd):
                self.controller.clear_crop(hwnd)
            else:
                rect = w.get_rect(hwnd)
                if rect[2] - rect[0] > 20 and rect[3] - rect[1] > 20:
                    selector = CropSelector(self, rect, freehand=(key == "freecrop"),
                                            lang=self.lang)
                    self.wait_window(selector)
                    l, t, _, _ = rect
                    if selector.result_mode == "polygon" and selector.result_points:
                        x1, y1, x2, y2 = selector.result
                        pts = [(x - l, y - t) for x, y in selector.result_points]
                        self.controller.set_crop_polygon(
                            hwnd, pts, (x1 - l, y1 - t, x2 - l, y2 - t))
                    elif selector.result:
                        x1, y1, x2, y2 = selector.result
                        self.controller.set_crop(
                            hwnd, (x1 - l, y1 - t, x2 - l, y2 - t))
        elif key == "dark":
            # Full-window dark mode: invert the whole window like WindowTop's
            # SET DARK. Works even for self-drawn windows because we invert the
            # real screen pixels instead of relying on DWM titlebar attrs.
            # Dark and dim must never stack: two full-window overlays on one
            # target sample each other and produced black/white flicker.
            # Dark + rotation is fine: the inverted pixels are drawn INTO the
            # rotated preview by rotation.py, so only one overlay is visible.
            if self.dim.is_active_for(hwnd):
                self.dim.stop(hwnd)
            rotating = self.rotation.is_active_for(hwnd)
            on = self.dark.toggle_for(hwnd, suspended=rotating)
            rt = self.rotation.targets.get(hwnd)
            if rt:
                rt.set_dark(on)
            dt = self.dark.targets.get(hwnd)
            if dt and dt.suspended and not rotating:
                dt.set_suspended(False)
                self.dark._queue_sync(hwnd, force=True)
            st = self.controller.state(hwnd)
            if st:
                st.dark_titlebar = on
            # toggle_for() already stopped THIS window's overlay when turning
            # off; never stop overlays on the other windows.
        elif key == "click":
            self.controller.toggle_click_through(hwnd)
        elif key == "dim":
            # Mirror the exclusion above so enabling dim always removes the
            # dark overlay from this target first.
            if self.dark.is_active_for(hwnd):
                self.dark.stop(hwnd)
            if self.rotation.is_active_for(hwnd):
                self._set_rotation(hwnd, 0)
            self.dim.toggle_for(hwnd)
        elif key == "rotate":
            self._rotate_step(hwnd, 90)
        elif key == "reset":
            target = self.rotation.targets.get(hwnd)
            was_layered = target._was_layered if target else True
            self.rotation.stop(hwnd)  # restore the original alpha first
            self.controller.reset_window(hwnd)
            if not was_layered and w.is_window(hwnd):
                ex = w.get_exstyle(hwnd)
                if ex & w.WS_EX_LAYERED:
                    w.set_exstyle(hwnd, ex & ~w.WS_EX_LAYERED)
                    w.refresh_style(hwnd)
            self.dim.stop(hwnd)
            self.dark.stop(hwnd)
        self.refresh()
        self._surface_panel()

    def _surface_panel(self):
        """Temporarily float the panel above a just-pinned window so it stays usable."""
        if getattr(self, "_test_hidden", False) or getattr(self, "_test_offscreen", False):
            return
        def untop():
            try:
                if not self._closing:
                    self.attributes("-topmost", False)
            except Exception:
                pass
        try:
            self.attributes("-topmost", True)
            self.after(600, untop)
        except Exception:
            pass

    def _restore_all_windows(self):
        """Undo every effect this tool applied and clear persisted window state.

        Shared by the emergency-reset button and by exit: on quit we leave the
        user's windows exactly as they were before WindowTool touched them.
        Minimizing to the tray does NOT call this — the tool keeps running and
        the overlays are still meant to be visible.
        """
        # Stop rotation FIRST: it owns the saved alpha of the original window.
        # Restoring it after reset_window could re-apply alpha=0 and make the
        # window look gone until the button is pressed a second time.
        rotated = list(self.rotation.active_hwnds())
        was_layered = {h: self.rotation.targets[h]._was_layered for h in rotated}
        for hwnd in rotated:
            st = self.controller.state(hwnd)
            if st:
                st.rotation = 0
        self.rotation.stop()
        for key in list(self.settings.windows):
            try:
                self.controller.reset_window(int(key))
            except Exception:
                pass
        self.settings.anchors.clear()
        self.dim.stop()
        self.dark.stop()
        # Bring back every window we may have hidden via the hide hotkey.
        for hwnd in list(self._hidden_windows):
            if w.is_window(hwnd):
                w.show_window(hwnd, w.SW_SHOWNORMAL)
        self._hidden_windows.clear()
        self.controller.reapply_all()
        # reset_window's set_opacity(255) re-adds WS_EX_LAYERED even when the
        # window never had it.  Some self-drawn apps then render black.
        for hwnd in rotated:
            if was_layered.get(hwnd) or not w.is_window(hwnd):
                continue
            ex = w.get_exstyle(hwnd)
            if ex & w.WS_EX_LAYERED:
                w.set_exstyle(hwnd, ex & ~w.WS_EX_LAYERED)
                w.refresh_style(hwnd)

    def _emergency_reset(self):
        """Restore every tracked window and clear all overlays - the panic button."""
        self._restore_all_windows()
        self.settings.save()
        self.refresh()

    def _opacity_change(self, value):
        try:
            self._op_val.configure(text=f"{round(int(float(value)) / 255 * 100)}%")
        except Exception:
            pass
        hwnd = self._selected_hwnd()
        if not hwnd:
            return
        self.controller.set_opacity(hwnd, int(value))
        target = self.rotation.targets.get(hwnd)
        if target:
            target.set_saved_alpha(int(value))

    @staticmethod
    def _normalize_rotation(angle: int) -> int:
        """Fold any angle into -180..180 so 0 always means 'original'."""
        a = int(angle) % 360
        # 180 and -180 are the same physical rotation; keep the sign of the
        # input so dragging the slider to either end stays where the user put
        # it (and a 90-step sequence wraps +180 -> -90 -> 0 as expected).
        if a == 180 and int(angle) < 0:
            return -180
        return a - 360 if a > 180 else a

    def _set_rotation(self, hwnd: int, angle: int) -> None:
        """Apply a rotation angle to one window (0 restores the original)."""
        if not hwnd:
            return
        # Slider spans -180..180.  Fold steps/hotkeys into the same range so
        # +180 and -180 are equivalent and 0 is always the true original.
        angle = self._normalize_rotation(angle)
        st = self.controller.state(hwnd)
        if st is None:
            return
        if angle == 0:
            was_dark = self.dark.is_active_for(hwnd)
            self.rotation.stop(hwnd)
            # The inverted pixels now live in the unrotated screen overlay
            # again.  Resume it only after the original window is visible.
            if was_dark:
                dt = self.dark.targets.get(hwnd)
                if dt:
                    dt.set_suspended(False)
                    self.dark._queue_sync(hwnd, force=True)
            # The stop() restore must be the LAST write to alpha/style: a
            # previous controller reset could re-add WS_EX_LAYERED after it.
            self.controller.set_rotation(hwnd, 0)
            self._rotation_slider_sync = True
            try:
                self.rotation_slider.set(0)
            finally:
                self._rotation_slider_sync = False
            self._update_action_labels()
            return
        # Dim is still mutually exclusive with rotation.  Dark mode is not:
        # suspend its screen overlay and let the rotated preview draw the
        # inverted image instead, so the two effects coexist on one window.
        if self.dim.is_active_for(hwnd):
            self.dim.stop(hwnd)
        dt = self.dark.targets.get(hwnd)
        if dt:
            dt.set_suspended(True)
        dark_on = bool(dt)
        # The rotation engine works modulo 360; feed it the normalized value.
        engine_angle = angle % 360
        if not self.rotation.start(hwnd, engine_angle, dark=dark_on):
            if dt:
                dt.set_suspended(False)
                self.dark._queue_sync(hwnd, force=True)
            messagebox.showwarning(
                tr.translate("dialog_rotate_title", self.lang),
                tr.translate("dialog_rotate_fail", self.lang), parent=self)
            return
        self.controller.set_rotation(hwnd, angle)
        self._rotation_slider_sync = True
        try:
            self.rotation_slider.set(angle)
        finally:
            self._rotation_slider_sync = False
        self._update_action_labels()

    def _rotate_step(self, hwnd: int, delta: int = 90) -> None:
        st = self.controller.state(hwnd) if hwnd else None
        current = st.rotation if st else 0
        self._set_rotation(hwnd, current + delta)

    def _rotation_change(self, value) -> None:
        try:
            self._rot_val.configure(text=f"{int(float(value))}°")
        except Exception:
            pass
        if self._rotation_slider_sync:
            return
        hwnd = self._selected_hwnd()
        if hwnd:
            self._set_rotation(hwnd, int(float(value)))

    def _context_menu(self, event):
        idx = self.listbox.nearest(event.y)
        if 0 <= idx < self.listbox.size():
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(idx)
            self._paint_selection()
        hwnd = self._selected_hwnd()
        st = self.controller.state(hwnd) if hwnd else None
        t = lambda key: tr.translate(key, self.lang)
        top_label = t("menu_unpin") if (st and st.topmost) else t("menu_pin")
        pip_label = t("menu_pip_exit") if (st and st.pip) else t("menu_pip")
        crop_label = t("menu_crop_exit") if (st and st.crop) else t("menu_crop")
        dark_label = t("menu_dark_exit") if self.dark.is_active_for(hwnd) else t("menu_dark")
        click_label = t("menu_click_exit") if (hwnd and w.is_click_through(hwnd)) else t("menu_click")
        dim_label = t("menu_dim_exit") if self.dim.is_active_for(hwnd) else t("menu_dim")
        rotate_label = t("menu_rotate") if not (st and st.rotation) else t("menu_rotate_more")
        menu = tk.Menu(self, tearoff=0)
        for text, key in ((top_label, "top"), (pip_label, "pip"),
                          (crop_label, "crop"), (t("act_freecrop"), "freecrop"),
                          (dark_label, "dark"), (rotate_label, "rotate"),
                          (click_label, "click"), (dim_label, "dim"),
                          (t("act_reset_short"), "reset")):
            menu.add_command(label=text, command=lambda k=key: self._action(k))
        menu.post(event.x_root, event.y_root)

    # Dot colours mirror the active-effect accents used in the mockup.
    _DOT_COLORS = {
        "top": "#2F6FE0", "pip": "#0F9ED8", "crop": "#64708A",
        "dark": "#7F77DD", "dim": "#BA7517",
        "click": "#D4537E", "rotate": "#16A34A",
    }

    def _row_for(self, info, st) -> dict:
        """Build the rich-list row data (avatar, title, subtitle, dots)."""
        t = lambda key: tr.translate(key, self.lang)
        tags: list[tuple[str, str]] = []  # (label, dot colour)
        if st and st.topmost:
            tags.append((t("tag_pin"), self._DOT_COLORS["top"]))
        if st and st.pip:
            tags.append((t("tag_pip"), self._DOT_COLORS["pip"]))
        if st and st.crop:
            tags.append((t("tag_crop"), self._DOT_COLORS["crop"]))
        if self.dark.is_active_for(info.hwnd):
            tags.append((t("tag_dark"), self._DOT_COLORS["dark"]))
        if self.dim.is_active_for(info.hwnd):
            tags.append((t("tag_dim"), self._DOT_COLORS["dim"]))
        if info.hwnd and w.is_click_through(info.hwnd):
            tags.append((t("tag_click"), self._DOT_COLORS["click"]))
        if st and st.rotation:
            tags.append((t("tag_rotate"), self._DOT_COLORS["rotate"]))
        # Subtitle: process/class name plus active-effect tags, mockup style.
        proc = info.class_name or f"PID {info.pid}"
        sub_parts = [proc] + [label for label, _ in tags]
        return {
            "title": info.title[:70],
            "sub": " · ".join(sub_parts),
            "color": uw.avatar_color(info.title or info.class_name),
            "initials": uw.initials_for(info.title, info.class_name),
            "dots": [color for _, color in tags],
        }

    def refresh(self):
        """Rebuild the window list, preserving or hover-selecting the target.

        Runs every 3 seconds and after each action.  The highlighted window is
        kept across rebuilds; if the cursor is over a listed window that one is
        selected instead ("what the mouse points at is what you get").  This
        never changes foreground focus.
        """
        # Remember the currently selected window so repeated actions keep it.
        selected_hwnd = self._selected_hwnd()
        self._window_ids = []
        own = self._own_hwnds()
        new_selection = None
        rows = []
        # Search filter: when the user has typed a query, only show matching
        # windows.  Placeholder text (in any language) is never a query.
        query = self._search_query()
        for info in w.enumerate_windows():
            if info.hwnd in own:
                continue
            if query and query not in info.title.lower():
                continue
            st = self.controller.state(info.hwnd)
            rows.append(self._row_for(info, st))
            self._window_ids.append(info.hwnd)
            if info.hwnd == selected_hwnd:
                new_selection = len(self._window_ids) - 1
        self.listbox.set_rows(rows)
        try:
            self._count_badge.configure(text=str(len(rows)))
        except Exception:
            pass
        # "What the mouse points at is what you get": after each refresh,
        # select the window under the cursor.  Only do it when that window is
        # actually in the list, so hovering our own panel/taskbar keeps the
        # current selection.  Never changes foreground focus.
        try:
            x, y = w.get_cursor_pos()
            hovered = w.get_root(w.window_from_point(x, y))
            if hovered and hovered in self._window_ids:
                new_selection = self._window_ids.index(hovered)
        except Exception:
            pass
        if new_selection is not None:
            self.listbox.selection_set(new_selection)
            self.listbox.see(new_selection)
        self._paint_selection()
        self._update_action_labels()

    def _update_action_labels(self):
        """Reflect state on toggle buttons: text flips and active ones get a bg."""
        hwnd = self._selected_hwnd()
        st = self.controller.state(hwnd) if hwnd else None
        states = {
            "top": bool(st and st.topmost),
            "pip": bool(st and st.pip),
            "crop": bool(st and st.crop),
            "freecrop": bool(st and st.crop and st.crop_mode == "polygon"),
            "dark": bool(self.dark.is_active_for(hwnd)),
            "click": bool(hwnd and w.is_click_through(hwnd)),
            "dim": bool(self.dim.is_active_for(hwnd)),
            "rotate": bool(st and st.rotation),
        }
        t = lambda key: tr.translate(key, self.lang)
        labels = {
            "top": t("act_top_on") if states["top"] else t("act_top"),
            "pip": t("act_pip_on") if states["pip"] else t("act_pip"),
            "crop": t("act_crop_on") if states["crop"] else t("act_crop"),
            "freecrop": t("act_freecrop_on") if states["freecrop"] else t("act_freecrop"),
            "dark": t("act_dark_on") if states["dark"] else t("act_dark"),
            "click": t("act_click_on") if states["click"] else t("act_click"),
            "dim": t("act_dim_on") if states["dim"] else t("act_dim"),
            "rotate": t("act_rotate_on") if states["rotate"] else t("act_rotate_idle"),
        }
        if not self._rotation_slider_sync:
            angle = st.rotation if st else 0
            if int(float(self.rotation_slider.get())) != angle:
                self._rotation_slider_sync = True
                try:
                    self.rotation_slider.set(angle)
                finally:
                    self._rotation_slider_sync = False
        for key, btn in getattr(self, "action_buttons", {}).items():
            if key in labels:
                active = states[key]
                icon_name = ACTION_ICONS.get(key)
                icon_kwargs = {}
                if icon_name and hasattr(self, "_icon_images"):
                    img = ui_icons.photo(icon_name, active=active, master=self)
                    self._icon_images[(icon_name, active)] = img
                    icon_kwargs["image"] = img
                btn.configure(
                    text=labels[key],
                    bg=self.ACTIVE_BG if active else self._inactive_bg,
                    fg=self.ACTIVE_FG if active else self._inactive_fg,
                    font=("Segoe UI", 9, "bold" if active else "normal"),
                    **icon_kwargs)
        # Keep the visible reset shortcut in sync with the saved binding.
        reset_btn = getattr(self, "reset_all_button", None)
        if reset_btn is not None:
            combo = self._hotkey_combos.get("reset", (("ctrl", "alt"), "R"))
            reset_btn.configure(text=f"{t('act_reset_short')} ({combo_text(*combo)})")

    def _poll_hotkeys(self):
        """Drain hotkey / tray events from the Win32 thread onto the Tk thread.

        Tk widgets may only be touched from the thread that created them, so
        the HotkeyThread merely queues events and this timer applies them.
        """
        if self._closing:
            return
        try:
            while True:
                kind, value = self.hotkeys.events.get_nowait()
                try:
                    if kind == "hotkey":
                        self._on_hotkey(value)
                    elif kind == "tray":
                        self._on_tray(value)
                except Exception:
                    # One bad event must not kill hotkeys/tray for the session.
                    pass
        except queue.Empty:
            pass
        try:
            self.after(60, self._poll_hotkeys)
        except tk.TclError:
            pass  # window destroyed during shutdown

    def _poll_foreground(self):
        """Auto-select the list row of the window the user just clicked."""
        if self._closing:
            return
        try:
            fg = w.get_foreground()
            own = self._own_hwnds()
            if fg and fg not in own and w.is_window(fg) and fg in self._window_ids:
                sel = self._selected_hwnd()
                if sel != fg:
                    idx = self._window_ids.index(fg)
                    self.listbox.selection_clear(0, "end")
                    self.listbox.selection_set(idx)
                    self.listbox.see(idx)
                    self._paint_selection()
                    self._update_action_labels()
        except Exception:
            pass
        try:
            self.after(300, self._poll_foreground)
        except tk.TclError:
            pass

    def _poll_dark(self):
        """Refresh the inverted window image while dark mode is active."""
        if self._closing:
            return
        try:
            if self.dark.available:
                self.dark.sync()
        except Exception:
            pass
        try:
            self.after(30, self._poll_dark)
        except tk.TclError:
            pass

    def _poll_crop_drag(self):
        """Ctrl+Alt+left-drag moves the cropped WINDOW freely on the desktop."""
        if self._closing:
            return
        try:
            x, y = w.get_cursor_pos()
            pressed = lambda vk: bool(w.get_async_key_state(vk) & 0x8000)
            ctrl, alt, left = (pressed(VK_CONTROL), pressed(VK_MENU),
                               pressed(VK_LBUTTON))
            if self._crop_drag:
                hwnd, lx, ly = self._crop_drag
                if not (ctrl and alt and left and w.is_window(hwnd)):
                    self._crop_drag = None
                else:
                    dx, dy = x - lx, y - ly
                    if (dx or dy) and self.controller.move_window_by(hwnd, dx, dy):
                        self._crop_drag = (hwnd, x, y)
            elif ctrl and alt and left:
                for key, st in self.settings.windows.items():
                    hwnd = int(key)
                    if not st.crop or not w.is_window(hwnd):
                        continue
                    if w.get_pid(hwnd) == os.getpid():
                        continue  # never pan a crop on our own UI
                    box = self.controller.crop_rect_screen(hwnd)
                    if not box or not (box[0] <= x <= box[2]
                                       and box[1] <= y <= box[3]):
                        continue
                    # NOTE: do NOT gate on WindowFromPoint/GetAncestor here.
                    # SetWindowRgn makes the clipped window hit-test oddly:
                    # for native apps (Explorer / Notepad++) the point often
                    # resolves to a child or to the window beneath, so the
                    # root never equals the cropped hwnd.  WorkBuddy worked
                    # only because its Electron window is a single HWND.
                    # Being inside the crop rectangle is already sufficient.
                    self._crop_drag = (hwnd, x, y)
                    break
        except Exception:
            self._crop_drag = None
        try:
            self.after(30, self._poll_crop_drag)
        except tk.TclError:
            pass

    def _poll_refresh(self):
        """Keep the window list fresh without user interaction (default 3s)."""
        if self._closing:
            return
        try:
            if self.winfo_viewable():
                self.refresh()
        except Exception:
            pass
        try:
            self.after(3000, self._poll_refresh)
        except tk.TclError:
            pass

    def _show_tray_tip(self, title: str, text: str):
        """Show a balloon notification from the tray icon."""
        global TRAY_ICON
        if TRAY_ICON is None:
            return
        try:
            NIM_MODIFY = 0x00000001
            NIF_INFO = 0x00000010
            nid = NOTIFYICONDATAW()
            ctypes.memmove(ctypes.byref(nid), ctypes.byref(TRAY_ICON),
                           ctypes.sizeof(NOTIFYICONDATAW))
            nid.uFlags = NIF_INFO
            nid.szInfoTitle = title[:63]
            nid.szInfo = text[:255]
            nid.dwInfoFlags = 1  # NIIF_INFO
            ctypes.windll.shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
        except Exception:
            pass

    def _on_map_restored(self, event=None):
        """Repaint the window after it comes back from the taskbar.

        The list rebuild used to run synchronously inside <Map>, i.e. before
        Tk had painted the freshly restored window.  That left the client area
        unpainted (the desktop showed through as a black flash) for ~0.8s.
        Let Tk paint first, force a native full repaint, then refresh on idle.
        """
        if event is not None and getattr(event, "widget", None) is not self:
            return
        if (getattr(self, "_test_hidden", False)
                or getattr(self, "_test_offscreen", False)):
            # Headless runs have no compositor to repaint and update_idletasks()
            # here would re-enter the off-screen layout pass in __init__.
            self.refresh()
            return
        try:
            self.update_idletasks()
        except tk.TclError:
            return
        try:
            w.redraw_window(w.get_root(int(self.winfo_id())))
        except Exception:
            pass
        try:
            self.after_idle(self.refresh)
        except tk.TclError:
            pass

    def _show_window(self):
        if getattr(self, "_test_hidden", False):
            # Tests exercise the tray logic but must never put a window on
            # the user's desktop or change foreground focus.
            self.refresh()
            return
        self.deiconify()
        self.lift()
        self.after(80, lambda: self.attributes("-topmost", False))
        # Same paint-before-rebuild ordering as the taskbar restore path.
        self._on_map_restored()

    def _on_tray(self, msg):
        if msg == NM_LBUTTONUP:
            # Single click toggles; double click also reopens via hotkey path.
            if self.state() == "withdrawn":
                self._show_window()
            else:
                self.withdraw()
        elif msg == NM_RBUTTONUP:
            t = lambda key: tr.translate(key, self.lang)
            menu = tk.Menu(self, tearoff=0)
            menu.add_command(label=t("tray_show"), command=self._show_window)
            menu.add_command(label=t("hk_settings"),
                             command=self._open_hotkey_settings)
            # "Refresh Windows" used to sit here; restoring every window is
            # what users actually reach for from the tray panic menu.
            menu.add_command(label=t("tray_restore_all"),
                             command=self._emergency_reset)
            menu.add_separator()
            menu.add_command(label=t("tray_exit"), command=self._quit)
            menu.post(w.get_cursor_pos()[0], w.get_cursor_pos()[1])

    def _toggle_window(self):
        if getattr(self, "_test_hidden", False):
            self.refresh()
            return
        if self.state() == "withdrawn":
            self.deiconify()
            self.lift()
            self._on_map_restored()
        else:
            self.withdraw()

    def _quit(self):
        """Exit for good: restore every window, then tear down the app.

        The restore is wrapped so a stale/invalid window handle can never
        prevent shutdown.  Tray minimize never reaches here, so effects stay
        intact while the tool keeps running in the background.
        """
        self._closing = True
        try:
            self._restore_all_windows()
        except Exception:
            # Last-resort cleanup if the full restore hit an unexpected error.
            for stop in (getattr(self.dim, "stop", None),
                         getattr(self.dark, "stop", None),
                         getattr(self.rotation, "stop", None)):
                try:
                    if stop:
                        stop()
                except Exception:
                    pass
        self.settings.save()
        self.hotkeys.stop()
        try:
            self.destroy()
        except Exception:
            pass
        self.quit()

    def _hotkey_target(self) -> int:
        """Selected window in the list first, otherwise the foreground window."""
        own = self._own_hwnds()
        sel = self._selected_hwnd()
        if sel and sel not in own and w.is_window(sel):
            return sel
        fg = w.get_foreground()
        if fg and fg not in own and w.is_window(fg):
            return fg
        return 0

    def _on_hotkey(self, hid):
        """Map a registered hotkey id to its action.

        ids 1-9 are the core shortcuts, 100-108 are window anchors.  The exact
        chord behind each id is user-configurable (see HOTKEY_ACTIONS); the
        ids stay stable so ``_on_hotkey`` never has to change.  id 7 is the
        emergency reset and deliberately skips the target/privilege check so
        it can always recover the desktop, even with no window selected.
        """
        if hid == 7:
            self._emergency_reset()
            return
        hwnd = self._hotkey_target()
        # Anchor hotkeys (Win+1..9) do not need privilege on the foreground window.
        if hid < 100 and not self._ensure_access(hwnd):
            return
        if hid == 1:
            if hwnd:
                self.controller.toggle_topmost(hwnd)
        elif hid == 2:
            if hwnd:
                self.controller.toggle_pip(hwnd)
        elif hid == 3:
            if hwnd:
                self._hidden_windows.add(hwnd)
                w.show_window(hwnd, w.SW_HIDE)
        elif hid in (4, 5):
            if hwnd:
                self.controller.step_opacity(hwnd, -25 if hid == 4 else 25)
        elif hid == 6:
            if hwnd:
                self.controller.toggle_click_through(hwnd)
        elif hid == 8:
            if hwnd:
                self._action("crop")
        elif hid == 9:
            if hwnd:
                self._rotate_step(hwnd, 90)
        elif 100 <= hid <= 108:
            self.controller.trigger_anchor(str(hid - 99))
        self.refresh()
        # Keep the list in sync so the star state of the hotkey-target window
        # is immediately visible, even when the hotkey used the foreground window.
        if hwnd:
            self._select_hwnd(hwnd)

    # ---- custom hotkey settings ------------------------------------------
    def _open_hotkey_settings(self, _event=None):
        """Open the shared recording dialog (main button + tray menu)."""
        try:
            if self._hk_dialog is not None and self._hk_dialog.winfo_exists():
                self._hk_dialog.lift()
                self._hk_dialog.focus_force()
                return
        except tk.TclError:
            self._hk_dialog = None
        defaults = {aid: tuple(default) for aid, _hid, _lk, default
                    in HOTKEY_ACTIONS}
        dialog = hkui.HotkeySettingsDialog(
            self, HOTKEY_ACTIONS, self._hotkey_combos, defaults, self.lang,
            tr.translate, normalize_combo, validate_combos, combo_text,
            self._save_hotkeys, UI_THEMES[self.ui_theme],
            _resource_path("assets/icon.ico"))
        self._hk_dialog = dialog
        dialog.protocol("WM_DELETE_WINDOW", self._close_hotkey_settings)

    def _close_hotkey_settings(self):
        dlg = getattr(self, "_hk_dialog", None)
        if dlg is not None:
            try:
                dlg.destroy()
            except tk.TclError:
                pass
        self._hk_dialog = None

    def _save_hotkeys(self, combos: dict):
        """Persist new chords and re-register every Win32 hotkey."""
        self.settings.custom_hotkeys = {
            aid: {"mods": list(mods), "key": key}
            for aid, (mods, key) in combos.items()
        }
        self.settings.save()
        self._hotkey_bindings, self._hotkey_combos = build_hotkeys(
            self.settings.custom_hotkeys)
        self._restart_hotkeys()
        self._update_action_labels()

    def _restart_hotkeys(self):
        """Hotkeys belong to their own Win32 message loop, so swap the thread."""
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        self.hotkeys = HotkeyThread(self._on_hotkey, self.lang,
                                    bindings=self._hotkey_bindings)
        self.hotkeys.start()

    def _on_close_mode_change(self):
        """Persist the user's choice for what the close button does."""
        self.settings.close_to_tray = bool(self.close_to_tray_var.get())
        self.settings.save()

    def _on_language_change(self):
        """Switch UI language, updating every registered text widget in place.

        Persisting the choice means the next launch uses the same language.
        The tray tooltip and window title are updated too, and the window list
        is refreshed so window titles / button states stay correct.
        """
        new_lang = self.lang_var.get()
        if new_lang not in (tr.LANG_ZH, tr.LANG_EN) or new_lang == self.lang:
            return
        self.lang = new_lang
        self.settings.language = new_lang
        self.settings.save()
        self.title(tr.translate("app_title", self.lang))
        for widget, key in getattr(self, "_i18n_widgets", []):
            try:
                widget.configure(text=tr.translate(key, self.lang))
            except Exception:
                pass
        # Shortcut hint (crop-drag line) + the chip row above it.
        try:
            self._hint.configure(text=tr.translate("hint_line2", self.lang))
        except Exception:
            pass
        try:
            self._rebuild_chips()
        except Exception:
            pass
        # Search box placeholder is not an i18n widget (it is cleared on focus),
        # so re-render it in the new language.  Leaving the old-language text
        # behind also made it act as a search term and blank the list.
        try:
            if getattr(self, "_search_ph", False):
                self._set_search_placeholder()
            else:
                self._sync_search_color()
        except Exception:
            pass
        self._update_action_labels()
        self.refresh()
        # Tray tooltip text is set once at hotkey-thread startup; update it
        # live so the tray matches the chosen language.
        try:
            if self.hotkeys._hwnd:
                add_tray(int(self.hotkeys._hwnd), tr.translate("tray_tooltip", self.lang))
        except Exception:
            pass

    def _on_close(self):
        # Default: exit the app. Only minimize to tray when the user opted in
        # via the top-right toggle.
        # Test-only override: avoids rewriting the user's windowTool_settings.json from
        # the packaged-exe tray tests and the race that made them flaky.
        # "1" forces tray, "0" forces a real exit even if the user's saved
        # setting currently says tray (used by close_test.py).
        _force_tray = os.environ.get("WINTOOL_TEST_FORCE_TRAY")
        if _force_tray == "1":
            self.settings.close_to_tray = True
        elif _force_tray == "0":
            self.settings.close_to_tray = False
        if self.settings.close_to_tray:
            self.withdraw()
            self._show_tray_tip(tr.translate("tray_minimized_title", self.lang),
                                tr.translate("tray_minimized_text", self.lang))
        else:
            self._quit()

    def destroy(self):
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        self.settings.save()
        super().destroy()


def main():
    if not w.IS_WINDOWS:
        print("This tool only works on Windows.")
        return 1

    # A named mutex is released automatically when the process exits, so a
    # crashed instance can never leave a permanent "already running" lock.
    global _SINGLE_INSTANCE_MUTEX
    first, _SINGLE_INSTANCE_MUTEX = w.acquire_single_instance()
    if not first:
        # The running instance may use either language; check both titles.
        existing = 0
        for lang in (tr.LANG_ZH, tr.LANG_EN):
            existing = w.find_window_by_title(tr.translate("app_title", lang))
            if existing:
                break
        if existing:
            # The user deliberately launched us again: bring the only real
            # instance back (also works when it was minimized to the tray).
            w.show_window(existing, w.SW_SHOWNORMAL)
            w.focus_window(existing)
        else:
            try:
                lang = Settings.load().language
                if lang not in (tr.LANG_ZH, tr.LANG_EN):
                    lang = tr.LANG_ZH
                messagebox.showinfo("WindowTool", tr.translate("already_running", lang))
            except Exception:
                pass
        return 0

    app = MainWindow()
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
