"""Small self-drawn Tk widgets used by the redesigned main window.

Everything here is pure tkinter (no third-party deps).  The widgets take a
palette dict so they can be recoloured on a light/dark theme switch.
"""
from __future__ import annotations

import os
import re
import tkinter as tk
import tkinter.font as tkfont

# Palette used for the coloured window-avatar tiles in the list.
AVATAR_COLORS = [
    "#7F77DD", "#2F6FE0", "#0F9ED8", "#1D9E75",
    "#16A34A", "#BA7517", "#D4537E", "#64708A",
]


def round_rect(canvas: tk.Canvas, x1, y1, x2, y2, r, **kw):
    """Draw a rounded rectangle on *canvas* and return its item id."""
    r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
    pts = [
        x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
        x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
        x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
    ]
    return canvas.create_polygon(pts, smooth=True, **kw)


def initials_for(title: str, cls: str = "") -> str:
    """Two-letter avatar label, camel-case aware ("WorkBuddy" -> "WB")."""
    t = (title or cls or "?").strip()
    caps = re.findall(r"[A-Z]", t)
    if len(caps) >= 2 and len(t) > 2:
        return (caps[0] + caps[1]).upper()
    words = [w for w in re.split(r"[\s\-_\.\|/]+", t) if w]
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    return t[:2].upper()


def avatar_color(seed: str) -> str:
    """Stable colour for a window, derived from its title."""
    if not seed:
        return AVATAR_COLORS[-1]
    idx = sum(ord(c) for c in seed) % len(AVATAR_COLORS)
    return AVATAR_COLORS[idx]


def center_window(win, width=None, height=None, parent=None):
    """Centre *win* on *parent*, or on the screen when no parent is given.

    Only the position is changed - the caller owns the window size.  Works
    before the first map (uses the requested size) and clamps the result to
    the screen so a dialog can never land partly off-display.
    """
    try:
        # IMPORTANT: do NOT call update_idletasks() here.  On a fresh Toplevel
        # it maps the window at Tk's default top-left position before the new
        # geometry is applied, producing a visible flash at (0,0).
        if width is None or width <= 1:
            width = win.winfo_width()
        if width <= 1:
            width = win.winfo_reqwidth()
        if height is None or height <= 1:
            height = win.winfo_height()
        if height <= 1:
            height = win.winfo_reqheight()
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        if parent is not None:
            px, py = parent.winfo_rootx(), parent.winfo_rooty()
            pw, ph = parent.winfo_width(), parent.winfo_height()
            if pw <= 1 or ph <= 1:
                pw, ph = parent.winfo_reqwidth(), parent.winfo_reqheight()
        else:
            px, py, pw, ph = 0, 0, sw, sh
        x = px + (pw - width) // 2
        y = py + (ph - height) // 2
        x = max(0, min(x, sw - width))
        y = max(0, min(y, sh - height))
        # One atomic geometry call: size and position arrive together, so the
        # window never paints at its default top-left location.
        win.geometry(f"{int(width)}x{int(height)}+{x}+{y}")
    except Exception:
        pass


def set_window_icon(win, icon_path: str):
    """Use the application .ico instead of Tk's default feather icon."""
    try:
        if icon_path and os.path.exists(icon_path):
            win.iconbitmap(icon_path)
    except Exception:
        pass


class PillSwitch(tk.Canvas):
    """An iOS-style pill toggle bound to a BooleanVar."""

    def __init__(self, master, variable, command=None,
                 width=38, height=21, **kw):
        super().__init__(master, width=width, height=height,
                         highlightthickness=0, bd=0, **kw)
        self._var = variable
        self._cmd = command
        # NOTE: do not use self._w/_h - tkinter reserves _w for the widget path.
        self._pw, self._ph = width, height
        self._colors = {}
        self.configure(cursor="hand2")
        self.bind("<Button-1>", self._toggle)
        self.refresh({})

    def _toggle(self, _event=None):
        self._var.set(not self._var.get())
        self.refresh(self._colors)
        if self._cmd:
            self._cmd()

    def refresh(self, P: dict):
        self._colors = P
        self.delete("all")
        on = bool(self._var.get())
        track = P.get("accent", "#2f6fe0") if on else P.get("track", "#cdd5e2")
        r = self._ph / 2
        round_rect(self, 1, 1, self._pw - 1, self._ph - 1, r - 1,
                   fill=track, outline="")
        kr = r - 3
        kx = (self._pw - r) if on else r
        self.create_oval(kx - kr, self._ph / 2 - kr,
                         kx + kr, self._ph / 2 + kr,
                         fill="#ffffff", outline="")


