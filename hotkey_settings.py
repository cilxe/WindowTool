"""Dialog for recording custom three-key shortcuts (two modifiers + one key).

Pure tkinter, no third-party deps.  The app passes in its normalizers and
translator so this module never imports ``app`` (no circular import) and stays
usable in the off-screen test harness.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

import ui_widgets as uw

# Tk keysym -> modifier name.  Windows reports the logo key under several
# spellings depending on the Tk build, so accept all of them.
MOD_KEYSYMS = {
    "Control_L": "ctrl", "Control_R": "ctrl",
    "Alt_L": "alt", "Alt_R": "alt",
    "Shift_L": "shift", "Shift_R": "shift",
    "Win_L": "win", "Win_R": "win",
    "Super_L": "win", "Super_R": "win",
    "Meta_L": "win", "Meta_R": "win",
}
MOD_ORDER = ("ctrl", "alt", "shift", "win")


def _allowed_key(keysym: str) -> str | None:
    """Normalise a Tk keysym to the app's key name, or None if unsupported."""
    k = keysym.strip().upper()
    if len(k) == 1 and (k.isalpha() or k.isdigit()):
        return k
    if k.startswith("F") and k[1:].isdigit() and 1 <= int(k[1:]) <= 12:
        return k
    return None


class KeyRecorder(tk.Toplevel):
    """Modal capture window: waits for two held modifiers + a normal key."""

    def __init__(self, master, action_id, callback, tr, palette, icon_path=None):
        super().__init__(master)
        # Stay hidden until geometry/icon are set: otherwise Tk paints this
        # popup at its default top-left spot for one frame.
        self.withdraw()
        P = self._P = palette
        self.title(tr("hk_record_title"))
        self.resizable(False, False)
        self.transient(master)
        self.geometry("400x170")
        # Centre over the settings dialog, not over the desktop.
        uw.center_window(self, 400, 170, parent=master)
        uw.set_window_icon(self, icon_path)
        self.configure(bg=P["surface"])
        tk.Label(self, text=tr("hk_record_hint"), bg=P["surface"],
                 fg=P["text"], font=("Segoe UI", 10),
                 justify="center").pack(fill="x", padx=12, pady=(14, 6))
        self._status = tk.Label(self, text=tr("hk_status"), bg=P["surface"],
                                fg=P["text2"], font=("Segoe UI", 10, "bold"))
        self._status.pack(fill="x", padx=12, pady=8)
        self._held: set[str] = set()
        self._action_id = action_id
        self._callback = callback
        self._tr = tr
        self.bind("<KeyPress>", self._key_press)
        self.bind("<KeyRelease>", self._key_release)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.deiconify()
        self.after(50, self._focus)

    def _focus(self):
        try:
            self.grab_set()
            self.focus_force()
        except tk.TclError:
            pass

    def _key_release(self, event):
        mod = MOD_KEYSYMS.get(event.keysym)
        if mod:
            self._held.discard(mod)

    def _key_press(self, event):
        if event.keysym == "Escape":
            self.destroy()
            return
        mod = MOD_KEYSYMS.get(event.keysym)
        if mod:
            if mod not in self._held:
                self._held.add(mod)
            held = " + ".join(m.capitalize() for m in MOD_ORDER
                              if m in self._held)
            self._status.configure(text=held or self._tr("hk_status"),
                                   fg=self._P["text2"])
            return
        key = _allowed_key(event.keysym)
        if not key:
            return
        if len(self._held) != 2:
            self._status.configure(text=self._tr("hk_invalid"), fg="#C0392B")
            return
        mods = tuple(m for m in MOD_ORDER if m in self._held)
        self._callback(self._action_id, (mods, key))
        self.destroy()


