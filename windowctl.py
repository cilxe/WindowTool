"""Per-window feature controller: topmost, opacity, PiP, crop, anchors.

Operates on other applications purely through documented Win32 APIs.
No injection, no memory patching, no code from the original software.
"""
from __future__ import annotations

from settings import Settings, WindowState
import winapi as w


class WindowController:
    """Applies and tracks the enabled features of a window."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._pip_cache: dict[int, tuple[int, int, int, int]] = {}
        self._saved_alpha: dict[int, int] = {}
        self._saved_regions: dict[int, int] = {}
        # hwnd -> (original style, original client rect in screen coords)
        self._saved_styles: dict[int, tuple[int, tuple[int, int, int, int]]] = {}

    def state(self, hwnd: int) -> WindowState | None:
        if not w.is_window(hwnd):
            return None
        return self.settings.state_for(hwnd, w.get_title(hwnd), w.get_class_name(hwnd))

    # ---------- Always on top ----------
    def toggle_topmost(self, hwnd: int) -> bool:
        st = self.state(hwnd)
        if st is None:
            return False
        st.topmost = not st.topmost
        w.set_topmost(hwnd, st.topmost)
        return st.topmost

    # ---------- Opacity ----------
    def set_opacity(self, hwnd: int, alpha: int) -> None:
        st = self.state(hwnd)
        if st is None:
            return
        st.opacity = max(10, min(255, int(alpha)))
        w.set_opacity(hwnd, st.opacity)

    def step_opacity(self, hwnd: int, delta: int) -> int:
        st = self.state(hwnd)
        if st is None:
            return 255
        self.set_opacity(hwnd, st.opacity + delta)
        return st.opacity

    def reset_opacity(self, hwnd: int) -> None:
        self.set_opacity(hwnd, 255)

    # ---------- Rotation ----------
    def set_rotation(self, hwnd: int, angle: int) -> int:
        """Persist the rotation angle in -180..180 (0 = original window)."""
        st = self.state(hwnd)
        if st is None:
            return 0
        a = int(angle) % 360
        if a == 180 and int(angle) < 0:
            st.rotation = -180
        else:
            st.rotation = a - 360 if a > 180 else a
        return st.rotation

    # ---------- Click-through ----------
    def toggle_click_through(self, hwnd: int) -> bool:
        st = self.state(hwnd)
        if st is None:
            return False
        # Use the window's REAL style as the source of truth. If saved state
        # ever drifts (hotkey vs button vs external app), clicking always
        # performs the opposite of what is currently visible, so it can be
        # turned off reliably.
        currently_on = w.is_click_through(hwnd) or st.click_through
        turn_on = not currently_on
        w.set_click_through(hwnd, turn_on)
        st.click_through = turn_on
        if turn_on:
            if st.opacity >= 255:
                # Remember the opacity we had before enabling click-through.
                self._saved_alpha[hwnd] = st.opacity
                self.set_opacity(hwnd, 200)
        else:
            # Restore the opacity that was in place before click-through.
            prev = self._saved_alpha.pop(hwnd, None)
            if prev is not None:
                self.set_opacity(hwnd, prev)
        return turn_on

    # ---------- Dark titlebar / border ----------
    def toggle_dark_titlebar(self, hwnd: int) -> bool:
        st = self.state(hwnd)
        if st is None:
            return False
        st.dark_titlebar = not st.dark_titlebar
        w.set_dark_titlebar(hwnd, st.dark_titlebar)
        return st.dark_titlebar

    def set_border_color(self, hwnd: int, colorref: int | None) -> None:
        st = self.state(hwnd)
        if st is None:
            return
        st.border_color = colorref
        w.set_border_color(hwnd, colorref)

    # ---------- PiP (shrink + pin) ----------
    def _place_pip(self, hwnd: int, size: tuple[int, int]) -> tuple[int, int, int, int]:
        """Put a window in the bottom-right corner of its own monitor.

        Many programs (File Explorer included) enforce a minimum window size,
        so MoveWindow can silently resize to something larger than requested.
        We therefore read the REAL rect back and re-anchor using that size;
        otherwise the enlarged window hangs off the screen and only its
        top-left piece remains visible.
        """
        left, top, right, bottom = w.get_work_area(hwnd)
        avail_w = max(200, right - left)
        avail_h = max(160, bottom - top)
        margin = 12
        want_w = max(160, min(int(size[0]), avail_w - margin * 2))
        want_h = max(120, min(int(size[1]), avail_h - margin * 2))
        w.move_window(hwnd, right - want_w - margin,
                      bottom - want_h - margin, want_w, want_h)

        rect = w.get_rect(hwnd)
        real_w = rect[2] - rect[0]
        real_h = rect[3] - rect[1]
        if real_w <= 0 or real_h <= 0:
            return rect

        x = min(max(left, right - real_w - margin), max(left, right - real_w))
        y = min(max(top, bottom - real_h - margin), max(top, bottom - real_h))
        if (x, y) != (rect[0], rect[1]):
            w.move_window(hwnd, x, y, real_w, real_h)
            rect = w.get_rect(hwnd)
        return rect

    def _restore_pip(self, hwnd: int, st) -> None:
        """Undo PiP, putting maximized/minimized windows back as they were."""
        rect = st.original_rect or self._pip_cache.get(hwnd)
        if st.pip_maximized:
            w.show_window(hwnd, w.SW_MAXIMIZE)
        else:
            if rect:
                w.move_window(hwnd, rect[0], rect[1],
                              rect[2] - rect[0], rect[3] - rect[1])
            if st.pip_minimized:
                w.show_window(hwnd, w.SW_MINIMIZE)
        w.set_topmost(hwnd, st.pip_prev_topmost)
        st.topmost = st.pip_prev_topmost
        st.pip_maximized = False
        st.pip_minimized = False
        st.pip_prev_topmost = False

    def toggle_pip(self, hwnd: int, size: tuple[int, int] = (480, 270)) -> bool:
        st = self.state(hwnd)
        if st is None:
            return False
        st.pip_size = size
        if not st.pip:
            st.pip_maximized = w.is_maximized(hwnd)
            st.pip_minimized = w.is_minimized(hwnd)
            st.pip_prev_topmost = bool(st.topmost)
            if st.pip_maximized or st.pip_minimized:
                w.show_window(hwnd, w.SW_RESTORE)
            rect = w.get_rect(hwnd)
            self._pip_cache[hwnd] = rect
            st.original_rect = rect
            self._place_pip(hwnd, size)
            w.set_topmost(hwnd, True)
            st.topmost = True
            st.pip = True
        else:
            self._restore_pip(hwnd, st)
            st.pip = False
        return st.pip

    # ---------- Crop ----------
    # Cropping a classic window has two independent failure modes:
    #
    #  1. DWM draws the title bar and resize border from the WS_* styles even
    #     after SetWindowRgn.  Keeping the styles leaves a title bar and a ring
    #     of black lines around the crop, so they MUST be removed.
    #  2. Removing the styles enlarges the client area.  Native apps (Explorer,
    #     Notepad++, Notepad) keep painting to their OLD client rect, so the
    #     newly exposed strip at the top is never painted and shows the
    #     desktop -- text there looks "dyed" the wallpaper colour.
    #
    # The fix does both: strip the frame styles AND resize/reposition the
    # window so its CLIENT rectangle in screen coordinates is exactly what it
    # was before.  The app keeps painting the same pixels it always did, while
    # DWM no longer has a title bar / border to draw.  Verified pixel-by-pixel
    # on a real Notepad window: the first row inside the crop is the original
    # white client background, before and after dragging.
    @staticmethod
    def _client_clamp(hwnd: int,
                      rect: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        """Clamp a window-relative crop rect to the current client area."""
        cl, ct, cw, ch = w.get_client_offset(hwnd)
        if cw <= 0 or ch <= 0:
            return rect
        x1, y1, x2, y2 = rect
        nx1, ny1 = max(x1, cl), max(y1, ct)
        nx2, ny2 = min(x2, cl + cw), min(y2, ct + ch)
        if nx2 - nx1 < 8 or ny2 - ny1 < 8:
            return rect
        return (int(nx1), int(ny1), int(nx2), int(ny2))

    @staticmethod
    def _fit_client_rect(hwnd: int,
                         target: tuple[int, int, int, int]) -> None:
        """Move/resize until the CLIENT rect in screen coords == target.

        A style change alters every side's non-client inset, so computing the
        new window size from the top-left inset alone is wrong (some windows
        also gain/lose right/bottom borders).  Iterating on the actual client
        rect difference is robust for classic and custom-frame windows alike.
        """
        for _ in range(4):
            cl, ct, cw, ch = w.get_client_offset(hwnd)
            l, t, r, b = w.get_rect(hwnd)
            dx, dy = target[0] - (l + cl), target[1] - (t + ct)
            dw, dh = target[2] - cw, target[3] - ch
            if dx == dy == dw == dh == 0:
                break
            w.move_window(hwnd, l + dx, t + dy,
                          max(1, r - l + dw), max(1, b - t + dh))

    def _strip_frame(self, hwnd: int) -> bool:
        """Remove DWM frame styles while preserving the client screen rect."""
        if hwnd in self._saved_styles:
            return True
        st = self.state(hwnd)
        if st is None:
            return False
        saved = w.get_window_region(hwnd)
        if saved:
            self._saved_regions[hwnd] = saved

        cl, ct, cw, ch = w.get_client_offset(hwnd)
        l, t, _, _ = w.get_rect(hwnd)
        client_screen = (l + cl, t + ct, cw, ch)
        style = w.get_style(hwnd)
        self._saved_styles[hwnd] = (style, client_screen)

        if not (style & w.WS_FRAME_MASK):
            return True  # already frameless (Electron / custom titlebar)

        w.set_style(hwnd, style & ~w.WS_FRAME_MASK)
        w.refresh_style(hwnd)
        self._fit_client_rect(hwnd, client_screen)
        w.repaint_now(hwnd)
        return True

    def _restore_frame(self, hwnd: int) -> bool:
        """Restore styles and window geometry, keeping the client in place."""
        saved = self._saved_styles.pop(hwnd, None)
        if not saved:
            return True
        style, _old_client_screen = saved
        cl, ct, cw, ch = w.get_client_offset(hwnd)
        l, t, _, _ = w.get_rect(hwnd)
        current_client = (l + cl, t + ct, cw, ch)

        w.set_style(hwnd, style)
        w.refresh_style(hwnd)
        self._fit_client_rect(hwnd, current_client)
        w.repaint_now(hwnd)
        return True

    @staticmethod
    def _to_client_rect(hwnd: int,
                        rect: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        """Window-relative rect -> client-relative canonical rect."""
        cl, ct, cw, ch = w.get_client_offset(hwnd)
        x1, y1, x2, y2 = rect
        nx1, ny1 = max(0, x1 - cl), max(0, y1 - ct)
        nx2, ny2 = min(cw, x2 - cl), min(ch, y2 - ct)
        if nx2 - nx1 < 8 or ny2 - ny1 < 8:
            nx1, ny1 = max(0, x1 - cl), max(0, y1 - ct)
            nx2, ny2 = max(nx1 + 8, x2 - cl), max(ny1 + 8, y2 - ct)
        return (int(nx1), int(ny1), int(nx2), int(ny2))

    @staticmethod
    def _to_window_rect(hwnd: int,
                        rect: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        """Client-relative canonical rect -> current window-relative rect."""
        cl, ct, _, _ = w.get_client_offset(hwnd)
        return (int(rect[0] + cl), int(rect[1] + ct),
                int(rect[2] + cl), int(rect[3] + ct))

    def set_crop(self, hwnd: int, rect: tuple[int, int, int, int]) -> bool:
        """Clip the window to *rect* (window-relative), keeping it interactive."""
        st = self.state(hwnd)
        if st is None:
            return False
        cropped_before = st.crop
        # Decide the selection in the CURRENT client coordinate system, then
        # strip the frame.  The canonical rect survives the geometry change.
        client_rect = self._to_client_rect(hwnd,
                                           self._client_clamp(hwnd, rect))
        if not self._strip_frame(hwnd):
            return False
        win_rect = self._to_window_rect(hwnd, client_rect)
        if not w.set_window_region(hwnd, win_rect):
            if not cropped_before:
                self._restore_frame(hwnd)
            return False
        st.crop = True
        st.crop_rect = win_rect
        st.crop_client_rect = client_rect
        st.crop_mode = "rect"
        st.crop_points = None
        st.crop_client_points = None
        return True

    def set_crop_polygon(self, hwnd: int, points: list[tuple[int, int]],
                         bbox: tuple[int, int, int, int]) -> bool:
        """Clip the window to a hand-drawn polygon (window-relative points)."""
        st = self.state(hwnd)
        if st is None:
            return False
        cropped_before = st.crop
        cl, ct, cw, ch = w.get_client_offset(hwnd)
        local = [(max(0, min(x - cl, cw)), max(0, min(y - ct, ch)))
                 for x, y in points]
        client_rect = self._to_client_rect(hwnd, self._client_clamp(hwnd, bbox))
        if not self._strip_frame(hwnd):
            return False
        ncl, nct, _, _ = w.get_client_offset(hwnd)
        win_points = [(int(x + ncl), int(y + nct)) for x, y in local]
        win_rect = self._to_window_rect(hwnd, client_rect)
        if not w.set_window_region_polygon(hwnd, win_points):
            if not cropped_before:
                self._restore_frame(hwnd)
            return False
        st.crop = True
        st.crop_rect = win_rect
        st.crop_client_rect = client_rect
        st.crop_mode = "polygon"
        st.crop_points = win_points
        st.crop_client_points = [(int(x), int(y)) for x, y in local]
        return True

    def clear_crop(self, hwnd: int) -> bool:
        st = self.state(hwnd)
        if st is None:
            return False
        saved = self._saved_regions.pop(hwnd, None)
        ok = (w.restore_window_region(hwnd, saved) if saved
              else w.clear_window_region(hwnd))
        self._restore_frame(hwnd)
        st.crop = False
        st.crop_rect = None
        st.crop_mode = "rect"
        st.crop_points = None
        st.crop_client_rect = None
        st.crop_client_points = None
        return bool(ok)

    def move_crop(self, hwnd: int, dx: int, dy: int) -> bool:
        """Pan the crop area inside the window (Ctrl+Alt+drag).

        dx/dy are window-relative pixel deltas.  The shift is clamped so the
        cropped area can never leave the original window.
        """
        st = self.state(hwnd)
        if st is None or not st.crop or not st.crop_rect:
            return False
        rect = w.get_rect(hwnd)
        ww, hh = rect[2] - rect[0], rect[3] - rect[1]
        if ww <= 0 or hh <= 0:
            return False
        x1, y1, x2, y2 = st.crop_rect
        ndx = max(-x1, min(int(dx), ww - x2))
        ndy = max(-y1, min(int(dy), hh - y2))
        if ndx == 0 and ndy == 0:
            return False
        new_rect = (x1 + ndx, y1 + ndy, x2 + ndx, y2 + ndy)
        if st.crop_mode == "polygon" and st.crop_points:
            pts = [(x + ndx, y + ndy) for x, y in st.crop_points]
            return self.set_crop_polygon(hwnd, pts, new_rect)
        return self.set_crop(hwnd, new_rect)

    def move_window_by(self, hwnd: int, dx: int, dy: int) -> bool:
        """Move the WHOLE window (with its crop region) across the desktop.

        Works for native multi-child windows (Explorer, Notepad++) as well as
        Electron windows.  SetWindowPos on the real top-level HWND moves the
        window and its window-region together, so the crop stays intact.

        IMPORTANT: pass NO width/height -> SWP_NOSIZE.  Supplying the size
        makes Windows walk the WM_SIZE / non-client layout path, which redraws
        the DWM title bar and invisible resize border on a cropped native
        window (Explorer / Notepad++): the user then sees a title bar and a
        ring of black lines around the crop.  A pure move leaves the frame and
        the window region untouched.
        """
        st = self.state(hwnd)
        if st is None or not st.crop or w.is_maximized(hwnd):
            return False
        r = w.get_rect(hwnd)
        if r[2] - r[0] <= 0 or r[3] - r[1] <= 0:
            return False
        # No w/h -> set_pos adds SWP_NOSIZE.  Only the position changes.
        return bool(w.set_pos(hwnd, r[0] + int(dx), r[1] + int(dy),
                              activate=False))

    def crop_rect_screen(self, hwnd: int) -> tuple[int, int, int, int] | None:
        """Current cropped area in screen coordinates (for the selection UI)."""
        st = self.state(hwnd)
        if not st or not st.crop:
            return None
        rect = st.crop_client_rect or st.crop_rect
        if not rect:
            return None
        cl, ct, _, _ = w.get_client_offset(hwnd)
        l, t, _, _ = w.get_rect(hwnd)
        return (l + cl + rect[0], t + ct + rect[1],
                l + cl + rect[2], t + ct + rect[3])

    # ---------- Anchors ----------
    def set_anchor(self, hwnd: int, key: str) -> None:
        """Bind a global hotkey (Win+<key>) to focus/hide this window."""
        st = self.state(hwnd)
        if st is None:
            return
        # remove previous binding for this window
        for k, h in list(self.settings.anchors.items()):
            if h == hwnd:
                self.settings.anchors.pop(k, None)
        self.settings.anchors[key] = hwnd
        st.anchor_key = key

    def clear_anchor(self, hwnd: int) -> None:
        st = self.state(hwnd)
        if st:
            st.anchor_key = None
        for k, h in list(self.settings.anchors.items()):
            if h == hwnd:
                self.settings.anchors.pop(k, None)

    def trigger_anchor(self, key: str) -> None:
        hwnd = self.settings.anchors.get(key)
        if hwnd is None or not w.is_window(hwnd):
            return
        if w.is_visible(hwnd) and w.get_foreground() == hwnd:
            w.show_window(hwnd, w.SW_HIDE)
        else:
            w.focus_window(hwnd)

    # ---------- Restore everything ----------
    def reset_window(self, hwnd: int) -> None:
        st = self.state(hwnd)
        if st is None:
            return
        if st.pip:
            self._restore_pip(hwnd, st)
        else:
            w.set_topmost(hwnd, False)
        w.set_click_through(hwnd, False)
        w.set_opacity(hwnd, 255)
        st.rotation = 0
        if st.crop or w.has_window_region(hwnd):
            self.clear_crop(hwnd)
        w.set_dark_titlebar(hwnd, False)
        w.set_border_color(hwnd, None)
        self.clear_anchor(hwnd)
        self.settings.windows.pop(str(hwnd), None)
        self._pip_cache.pop(hwnd, None)
        self._saved_alpha.pop(hwnd, None)

    def reapply_all(self) -> None:
        """Re-apply saved states to windows that still exist (used at startup)."""
        for key, st in list(self.settings.windows.items()):
            hwnd = int(key)
            if not w.is_window(hwnd):
                self.settings.windows.pop(key, None)
                continue
            if st.pip:
                # Only re-pin if the window still looks like it is in PiP;
                # otherwise the saved flag is stale (e.g. user restored it by
                # dragging before the app was closed).
                rect = w.get_rect(hwnd)
                cur_w, cur_h = rect[2] - rect[0], rect[3] - rect[1]
                if abs(cur_w - st.pip_size[0]) <= 160 and abs(cur_h - st.pip_size[1]) <= 160:
                    self._place_pip(hwnd, st.pip_size)
                    w.set_topmost(hwnd, True)
                    st.topmost = True
                else:
                    st.pip = False
                    st.original_rect = None
                    st.pip_maximized = False
                    st.pip_minimized = False
                    st.pip_prev_topmost = False
            elif st.topmost:
                w.set_topmost(hwnd, True)
            if st.opacity < 255:
                w.set_opacity(hwnd, st.opacity)
            if st.click_through:
                w.set_click_through(hwnd, True)
            if st.crop and st.crop_rect:
                # Rebuild a window-relative selection from the canonical
                # client-relative geometry, then go through set_crop so the
                # frame is stripped and the client rect is preserved again.
                cl, ct, _, _ = w.get_client_offset(hwnd)
                rect = st.crop_client_rect or st.crop_rect
                win_rect = (rect[0] + cl, rect[1] + ct,
                            rect[2] + cl, rect[3] + ct)
                if (st.crop_mode == "polygon" and
                        (st.crop_client_points or st.crop_points)):
                    local = st.crop_client_points or st.crop_points
                    win_points = [(x + cl, y + ct) for x, y in local]
                    self.set_crop_polygon(hwnd, win_points, win_rect)
                else:
                    self.set_crop(hwnd, win_rect)
            # dark_titlebar now tracks the live screenshot-based dark mode;
            # it is not persisted across restarts, so never reapply DWM here.
            if st.border_color is not None:
                w.set_border_color(hwnd, st.border_color)
