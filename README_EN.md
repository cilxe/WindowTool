# WindowTool

<p align="center">
  <img src="assets/icon.png" alt="WindowTool icon" width="96" />
</p>

A Windows window manager: always-on-top, picture-in-picture, rectangular / freeform crop, dark interface, click-through, night dim and window rotation.

It uses only the **Python standard library plus public Win32 APIs through ctypes**. It does not inject code, patch memory, install hooks in other processes, or depend on network services or activation mechanisms from other software.

> Version: **v1.0** ｜ Docs updated: **2026-12-10** ｜ [中文 README](README.md) ｜ License: **MIT**

---

## Quick Start

### Run

| Method | Notes |
|---|---|
| Double-click `dist/WindowTool.exe` | Standalone executable, no Python required |
| Double-click `启动 WindowTool.bat` | Detects local Python and runs `app.py` |
| From source | `python app.py` (standard library only) |

It starts with **normal privileges** by default and does not trigger UAC.

Windows blocks a normal-privilege process from controlling an elevated window (UIPI). When that happens, WindowTool detects the higher integrity level and asks whether to restart as administrator. Each session prompts once. You can also right-click `WindowTool.exe` → "Run as administrator".

The main window is shown on the taskbar by default; when minimized to the tray the taskbar button disappears. Only one instance per user session is allowed: a second launch restores the existing window.

### Close and Tray

- **Default close**: exiting restores every window to its original state (topmost, opacity, click-through, PiP, crop, rotation, hidden, dark and dim are all undone).
- **Minimize to tray**: enable the toggle on the second header row. Closing then only hides the main window; **all effects stay active**. This choice is saved.
- **Tray menu**: Show Main Window / Hotkey Settings / Restore All / Exit Application. A single click toggles the window between shown and hidden. "Exit Application" always performs a real exit and restore.
- **Language**: Chinese / English buttons on the second header row switch the whole UI; the choice is saved.
- **Theme**: 🌙 / ☀ at the top-right switches between light and dark UI themes; the choice is saved. Light is the default.

### Layout

- Left: window list with a live search box. Row glyphs show active effects: ★ pin, ▣ PiP, ✂ crop, ◐ dark, ◑ dim, ➤ click-through, ↻ rotation.
- Right: actions grouped as Window state (pin / PiP / click-through), Visual effects (dark / dim), and Geometry (rect crop / freeform crop / rotate).
- Bottom: opacity slider (10%–100%) and rotation slider (-180° to +180°, 0° restores).
- The window is fixed at **620×880** and cannot be resized, so all controls remain visible.

---

## How to Operate

There is no floating toolbar:

1. **Operate in the app**: select a row in the list, then use the right-side buttons, double-click to toggle always-on-top, right-click for the context menu, or drag a slider.
2. **Use hotkeys**: select a window first, then press a shortcut; if no row is selected, the shortcut acts on the foreground window.

**Auto-sync**: clicking a window on the desktop selects its row in the list and updates the button labels. The selection stays highlighted even when the app loses focus.

**Undo**: press `Ctrl+Alt+R`, click the red "Restore All" button, or use "Restore All" in the tray menu.

**Custom hotkeys**: click the gear icon in the title bar or use "Hotkey Settings" in the tray menu to record chords for 18 actions. A chord is **two modifiers + one normal key** (modifiers: Ctrl / Alt / Shift / Win; key: letter, digit or F1–F12); duplicates are rejected. Bindings are saved in `windowTool_settings.json`.

---

## Features

| Feature | Default shortcut | Notes |
|---|---|---|
| Always on top | `Ctrl+Alt+T` | Also available by double-clicking a row or from the context menu |
| Opacity | `Ctrl+Alt+O` / `Ctrl+Alt+I` | Slider 10%–100%; shortcuts decrease / increase |
| Click-through | `Ctrl+Alt+C` | Mouse events pass through to the window below |
| Picture-in-Picture | `Ctrl+Alt+P` | Shrinks to the bottom-right of the current monitor, avoiding the taskbar; toggles back |
| Rectangular crop | `Ctrl+Alt+X` | Drag a region on the window; only that region is shown and stays interactive |
| Freeform crop | — | Draw a closed shape by hand; suitable for circles and irregular areas |
| Move a cropped window | `Ctrl+Alt` + left-drag | Moves the cropped window as a whole; crop geometry stays relative to the content |
| Window rotation | `Ctrl+Shift+R` | Rotates 90° clockwise each time; slider sets -180° to +180°, 0° restores |
| Hide window | `Ctrl+Alt+H` | Recover with "Restore All" |
| Dark interface | — | Inverts the whole window, like WindowTop's SET DARK; multiple windows supported; click-through |
| Night dim | — | Translucent click-through sheet; multiple windows supported |
| Anchor | `Win+1`–`Win+9` | Bind a selected window for quick show / hide |
| Restore All | `Ctrl+Alt+R` | Restores every effect |

---

## Combinations and Limits

| Combination | Behaviour |
|---|---|
| Dark + dim on the same window | **Mutually exclusive**; enabling one disables the other to avoid flicker |
| Dark + rotation | **Can be combined**; inversion happens during the rotated draw |
| Dim + rotation | **Mutually exclusive**; starting rotation stops dim |
| Different windows | Each window is independent |
| Crop + dark / rotation | Overlays and rotated captures follow the crop region; outside stays transparent |