class RichList(tk.Frame):
    """A Canvas-rendered window list that keeps a Listbox-compatible API.

    The rest of the app (and the test-suite) talks to it exactly like a
    ``tk.Listbox`` for the subset it needs: insert/delete/size/selection_*/
    curselection/nearest/see/itemconfig/itemcget/bind.  Rows are drawn as
    avatar tile + title + subtitle + status dots.
    """

    def __init__(self, master, palette, row_height=52, **kw):
        kw.pop("bg", None)
        super().__init__(master, bg=palette["list_bg"], **kw)
        self._P = palette
        self._row_h = row_height
        self._rows: list[dict] = []
        self._sel: set[int] = set()
        self._over: dict[int, dict] = {}
        self._cbs: dict[str, object] = {}
        self._pending = False
        self.canvas = tk.Canvas(self, bg=palette["list_bg"],
                                highlightthickness=0, bd=0)
        # Real font objects so long titles can be measured and ellipsised
        # instead of being chopped off at the canvas edge.
        self._f_title = tkfont.Font(font=("Segoe UI", 10, "bold"))
        self._f_sub = tkfont.Font(font=("Segoe UI", 8))
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _e: self.redraw())
        self.canvas.bind("<Button-1>", self._click)
        self.canvas.bind("<Double-Button-1>", self._dbl)
        self.canvas.bind("<Button-3>", self._rclick)
        self.canvas.bind("<MouseWheel>", self._wheel)
        self.canvas.bind("<Button-4>", lambda _e: self.canvas.yview_scroll(-1, "units"))
        self.canvas.bind("<Button-5>", lambda _e: self.canvas.yview_scroll(1, "units"))

    # ---- Listbox-compatible data API -------------------------------------
    def insert(self, _index, text):
        self._rows.append({
            "title": str(text), "sub": "",
            "color": avatar_color(str(text)),
            "initials": initials_for(str(text)), "dots": [],
        })
        self._schedule()

    def delete(self, _first, _last=None):
        self._rows = []
        self._sel = set()
        self._over = {}
        self._schedule()

    def size(self):
        return len(self._rows)

    def selection_set(self, index):
        try:
            self._sel = {int(index)}
        except (TypeError, ValueError):
            return
        self._schedule()

    def selection_clear(self, _first=None, _last=None):
        self._sel = set()
        self._schedule()

    def curselection(self):
        return tuple(sorted(self._sel))

    def nearest(self, y):
        if not self._rows:
            return 0
        idx = int(self.canvas.canvasy(y) // self._row_h)
        return max(0, min(idx, len(self._rows) - 1))

    def see(self, index):
        try:
            total = max(1, len(self._rows) * self._row_h)
            self.canvas.yview_moveto(max(0.0, min(1.0, int(index) * self._row_h / total)))
        except Exception:
            pass

    def itemconfig(self, index, **kw):
        self._over.setdefault(int(index), {}).update(kw)
        self._schedule()

    def itemcget(self, index, option):
        try:
            i = int(index)
        except (TypeError, ValueError):
            return ""
        over = self._over.get(i, {})
        if option in over:
            return over[option]
        if option == "background":
            return self._P["accent"] if i in self._sel else self._P["list_bg"]
        if option == "foreground":
            return "#ffffff" if i in self._sel else self._P["text"]
        return ""

    def set_rows(self, rows):
        self._rows = list(rows)
        self._sel = set()
        self._over = {}
        try:
            self.canvas.yview_moveto(0)
        except Exception:
            pass
        self._schedule()

    def refresh_palette(self, P):
        self._P = P
        self.configure(bg=P["list_bg"])
        self.canvas.configure(bg=P["list_bg"])
        self.redraw()

    def bind(self, seq, func, add=None):  # noqa: D401 - Listbox parity
        self._cbs[seq] = func

    # ---- events ----------------------------------------------------------
    def _emit(self, seq, e):
        cb = self._cbs.get(seq)
        if cb:
            cb(type("Ev", (), {"y": e.y, "x_root": e.x_root,
                               "y_root": e.y_root})())

    def _click(self, e):
        if not self._rows:
            return
        self._sel = {self.nearest(e.y)}
        self._schedule()
        try:
            self.canvas.focus_set()
        except Exception:
            pass
        self._emit("<<ListboxSelect>>", e)

    def _dbl(self, e):
        if not self._rows:
            return
        self._sel = {self.nearest(e.y)}
        self._schedule()
        self._emit("<Double-Button-1>", e)

    def _rclick(self, e):
        if not self._rows:
            return
        self._sel = {self.nearest(e.y)}
        self._schedule()
        self._emit("<Button-3>", e)

    def _wheel(self, e):
        self.canvas.yview_scroll(int(-e.delta / 120), "units")

    # ---- rendering -------------------------------------------------------
    @staticmethod
    def _fit(text, font, max_w):
        """Trim *text* to *max_w* pixels, appending an ellipsis if needed."""
        if not text:
            return text
        if font.measure(text) <= max_w:
            return text
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if font.measure(text[:mid] + "…") <= max_w:
                lo = mid
            else:
                hi = mid - 1
        return (text[:lo] + "…") if lo else "…"

    def _schedule(self):
        if self._pending:
            return
        self._pending = True
        try:
            self.after_idle(self.redraw)
        except Exception:
            self._pending = False

    def redraw(self):
        self._pending = False
        c = self.canvas
        c.delete("all")
        P = self._P
        W = c.winfo_width()
        if W <= 1:
            W = 320
        rh = self._row_h
        for i, row in enumerate(self._rows):
            y0 = i * rh
            if i in self._sel:
                round_rect(c, 3, y0 + 2, W - 3, y0 + rh - 2, 8,
                           fill=P["accent"], outline="")
            ax, ay = 12, y0 + (rh - 30) / 2
            round_rect(c, ax, ay, ax + 30, ay + 30, 8,
                       fill=row.get("color", "#64708A"), outline="")
            c.create_text(ax + 15, ay + 15, text=row.get("initials", "?"),
                          fill="#ffffff", font=("Segoe UI", 9, "bold"))
            tx = ax + 30 + 10
            dots = row.get("dots") or []
            dot_x = W - 14
            for col in reversed(dots[:4]):
                c.create_oval(dot_x - 6, y0 + rh / 2 - 3,
                              dot_x, y0 + rh / 2 + 3, fill=col, outline="")
                dot_x -= 12
            title = row.get("title", "")
            sub = row.get("sub", "")
            # Measure with the real fonts - a fixed px-per-char guess let long
            # titles run past the canvas edge and get chopped with no ellipsis.
            max_w = max(40, dot_x - tx - 8)
            title = self._fit(title, self._f_title, max_w)
            sub = self._fit(sub, self._f_sub, max_w)
            fg = "#ffffff" if i in self._sel else P["text"]
            sub_fg = "#dce8ff" if i in self._sel else P["text3"]
            if sub:
                c.create_text(tx, y0 + rh / 2 - 8, text=title, anchor="w",
                              fill=fg, font=("Segoe UI", 10, "bold"))
                c.create_text(tx, y0 + rh / 2 + 8, text=sub, anchor="w",
                              fill=sub_fg, font=("Segoe UI", 8))
            else:
                c.create_text(tx, y0 + rh / 2, text=title, anchor="w",
                              fill=fg, font=("Segoe UI", 10))
        c.configure(scrollregion=(0, 0, W, max(1, len(self._rows) * rh)))


class ThemeToggle(tk.Canvas):
    """A small sun/moon icon button drawn with explicit theme colours.

    Using a drawn icon (instead of an emoji glyph) guarantees it stays
    readable on both light and dark headers - the emoji version rendered as
    a black glyph on the dark background and was effectively invisible.
    """

    def __init__(self, master, dark: bool, command=None, size=28, **kw):
        super().__init__(master, width=size, height=size,
                         highlightthickness=0, bd=0, **kw)
        self._cmd = command
        self._size = size
        self._colors: dict = {}
        self.dark = bool(dark)   # True = currently dark theme
        self.configure(cursor="hand2")
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", lambda _e: self._hover(False))
        self._hovering = False
        self.redraw()

    def set_dark(self, dark: bool):
        self.dark = bool(dark)
        self.redraw()

    def refresh_palette(self, P: dict):
        self._colors = P
        self.configure(bg=P.get("header", "#F8FAFD"))
        self.redraw()

    def _click(self, _event=None):
        if self._cmd:
            self._cmd()

    def _hover(self, on: bool):
        self._hovering = on
        self.redraw()

    def redraw(self):
        self.delete("all")
        P = self._colors
        bg = P.get("header", "#F8FAFD")
        # Dedicated icon colours so the glyph never blends into the header.
        fg = P.get("sun", "#BA7517") if self.dark else P.get("moon", "#5A6480")
        if self._hovering:
            r = self._size / 2
            round_rect(self, 1, 1, self._size - 1, self._size - 1, r - 1,
                       fill=P.get("sel_bg", "#E8F0FE"), outline="")
            fg = P.get("sel_fg", P.get("accent", "#2f6fe0"))
        c = self._size / 2
        w = 1.9
        if self.dark:
            # Sun: ring + 8 rays (dark theme -> click to go light).
            rr = self._size * 0.17
            self.create_oval(c - rr, c - rr, c + rr, c + rr,
                             outline=fg, width=w)
            import math
            for i in range(8):
                a = math.radians(i * 45)
                x1 = c + math.cos(a) * rr * 1.65
                y1 = c + math.sin(a) * rr * 1.65
                x2 = c + math.cos(a) * rr * 2.5
                y2 = c + math.sin(a) * rr * 2.5
                self.create_line(x1, y1, x2, y2, fill=fg,
                                 width=w, capstyle="round")
        else:
            # Moon: filled disc with an offset bg-coloured bite.
            rr = self._size * 0.27
            self.create_oval(c - rr, c - rr, c + rr, c + rr,
                             fill=fg, outline="")
            off = rr * 0.85
            self.create_oval(c - rr + off, c - rr - off * 0.35,
                             c + rr + off, c + rr - off * 0.35,
                             fill=bg, outline=bg)


class SettingsButton(tk.Canvas):
    """Small self-drawn gear button used to open the hotkey settings dialog."""

    def __init__(self, master, command=None, size=26, **kw):
        super().__init__(master, width=size, height=size,
                         highlightthickness=0, bd=0, **kw)
        self._cmd = command
        self._size = size
        self._colors: dict = {}
        self._hovering = False
        self.configure(cursor="hand2")
        self.bind("<Button-1>", lambda _e: self._cmd and self._cmd())
        self.bind("<Enter>", lambda _e: self._hover(True))
        self.bind("<Leave>", lambda _e: self._hover(False))
        self.redraw()

    def refresh_palette(self, P: dict):
        self._colors = P
        self.configure(bg=P.get("header", "#F8FAFD"))
        self.redraw()

    def _hover(self, on: bool):
        self._hovering = on
        self.redraw()

    def redraw(self):
        self.delete("all")
        import math
        P = self._colors
        bg = P.get("header", "#F8FAFD")
        fg = P.get("text2", "#64708A")
        if self._hovering:
            r = self._size / 2
            round_rect(self, 1, 1, self._size - 1, self._size - 1, r - 1,
                       fill=P.get("sel_bg", "#E8F0FE"), outline="")
            fg = P.get("sel_fg", P.get("accent", "#2f6fe0"))
        c = self._size / 2
        outer = self._size * 0.26
        inner = self._size * 0.13
        for i in range(8):
            a = math.radians(i * 45)
            self.create_line(c + math.cos(a) * outer,
                             c + math.sin(a) * outer,
                             c + math.cos(a) * outer * 1.42,
                             c + math.sin(a) * outer * 1.42,
                             fill=fg, width=2.2, capstyle="round")
        self.create_oval(c - outer, c - outer, c + outer, c + outer,
                         outline=fg, width=1.8)
        self.create_oval(c - inner, c - inner, c + inner, c + inner,
                         fill=bg, outline=fg, width=1.2)


class Segmented(tk.Frame):
    """A two-option segmented control bound to a StringVar."""

    def __init__(self, master, options, variable, command=None, **kw):
        super().__init__(master, **kw)
        self._var = variable
        self._cmd = command
        self._colors = {}
        self._btns: dict[str, tk.Label] = {}
        for value, label in options:
            b = tk.Label(self, text=label, padx=11, pady=3, cursor="hand2",
                         font=("Segoe UI", 9))
            b.pack(side="left", padx=1, pady=1)
            b.bind("<Button-1>", lambda _e, v=value: self._pick(v))
            self._btns[value] = b
        self.refresh({})

    def _pick(self, value):
        if self._var.get() == value:
            return
        self._var.set(value)
        self.refresh(self._colors)
        if self._cmd:
            self._cmd()

    def refresh(self, P: dict):
        self._colors = P
        outer = P.get("surface2", "#eef1f6")
        self.configure(bg=outer)
        active = self._var.get()
        for value, b in self._btns.items():
            if value == active:
                b.configure(bg=P.get("accent", "#2f6fe0"), fg="#ffffff")
            else:
                b.configure(bg=outer, fg=P.get("text2", "#64708a"))