class HotkeySettingsDialog(tk.Toplevel):
    """List every action, record a chord for each, save or cancel."""

    def __init__(self, master, actions, combos, defaults, lang,
                 translate, normalize, validate, format_combo, on_save,
                 palette, icon_path=None):
        super().__init__(master)
        self.withdraw()  # no top-left flash while geometry is being set
        P = self._P = palette
        self._icon_path = icon_path
        self._tr = lambda key: translate(key, lang)
        self._normalize = normalize
        self._validate = validate
        self._fmt = format_combo
        self._on_save = on_save
        self._actions = list(actions)
        self._defaults = dict(defaults)
        self._combos = {k: tuple(v) for k, v in combos.items()}
        self._buttons: dict[str, tk.Button] = {}
        self._lang = lang
        self._recorder = None

        self.title(self._tr("hk_title"))
        self.geometry("470x640")
        # Centre over the main window and use the app icon instead of Tk's
        # default feather glyph.
        uw.center_window(self, 470, 640, parent=master)
        uw.set_window_icon(self, icon_path)
        self.minsize(470, 420)
        self.configure(bg=P["root"])
        self.transient(master)

        tk.Label(self, text=self._tr("hk_title"), bg=P["root"], fg=P["text"],
                 font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=14,
                                                     pady=(12, 2))
        tk.Label(self, text=self._tr("hk_hint"), bg=P["root"], fg=P["text2"],
                 font=("Segoe UI", 9), justify="left").pack(anchor="w",
                                                            padx=14, pady=(0, 8))

        head = tk.Frame(self, bg=P["root"])
        head.pack(fill="x", padx=14)
        tk.Label(head, text=self._tr("hk_col_action"), bg=P["root"],
                 fg=P["text2"], font=("Segoe UI", 8, "bold"),
                 width=24, anchor="w").pack(side="left")
        tk.Label(head, text=self._tr("hk_col_combo"), bg=P["root"],
                 fg=P["text2"], font=("Segoe UI", 8, "bold"),
                 width=20, anchor="w").pack(side="left")

        wrap = tk.Frame(self, bg=P["root"])
        wrap.pack(fill="both", expand=True, padx=8, pady=6)
        canvas = tk.Canvas(wrap, bg=P["root"], highlightthickness=0, bd=0)
        bar = ttk.Scrollbar(wrap, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        rows = tk.Frame(canvas, bg=P["root"])
        canvas.create_window((0, 0), window=rows, anchor="nw")
        rows.bind("<Configure>",
                  lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<MouseWheel>",
                    lambda e: canvas.yview_scroll(int(-e.delta / 120), "units"))

        for action_id, _hid, label_key, _default in self._actions:
            line = tk.Frame(rows, bg=P["surface"], highlightthickness=1,
                            highlightbackground=P["border"])
            line.pack(fill="x", padx=6, pady=2)
            label = self._tr(label_key)
            if action_id.startswith("anchor_"):
                label = label.format(action_id.rsplit("_", 1)[1])
            tk.Label(line, text=label, bg=P["surface"], fg=P["text"],
                     font=("Segoe UI", 9), width=24, anchor="w").pack(
                         side="left", padx=(6, 2), pady=3)
            combo = self._combos.get(action_id, self._defaults[action_id])
            btn = tk.Button(line, text=self._fmt(*combo), bg=P["btn_bg"],
                            fg=P["btn_fg"], relief="flat", cursor="hand2",
                            font=("Segoe UI", 9), width=18,
                            command=lambda a=action_id: self._record(a))
            btn.pack(side="left", padx=2, pady=3)
            self._buttons[action_id] = btn
            tk.Button(line, text=self._tr("hk_col_default"), bg=P["btn_bg"],
                      fg=P["text2"], relief="flat", cursor="hand2",
                      font=("Segoe UI", 8),
                      command=lambda a=action_id: self._reset_one(a)).pack(
                          side="left", padx=2, pady=3)

        self._status = tk.Label(self, text="", bg=P["root"], fg=P["text2"],
                                font=("Segoe UI", 9), wraplength=430)
        self._status.pack(fill="x", padx=14, pady=(4, 2))
        foot = tk.Frame(self, bg=P["root"])
        foot.pack(fill="x", padx=14, pady=(4, 12))
        tk.Button(foot, text=self._tr("hk_save"), command=self._save,
                  bg=P["accent"], fg="white", relief="flat", cursor="hand2",
                  font=("Segoe UI", 9, "bold"), padx=14, pady=4,
                  activebackground=P["sel_fg"]).pack(side="right")
        tk.Button(foot, text=self._tr("hk_cancel"), command=self.destroy,
                  bg=P["surface"], fg=P["text"], relief="flat", cursor="hand2",
                  font=("Segoe UI", 9), padx=12, pady=4).pack(side="right",
                                                              padx=8)
        self.deiconify()

    def _record(self, action_id):
        self._recorder = KeyRecorder(self, action_id, self._recorded,
                                     self._tr, self._P, self._icon_path)

    def _recorded(self, action_id, combo):
        try:
            mods, key = self._normalize(*combo)
        except (ValueError, TypeError):
            self._status.configure(text=self._tr("hk_invalid"), fg="#C0392B")
            return
        self._combos[action_id] = (tuple(mods), key)
        self._buttons[action_id].configure(text=self._fmt(mods, key))
        self._status.configure(text=self._fmt(mods, key), fg="#1D9E75")

    def _reset_one(self, action_id):
        combo = self._defaults[action_id]
        self._combos[action_id] = tuple(combo)
        self._buttons[action_id].configure(text=self._fmt(*combo))
        self._status.configure(text=self._fmt(*combo), fg=self._P["text2"])

    def _save(self):
        if self._validate(self._combos):
            self._status.configure(text=self._tr("hk_conflict"), fg="#C0392B")
            return
        self._on_save(dict(self._combos))
        self.destroy()