Other notes:

- Cropping uses native window regions; the native title bar and border are removed while the client area keeps its screen position.
- Dark mode captures the real composited image, so Chrome, Edge and Electron windows work too. It is live and **is not restored after a restart**.
- Rotation captures the window and presents it on a following host; a low-level mouse hook maps real input back to the original window so clicks, drags, double-clicks, wheel and hover keep working.
- Dark overlays and dim sheets are click-through.
- The app writes **no logs** and never saves screenshots; the only persisted file is the settings file.

---

## Implementation Notes

- **Crop**: `SetWindowRgn(CreateRectRgn(...))` on the original HWND, so pixels outside the region are neither painted nor hit-tested. Freeform paths are simplified and converted with `CreatePolygonRgn(WINDING)`.
- **Rotation**: `PrintWindow(PW_RENDERFULLCONTENT)` → crop DWM's invisible border using `DWMWA_EXTENDED_FRAME_BOUNDS` → GDI+ rotation → `UpdateLayeredWindow`. A `WH_MOUSE_LL` hook on a dedicated thread rewrites real mouse coordinates before hit-testing; the callback only converts coordinates and never blocks.
- **Dark interface**: `BitBlt(SRCINVERT)` captures the inverted frame and `UpdateLayeredWindow` shows it on a transparent host. `WDA_EXCLUDEFROMCAPTURE` avoids self-capture, color-key transparency avoids per-pixel alpha, and a 256×144 frame signature means static windows cost zero redraws.
- **Following**: `EVENT_OBJECT_LOCATIONCHANGE` gives instant updates. Windows can send `MOVESIZEEND` early when a window crosses a screen edge; a 150 ms tail based on the last location event keeps the lightweight follow path alive so the overlay does not stay behind when the window returns.
- **Night dim**: one independent sheet per window, positioned with Win32 `SetWindowPos`; lightweight during drags and hidden when the target is minimized.
- **PiP**: uses the monitor work area from `MonitorFromWindow` + `GetMonitorInfoW`, then re-reads the real window rect after `MoveWindow` to avoid the taskbar.
- **Tray and hotkeys**: handled on a dedicated Win32 message loop; the tray uses real `WM_LBUTTONUP` / `WM_RBUTTONUP` message codes.
- **Privileges**: `asInvoker` manifest, target integrity checked with `GetTokenInformation(TokenIntegrityLevel)`, with on-demand elevation.

---

## Configuration and Files

### Settings

Settings are stored **next to the application**:

- Packaged build: `dist/windowTool_settings.json`
- Source build: `windowTool_settings.json` beside `app.py`
- Synced copy: `Z:/app-updater/windowTool_settings.json`

The JSON file stores window state, anchors, hotkeys, language, theme and close behaviour. **It is not an activity log and screenshots are never saved.**

Migration: the older filename `WindowTool_setting` is renamed on first launch; the much older `%APPDATA%/WindowTool/settings.json` is copied over and left in place.

### Source layout

| File | Purpose |
|---|---|
| `app.py` | Main UI, tray, hotkey thread, action dispatch |
| `windowctl.py` | Per-window effect state |
| `darkmode.py` | Inverted dark overlay |
| `rotation.py` | Rotation preview, GDI+ rendering and mouse mapping |
| `winapi.py` | ctypes Win32 wrappers |
| `settings.py` | Settings persistence and migration |
| `i18n.py` | Chinese / English UI strings |
| `hotkey_settings.py` | Hotkey recorder |
| `ui_icons.py` / `ui_widgets.py` | Icons and UI components |
| `make_icon.py` / `make_ui_icons.py` | Icon generators |
| `*_test.py` | Regression tests |
| `dist/WindowTool.exe` | Packaged executable |

Rebuild with:

```bash
python -m PyInstaller --noconfirm --clean WindowTool.spec
```

Binary icons may be omitted from the repository. If `assets/icon.ico` is missing, install `pillow` and run `python make_icon.py`.

---

## Tests

There are **33 regression test scripts** covering crop, rotation, dark follow, off-screen drag-back, tray, language, theme, settings paths and more. Tests only use scratch windows:

- `WINTOOL_TEST_HIDDEN=1` hides the main window before widgets are created.
- `WINTOOL_TEST_OFFSCREEN=1` keeps exe-test windows off-screen and does not cover the foreground.
- Tests restore the original foreground window and use suffixed mutex names, so they never disturb a running user instance.

---

## Icon and License

`assets/icon.ico` and `assets/icon.png` are drawn programmatically by `make_icon.py` (a blue window with a red pushpin) and use no third-party assets. The author waives all copyright to the icon and releases it into the public domain under **CC0 1.0**; it may be used, modified and redistributed freely without attribution.

The source code is released under the [MIT License](LICENSE). The CC0 icon license and the MIT source license are independent.

> This is an independent implementation using only the Python standard library and public Win32 APIs. No code, assets or activation mechanism from WindowTop is used. Feature descriptions are for reference only; all trademarks belong to their respective owners.
