"""Persistent settings and per-window state (JSON file, no registry)."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

APP_NAME = "WindowTool"
CONFIG_NAME = "windowTool_settings.json"
# Filename used between 2026-12-07 and this rename.  Kept only to migrate.
OLD_CONFIG_NAME = "WindowTool_setting"


def _app_dir() -> Path:
    """Directory that holds the running application.

    In a PyInstaller build ``sys.executable`` is WindowTool.exe itself, so the
    settings file lives next to the exe.  When running from source it lives
    next to app.py.  Using ``__file__`` in a onefile build would point into
    the temporary _MEIPASS extraction dir and lose all settings on exit.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


CONFIG_DIR = _app_dir()
CONFIG_FILE = CONFIG_DIR / CONFIG_NAME
DEFAULT_CONFIG_FILE = CONFIG_FILE

# Older locations, both migrated once when the app starts.
OLD_CONFIG_FILE = CONFIG_DIR / OLD_CONFIG_NAME
LEGACY_CONFIG_FILE = (
    Path(os.environ.get("APPDATA", str(Path.home()))) / APP_NAME / "settings.json"
)


def _migrate_legacy_config() -> None:
    """Move/rename older configs into the current app-directory file once.

    Tests redirect CONFIG_FILE to a temporary path; never migrate for them.
    ``WindowTool_setting`` is renamed (not copied) so there is only one active
    settings file.  The much older %APPDATA% config is copied and left in place
    so a rollback cannot lose settings.
    """
    if CONFIG_FILE != DEFAULT_CONFIG_FILE:
        return
    if not CONFIG_FILE.exists() and OLD_CONFIG_FILE.exists():
        try:
            raw = OLD_CONFIG_FILE.read_text(encoding="utf-8")
            json.loads(raw)  # do not migrate a corrupt file
            OLD_CONFIG_FILE.replace(CONFIG_FILE)
        except (OSError, ValueError):
            pass
    # If both exist, the new name wins; retire the duplicate old name.
    if CONFIG_FILE.exists() and OLD_CONFIG_FILE.exists():
        try:
            OLD_CONFIG_FILE.unlink()
        except OSError:
            pass
    if CONFIG_FILE.exists() or not LEGACY_CONFIG_FILE.exists():
        return
    try:
        raw = LEGACY_CONFIG_FILE.read_text(encoding="utf-8")
        json.loads(raw)
        CONFIG_FILE.write_text(raw, encoding="utf-8")
    except (OSError, ValueError):
        pass


@dataclass
class WindowState:
    hwnd: int
    title: str = ""
    class_name: str = ""
    topmost: bool = False
    opacity: int = 255
    click_through: bool = False
    dark_titlebar: bool = False
    border_color: int | None = None
    pip: bool = False
    pip_size: tuple[int, int] = (480, 270)
    original_rect: tuple[int, int, int, int] | None = None
    pip_maximized: bool = False   # window state before entering PiP
    pip_minimized: bool = False
    pip_prev_topmost: bool = False
    crop: bool = False
    crop_rect: tuple[int, int, int, int] | None = None  # window-relative (live) crop area
    crop_mode: str = "rect"  # "rect" | "polygon" (freehand lasso)
    crop_points: list[tuple[int, int]] | None = None  # window-relative (live) freehand path
    # Canonical crop geometry, relative to the CLIENT origin.  Cropping strips
    # the native frame and resizes the window to keep the client rect fixed,
    # so the window-relative rect changes while this one does not.
    crop_client_rect: tuple[int, int, int, int] | None = None
    crop_client_points: list[tuple[int, int]] | None = None
    rotation: int = 0  # 0-359 degrees; 0 = no rotation
    anchor_key: str | None = None  # e.g. "1" for Win+1


@dataclass
class Settings:
    windows: dict[str, WindowState] = field(default_factory=dict)
    anchors: dict[str, int] = field(default_factory=dict)  # key -> hwnd
    global_hotkeys: bool = True
    autostart: bool = False
    theme: str = "dark"  # legacy field (kept for config compatibility)
    ui_theme: str = "light"  # light | dark - colour theme of the main window
    close_to_tray: bool = False  # False: close exits; True: close minimizes to tray
    language: str = "zh"  # "zh" | "en" - UI language
    # action id -> {"mods": ["ctrl", "alt"], "key": "T"}.  Absent actions use
    # their built-in default, so older settings files keep working.
    custom_hotkeys: dict[str, dict] = field(default_factory=dict)

    @classmethod
    def load(cls) -> "Settings":
        _migrate_legacy_config()
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        obj = cls()
        for k, v in data.items():
            if k == "windows":
                loaded = {}
                for h, raw in v.items():
                    state = WindowState(**raw)
                    # JSON stores tuples as lists; keep the in-memory types
                    # stable for region/geometry code.
                    state.pip_size = tuple(state.pip_size)
                    if state.original_rect:
                        state.original_rect = tuple(state.original_rect)
                    if state.crop_rect:
                        state.crop_rect = tuple(state.crop_rect)
                    if state.crop_points:
                        state.crop_points = [tuple(p) for p in state.crop_points]
                    if state.crop_client_rect:
                        state.crop_client_rect = tuple(state.crop_client_rect)
                    if state.crop_client_points:
                        state.crop_client_points = [tuple(p) for p in state.crop_client_points]
                    # Settings written before the client-relative fields existed
                    # stored a window-relative rect.  Treat it as client-relative
                    # so an old crop is still restored at the right content.
                    if state.crop and state.crop_rect and not state.crop_client_rect:
                        state.crop_client_rect = tuple(state.crop_rect)
                    if state.crop and state.crop_points and not state.crop_client_points:
                        state.crop_client_points = [tuple(p) for p in state.crop_points]
                    loaded[str(h)] = state
                obj.windows = loaded
            elif k == "anchors":
                obj.anchors = {str(key): int(h) for key, h in v.items()}
            elif hasattr(obj, k):
                setattr(obj, k, v)
        return obj

    def save(self) -> None:
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        data: dict[str, Any] = asdict(self)
        CONFIG_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def state_for(self, hwnd: int, title: str = "", cls: str = "") -> WindowState:
        key = str(hwnd)
        if key not in self.windows:
            self.windows[key] = WindowState(hwnd=hwnd, title=title, class_name=cls)
        state = self.windows[key]
        state.title = title or state.title
        state.class_name = cls or state.class_name
        return state

    def prune_dead(self) -> None:
        """Drop state for windows that no longer exist (called when refreshing)."""
        import winapi as w
        for key in list(self.windows):
            if not w.is_window(int(key)):
                self.windows.pop(key, None)
