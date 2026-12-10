"""Bilingual UI strings for WindowTool (Chinese / English).

Every user-visible string lives here so the interface can be switched at
runtime without touching window-control logic.  Keys are stable identifiers;
values are (Chinese, English) pairs.  ``translate`` falls back to the key
itself for missing entries, which makes an untranslated string obvious rather
than silently showing the wrong language.
"""
from __future__ import annotations

LANG_ZH = "zh"
LANG_EN = "en"
LANGUAGES = ((LANG_ZH, "中文"), (LANG_EN, "English"))

# key -> (Chinese, English)
STRINGS: dict[str, tuple[str, str]] = {
    # ---- window / tray ----
    "app_title": ("WindowTool - 窗口管理工具", "WindowTool - Window Manager"),
    "tray_tooltip": ("WindowTool 窗口管理工具", "WindowTool Window Manager"),
    "tray_show": ("显示主窗口", "Show Main Window"),
    "tray_refresh": ("刷新窗口", "Refresh Windows"),  # legacy, no longer in the menu
    "tray_restore_all": ("恢复全部", "Restore All"),
    "tray_exit": ("退出应用", "Exit Application"),
    "tray_minimized_title": ("WindowTool 已缩小到托盘", "WindowTool minimized to tray"),
    "tray_minimized_text": ("右键托盘菜单可重新打开或退出应用",
                            "Right-click the tray icon to reopen or exit"),
    "already_running": ("WindowTool 已经在运行。", "WindowTool is already running."),

    # ---- header ----
    "close_to_tray": ("关闭后最小化到托盘", "Minimize to tray on close"),
    "language_label": ("语言 / Language", "Language / 语言"),

    # ---- body ----
    "window_list": ("窗口列表（双击置顶，右键更多）",
                    # Keep the whole parenthetical hint on the second line.
                    # Must measure under the label's wraplength (306px at
                    # Segoe UI 10 bold) or it spills onto a third line.
                    "Windows\n(double-click to pin, right-click more)"),
    "quick_actions": ("快捷操作", "Quick Actions"),
    "win_search": ("搜索窗口…", "Search windows…"),
    "grp_window": ("窗口控制", "Window state"),
    "grp_visual": ("视觉效果", "Visual effects"),
    "grp_geometry": ("几何变换", "Geometry"),
    "fine_tune": ("精细调节", "Fine tune"),
    "theme": ("主题", "Theme"),
    "opacity": ("透明度", "Opacity"),
    # Short status tags shown in the window-list subtitle / dots.
    "tag_pin": ("置顶", "Pinned"),
    "tag_pip": ("画中画", "PiP"),
    "tag_crop": ("裁剪", "Crop"),
    "tag_dark": ("暗黑", "Dark"),
    "tag_dim": ("压暗", "Dim"),
    "tag_click": ("穿透", "Click"),
    "tag_rotate": ("旋转", "Rotated"),
    "rotation_label": ("旋转角度 (-180°~+180°, 0° = 原样)",
                       "Rotation (-180°~+180°, 0° = original)"),
    "refresh": ("刷新窗口", "Refresh"),

    # ---- action buttons (base labels) ----
    "act_top": ("置顶 / 取消", "Pin / Unpin"),
    "act_pip": ("画中画", "Picture-in-\nPicture"),
    "act_crop": ("裁剪", "Crop"),
    "act_freecrop": ("自定义裁剪(画线)", "Freeform Crop (draw)"),
    "act_dark": ("暗黑界面", "Dark Interface"),
    "act_click": ("点击穿透", "Click-through"),
    "act_dim": ("夜间压暗", "Night Dim"),
    "act_rotate": ("窗口旋转90°", "Rotate 90°"),
    "act_rotate_idle": ("旋转 90°", "Rotate 90°"),
    "act_reset": ("恢复全部 (Ctrl+Alt+R)", "Restore All (Ctrl+Alt+R)"),

    # ---- toggled (active) button labels ----
    "act_top_on": ("取消置顶", "Unpin"),
    "act_pip_on": ("退出画中画", "Exit PiP"),
    "act_crop_on": ("取消裁剪", "Cancel Crop"),
    "act_freecrop_on": ("取消自定义裁剪", "Cancel Freeform Crop"),
    "act_dark_on": ("取消暗黑界面", "Cancel Dark"),
    "act_click_on": ("取消点击穿透", "Cancel Click-through"),
    "act_dim_on": ("取消夜间压暗", "Cancel Dim"),
    "act_rotate_on": ("旋转 90° (已启用)", "Rotate 90° (active)"),
    "act_reset_short": ("恢复全部", "Restore All"),

    # ---- context menu ----
    "menu_pin": ("置顶窗口", "Pin Window"),
    "menu_unpin": ("取消置顶", "Unpin Window"),
    "menu_pip": ("画中画", "Picture-in-Picture"),
    "menu_pip_exit": ("退出画中画", "Exit PiP"),
    "menu_crop": ("裁剪", "Crop"),
    "menu_crop_exit": ("取消裁剪", "Cancel Crop"),
    "menu_dark": ("暗黑界面", "Dark Interface"),
    "menu_dark_exit": ("取消暗黑界面", "Cancel Dark"),
    "menu_click": ("点击穿透", "Click-through"),
    "menu_click_exit": ("取消点击穿透", "Cancel Click-through"),
    "menu_dim": ("夜间压暗", "Night Dim"),
    "menu_dim_exit": ("取消夜间压暗", "Cancel Dim"),
    "menu_rotate": ("旋转 90°", "Rotate 90°"),
    "menu_rotate_more": ("再旋转 90°（0° 还原）", "Rotate 90° again (0° restores)"),

    # ---- bottom hint ----
    "hint_line1": ("Ctrl+Alt+T 置顶 · P 画中画 · C 穿透 · O/I 透明度 · H 隐藏",
                   "Ctrl+Alt+T Pin · P PiP · C Click-through · O/I Opacity · H Hide"),
    "hint_line2": ("Ctrl+Alt+左键 拖动裁剪窗口 · 列表每 3 秒自动刷新",
                   "Ctrl+Alt+Left-drag moves a cropped window · list refreshes every 3s"),

    # ---- crop selector overlay ----
    "crop_hint_free": ("按住鼠标沿窗口边缘画一圈（松手闭合）· Enter 取中间 60% · Esc 取消",
                       "Draw a loop around the window (release to close) · Enter for middle 60% · Esc to cancel"),
    "crop_hint_rect": ("拖动选择裁剪区域 · Enter 取目标中间 60% · Esc 取消",
                       "Drag to select a crop area · Enter for middle 60% · Esc to cancel"),

    # ---- dialogs / messages ----
    "dialog_admin_title": ("需要管理员权限", "Administrator Privilege Required"),
    "dialog_admin_body": (
        "「{title}」是以管理员身份运行的程序，当前权限无法控制它。\n\n"
        "是否以管理员身份重新启动 WindowTool？\n"
        "（重启后本窗口会关闭，请在 UAC 提示中点击「是」）",
        "\"{title}\" is running as administrator and cannot be controlled with the "
        "current privileges.\n\nRestart WindowTool as administrator?\n"
        "(This window will close; click \"Yes\" in the UAC prompt.)"),
    "dialog_admin_fail": (
        "以管理员身份启动失败，请手动右键 exe 选择「以管理员身份运行」。",
        "Failed to start as administrator. Please right-click the exe and choose "
        "\"Run as administrator\"."),
    "dialog_select_window": ("请先选择一个窗口", "Please select a window first"),
    "dialog_rotate_title": ("窗口旋转", "Window Rotation"),
    "dialog_rotate_fail": ("无法为该窗口创建旋转预览，请换一个窗口重试。",
                           "Could not create a rotation preview for this window. "
                           "Please try another one."),
    "fallback_title": ("该程序", "This program"),

    # ---- custom hotkeys ----
    "hk_settings": ("按键设置", "Hotkey Settings"),
    "hk_title": ("自定义按键设置", "Custom Hotkeys"),
    "hk_hint": ("每个功能 = 两个修饰键 + 一个普通键，同时按下。\n"
                "修饰键：Ctrl / Alt / Shift / Win；普通键：字母、数字或 F1–F12。",
                "Each action = two modifiers + one normal key, pressed together.\n"
                "Modifiers: Ctrl / Alt / Shift / Win; key: letter, digit or F1-F12."),
    "hk_col_action": ("功能", "Action"),
    "hk_col_combo": ("当前按键", "Current keys"),
    "hk_col_record": ("录制", "Record"),
    "hk_col_default": ("恢复默认", "Reset"),
    "hk_record_title": ("录制按键", "Recording"),
    "hk_record_hint": ("请同时按住两个修饰键，再按一个普通键…\n"
                       "Esc 取消",
                       "Hold two modifiers, then press one normal key...\n"
                       "Esc to cancel"),
    "hk_status": ("等待按键…", "Waiting for keys..."),
    "hk_invalid": ("必须同时按下两个不同的修饰键和一个普通键。",
                   "Hold exactly two different modifiers and one normal key."),
    "hk_conflict": ("该组合已经分配给其他功能，请换一个。",
                    "That combination is already used by another action."),
    "hk_saved": ("按键设置已保存。", "Hotkeys saved."),
    "hk_save": ("保存", "Save"),
    "hk_cancel": ("取消", "Cancel"),
    "hk_close": ("关闭", "Close"),
    "hk_top": ("置顶 / 取消置顶", "Pin / Unpin"),
    "hk_pip": ("画中画", "Picture-in-Picture"),
    "hk_hide": ("隐藏窗口", "Hide Window"),
    "hk_op_down": ("透明度降低", "Decrease Opacity"),
    "hk_op_up": ("透明度提高", "Increase Opacity"),
    "hk_click": ("点击穿透", "Click-through"),
    "hk_reset": ("恢复全部", "Restore All"),
    "hk_crop": ("框选裁剪", "Crop"),
    "hk_rotate": ("旋转 90°", "Rotate 90°"),
    "hk_anchor": ("锚定窗口 {}", "Anchor window {}"),
}


def translate(key: str, lang: str = LANG_ZH) -> str:
    """Return a translated string; fall back to Chinese, then to the key."""
    item = STRINGS.get(key)
    if not item:
        return key
    return item[0] if lang == LANG_ZH else item[1]


def language_name(lang: str) -> str:
    """Return the native display name of a language code."""
    for code, name in LANGUAGES:
        if code == lang:
            return name
    return lang
