"""Consistent application-window design system (shadcn/ui & SnowUI Dashboard tokens).

Applies cohesive light and dark themes across MainWindow and Dialogs without
altering the custom-painted floating/docked UsageBar surface.
"""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QWidget

DARK_COLORS = {
    "#f8fafc": "#09090b",
    "#f5f6f8": "#09090b",
    "#ffffff": "#18181b",
    "white": "#18181b",
    "#0f172a": "#fafafa",
    "#303747": "#fafafa",
    "#f1f5f9": "#27272a",
    "#f0f3f8": "#27272a",
    "#dbeaff": "#1e3a5f",
    "#163d71": "#ffffff",
    "#64748b": "#a1a1aa",
    "#78869b": "#a1a1aa",
    "#e2e8f0": "#27272a",
    "#dfe3ea": "#27272a",
    "#e7ebf2": "#27272a",
    "#536177": "#a1a1aa",
    "#173e71": "#fafafa",
    "#edf3fc": "#27272a",
    "#d9dfe8": "#3f3f46",
    "#8e9cb1": "#71717a",
    "#e8edf4": "#27272a",
    "#c7d0df": "#3f3f46",
    "#778397": "#71717a",
    "#cbd4e1": "#3f3f46",
    "#cbd5e1": "#3f3f46",
    "#dce9fb": "#27272a",
    "#143967": "#fafafa",
    "#e1edff": "#27272a",
    "#edf3ff": "#27272a",
}


def dark_windows() -> bool:
    app = QApplication.instance()
    return bool(app and app.property("usagedesk_dark_windows"))


def theme_color(color: str) -> str:
    return DARK_COLORS.get(color, color) if dark_windows() else color


def themed_style(style: str) -> str:
    if dark_windows():
        # Replace original tokens once; do not transform replacement colors again.
        style = re.sub(
            r"#[0-9a-fA-F]{6}|\bwhite\b",
            lambda match: DARK_COLORS.get(match[0], match[0]),
            style,
        )
    return style


def theme_tokens(dark: bool) -> dict[str, str]:
    if dark:
        return {
            "bg": "#15181f",
            "sidebar": "#101319",
            "surface": "#1e232d",
            "subtle": "#27272a",
            "subtle_hover": "#323238",
            "border": "#303846",
            "border_strong": "#3f3f46",
            "text": "#fafafa",
            "muted": "#a1a1aa",
            "disabled": "#71717a",
            "primary_bg": "#fafafa",
            "primary_hover": "#e4e4e7",
            "primary_pressed": "#d4d4d8",
            "primary_fg": "#09090b",
            "accent": "#3b82f6",
            "accent_soft": "#172554",
            "danger_fg": "#f87171",
            "danger_border": "#7f1d1d",
            "danger_hover": "#2c1416",
            "input_bg": "#111114",
            "scroll_handle": "#3f3f46",
            "scroll_hover": "#52525b",
            "nav_active_bg": "#163831",
            "nav_active_fg": "#63e6cc",
            "nav_hover_bg": "#1d1d21",
            "pill_bg": "#27272a",
            "pill_fg": "#d4d4d8",
        }
    return {
        "bg": "#f8fafc",
        "sidebar": "#ffffff",
        "surface": "#ffffff",
        "subtle": "#f1f5f9",
        "subtle_hover": "#e2e8f0",
        "border": "#e2e8f0",
        "border_strong": "#cbd5e1",
        "text": "#0f172a",
        "muted": "#64748b",
        "disabled": "#94a3b8",
        "primary_bg": "#0f172a",
        "primary_hover": "#1e293b",
        "primary_pressed": "#334155",
        "primary_fg": "#ffffff",
        "accent": "#2563eb",
        "accent_soft": "#eff6ff",
        "danger_fg": "#dc2626",
        "danger_border": "#fecaca",
        "danger_hover": "#fef2f2",
        "input_bg": "#ffffff",
        "scroll_handle": "#cbd5e1",
        "scroll_hover": "#94a3b8",
        "nav_active_bg": "#d7f4ee",
        "nav_active_fg": "#006b5c",
        "nav_hover_bg": "#f8fafc",
        "pill_bg": "#f1f5f9",
        "pill_fg": "#475569",
    }


def build_window_stylesheet(dark: bool) -> str:
    t = theme_tokens(dark)
    assets = Path(__file__).parent / "assets"
    check_svg = (assets / "check.svg").as_posix()
    chevron_svg = (assets / ("chevron-dark.svg" if dark else "chevron.svg")).as_posix()

    return f"""
        QMainWindow, QDialog, QMessageBox {{
            background: {t["bg"]};
            color: {t["text"]};
        }}

        QWidget#appShell, QWidget#mainContent, QWidget#displayPage, QWidget#programPage,
        QWidget#pageScrollContent {{
            background: {t["bg"]};
            color: {t["text"]};
        }}

        /* Sidebar Navigation Rail (SnowUI Dashboard style) */
        QFrame#studioHeader {{
            background: {t["sidebar"]}; border-bottom:1px solid {t["border"]};
        }}
        QFrame#studioCard {{
            border:1px solid {t["border_strong"]}; border-radius:12px; background:{t["surface"]};
        }}
        QLabel#cardCaption {{ font-weight:600; background:transparent; }}
        QPushButton[scenario="true"] {{ padding:4px 10px; min-height:18px; }}
        QPushButton[scenario="true"]:checked {{ background:{t["nav_active_bg"]}; color:{t["nav_active_fg"]}; }}
        QFrame#sidebar {{
            background: {t["sidebar"]};
            border-right: 1px solid {t["border"]};
        }}
        QLabel#brandTitle {{
            color: {t["text"]};
            font-size: 14px;
            font-weight: 700;
            background: transparent;
        }}
        QLabel#versionBadge {{
            color: {t["pill_fg"]};
            background: {t["pill_bg"]};
            border: 1px solid {t["border"]};
            border-radius: 9px;
            padding: 1px 7px;
            font-size: 10px;
            font-weight: 600;
        }}
        QPushButton#foldSection {{
            text-align: left; border: none; background: transparent;
            padding: 2px 4px; font-weight: 600;
        }}
        QPushButton#navSectionLabel {{
            border: none;
            text-align: left;
            min-height: 16px;
            color: {t["muted"]};
            font-size: 11px;
            font-weight: 600;
            padding: 8px 10px 2px 10px;
            background: transparent;
        }}
        QPushButton[nav="true"] {{
            text-align: left;
            background: transparent;
            color: {t["muted"]};
            border: none;
            border-radius: 8px;
            padding: 8px 12px;
            min-height: 20px;
            font-size: 13px;
            font-weight: 500;
        }}
        QPushButton[nav="true"]:hover {{
            background: {t["nav_hover_bg"]};
            color: {t["text"]};
        }}
        QPushButton[nav="true"]:checked {{
            background: {t["nav_active_bg"]};
            color: {t["nav_active_fg"]};
            font-weight: 600;
        }}
        QPushButton[nav="true"]:focus {{
            border: none;
            outline: none;
        }}
        QPushButton[themeSwitch="true"] {{
            background: {t["surface"]};
            color: {t["muted"]};
            border: 1px solid {t["border_strong"]};
            border-radius: 7px;
            padding: 6px 1px;
            min-width: 0;
            font-size: 12px;
        }}
        QPushButton[themeSwitch="true"]:hover {{
            color: {t["text"]};
            border-color: {t["accent"]};
        }}
        QPushButton[themeSwitch="true"]:checked {{
            background: {t["accent"]};
            color: white;
            font-weight: 600;
        }}

        /* Content Page Header */
        QFrame#pageHeader {{
            background: {t["sidebar"]};
            border-bottom: 1px solid {t["border"]};
        }}
        QLabel#pageTitle {{
            color: {t["text"]};
            font-size: 16px;
            font-weight: 700;
            background: transparent;
        }}
        QLabel#pageSubtitle {{
            color: {t["muted"]};
            font-size: 12px;
            background: transparent;
        }}

        /* Sticky Footer Bar */
        QFrame#footerBar {{
            background: {t["sidebar"]};
            border-top: 1px solid {t["border"]};
        }}

        /* MainWindow hidden tab bar container */
        QTabWidget#mainTabs::pane {{
            border: none;
            background: {t["bg"]};
        }}

        /* Segmented Pill Tabs (shadcn/ui style for inner subtabs & dialogs) */
        QDialog QTabWidget::pane, QMainWindow QTabWidget::pane {{
            border: none;
            background: transparent;
            margin-top: 8px;
        }}
        QDialog QTabBar, QMainWindow QTabBar {{
            background: {t["subtle"]};
            border-radius: 8px;
            padding: 3px;
        }}
        QDialog QTabBar::tab, QMainWindow QTabBar::tab {{
            background: transparent;
            color: {t["muted"]};
            border: none;
            border-radius: 6px;
            padding: 6px 14px;
            margin: 2px;
            font-weight: 500;
        }}
        QDialog QTabBar::tab:selected, QMainWindow QTabBar::tab:selected {{
            background: {t["surface"]};
            color: {t["text"]};
            border: 1px solid {t["border"]};
            font-weight: 600;
        }}
        QDialog QTabBar::tab:hover:!selected, QMainWindow QTabBar::tab:hover:!selected {{
            color: {t["text"]};
        }}

        /* Cards (QGroupBox & QFrame[card="true"]) */
        QMainWindow QGroupBox, QDialog QGroupBox {{
            background: {t["surface"]};
            border: 1px solid {t["border"]};
            border-radius: 12px;
            margin-top: 0px;
            padding: 44px 18px 16px 18px;
            color: {t["text"]};
        }}
        QMainWindow QGroupBox::title, QDialog QGroupBox::title {{
            subcontrol-origin: padding;
            subcontrol-position: top left;
            left: 18px;
            top: 14px;
            padding: 0px;
            color: {t["text"]};
            font-size: 13px;
            font-weight: 600;
            background: transparent;
        }}
        QFrame[card="true"] {{
            background: {t["surface"]};
            border: 1px solid {t["border"]};
            border-radius: 12px;
        }}

        /* Labels */
        QMainWindow QLabel, QDialog QLabel {{
            color: {t["text"]};
            background: transparent;
        }}
        QLabel[muted="true"] {{
            color: {t["muted"]};
            font-size: 12px;
        }}

        /* Buttons (shadcn/ui default, primary, danger) */
        QMainWindow QPushButton, QDialog QPushButton, QMessageBox QPushButton {{
            background: {t["surface"]};
            color: {t["text"]};
            border: 1px solid {t["border_strong"]};
            border-radius: 8px;
            min-height: 30px;
            padding: 0px 14px;
            font-weight: 500;
        }}
        QMainWindow QPushButton:hover, QDialog QPushButton:hover, QMessageBox QPushButton:hover {{
            background: {t["subtle"]};
        }}
        QMainWindow QPushButton:pressed, QDialog QPushButton:pressed, QMessageBox QPushButton:pressed {{
            background: {t["subtle_hover"]};
        }}
        QMainWindow QPushButton:disabled, QDialog QPushButton:disabled {{
            color: {t["disabled"]};
            border-color: {t["border"]};
            background: {t["bg"]};
        }}
        QMainWindow QPushButton:focus, QDialog QPushButton:focus {{
            border: 1px solid {t["accent"]};
        }}
        QPushButton[variant="primary"], QPushButton#saveDisplay {{
            background: {t["primary_bg"]};
            color: {t["primary_fg"]};
            border: 1px solid {t["primary_bg"]};
            font-weight: 600;
        }}
        QPushButton[variant="primary"]:hover, QPushButton#saveDisplay:hover {{
            background: {t["primary_hover"]};
            border-color: {t["primary_hover"]};
        }}
        QPushButton[variant="primary"]:pressed, QPushButton#saveDisplay:pressed {{
            background: {t["primary_pressed"]};
            border-color: {t["primary_pressed"]};
        }}
        QPushButton#saveDisplay {{
            min-width:54px; background:#64e4ce; color:#102b27; border:1px solid #43cbb5;
        }}
        QPushButton[variant="danger"] {{
            background: {t["surface"]};
            color: {t["danger_fg"]};
            border: 1px solid {t["danger_border"]};
            font-weight: 600;
        }}
        QPushButton[variant="danger"]:hover {{
            background: {t["danger_hover"]};
        }}

        /* Inputs & Selects (shadcn/ui Select / Input) */
        QMainWindow QComboBox, QDialog QComboBox {{
            background: {t["input_bg"]};
            color: {t["text"]};
            border: 1px solid {t["border_strong"]};
            border-radius: 8px;
            min-height: 32px;
            padding: 0px 10px;
        }}
        QMainWindow QComboBox:hover, QDialog QComboBox:hover {{
            border-color: {t["muted"]};
        }}
        QMainWindow QComboBox:focus, QDialog QComboBox:focus {{
            border: 1px solid {t["accent"]};
        }}
        QMainWindow QComboBox:disabled, QDialog QComboBox:disabled {{
            color: {t["disabled"]};
            background: {t["bg"]};
            border-color: {t["border"]};
        }}
        QMainWindow QComboBox::drop-down, QDialog QComboBox::drop-down {{
            border: none;
            width: 28px;
        }}
        QMainWindow QComboBox::down-arrow, QDialog QComboBox::down-arrow {{
            image: url("{chevron_svg}");
            width: 12px;
            height: 12px;
        }}

        QMainWindow QLineEdit, QDialog QLineEdit,
        QMainWindow QKeySequenceEdit, QDialog QKeySequenceEdit,
        QMainWindow QPlainTextEdit, QDialog QPlainTextEdit {{
            background: {t["input_bg"]};
            color: {t["text"]};
            border: 1px solid {t["border_strong"]};
            border-radius: 8px;
            padding: 5px 10px;
            min-height: 22px;
        }}
        QMainWindow QLineEdit:focus, QDialog QLineEdit:focus,
        QMainWindow QKeySequenceEdit:focus, QDialog QKeySequenceEdit:focus,
        QMainWindow QPlainTextEdit:focus, QDialog QPlainTextEdit:focus {{
            border: 1px solid {t["accent"]};
        }}

        /* ListWidget */
        QMainWindow QListWidget, QDialog QListWidget {{
            background: {t["surface"]};
            color: {t["text"]};
            border: 1px solid {t["border"]};
            border-radius: 10px;
            padding: 4px;
            outline: 0;
        }}
        QMainWindow QListWidget::item, QDialog QListWidget::item {{
            padding: 8px 10px;
            border-radius: 6px;
            margin: 1px 0px;
        }}
        QMainWindow QListWidget::item:hover, QDialog QListWidget::item:hover {{
            background: {t["subtle"]};
        }}
        QMainWindow QListWidget::item:selected, QDialog QListWidget::item:selected {{
            background: {t["accent_soft"]};
            color: {t["text"]};
        }}

        /* CheckBox (shadcn/ui crisp 16x16 rounded square) */
        QMainWindow QCheckBox, QDialog QCheckBox {{
            color: {t["text"]};
            spacing: 8px;
            background: transparent;
            padding: 2px 0px;
        }}
        QMainWindow QCheckBox:disabled, QDialog QCheckBox:disabled {{
            color: {t["disabled"]};
        }}
        QMainWindow QCheckBox::indicator, QDialog QCheckBox::indicator {{
            width: 16px;
            height: 16px;
            background: {t["input_bg"]};
            border: 1.5px solid {t["border_strong"]};
            border-radius: 4px;
        }}
        QMainWindow QCheckBox::indicator:hover, QDialog QCheckBox::indicator:hover {{
            border-color: {t["accent"]};
        }}
        QMainWindow QCheckBox::indicator:checked, QDialog QCheckBox::indicator:checked {{
            background: {t["accent"]};
            border-color: {t["accent"]};
            image: url("{check_svg}");
        }}
        QMainWindow QCheckBox::indicator:disabled, QDialog QCheckBox::indicator:disabled {{
            background: {t["subtle"]};
            border-color: {t["border"]};
        }}

        /* Slider (shadcn/ui 4px track + circular ringed handle) */
        QMainWindow QSlider::groove:horizontal, QDialog QSlider::groove:horizontal {{
            height: 5px;
            background: {t["subtle"]};
            border-radius: 2px;
        }}
        QMainWindow QSlider::sub-page:horizontal, QDialog QSlider::sub-page:horizontal {{
            background: {t["accent"]};
            border-radius: 2px;
        }}
        QMainWindow QSlider::sub-page:horizontal:disabled, QDialog QSlider::sub-page:horizontal:disabled {{
            background: {t["border_strong"]};
        }}
        QMainWindow QSlider::handle:horizontal, QDialog QSlider::handle:horizontal {{
            background: {t["surface"]};
            border: 2px solid {t["accent"]};
            width: 12px;
            height: 12px;
            margin: -5px 0px;
            border-radius: 8px;
        }}
        QMainWindow QSlider::handle:horizontal:disabled, QDialog QSlider::handle:horizontal:disabled {{
            background: {t["subtle"]};
            border-color: {t["border_strong"]};
        }}

        /* ScrollArea & Minimal Pill ScrollBars */
        QMainWindow QScrollArea, QDialog QScrollArea {{
            border: none;
            background: transparent;
        }}
        QMainWindow QScrollArea > QWidget > QWidget,
        QDialog QScrollArea > QWidget > QWidget {{
            background: transparent;
        }}
        QMainWindow QScrollBar:vertical, QDialog QScrollBar:vertical {{
            background: transparent;
            width: 8px;
            margin: 4px 2px;
        }}
        QMainWindow QScrollBar::handle:vertical, QDialog QScrollBar::handle:vertical {{
            background: {t["scroll_handle"]};
            border-radius: 4px;
            min-height: 28px;
        }}
        QMainWindow QScrollBar::handle:vertical:hover, QDialog QScrollBar::handle:vertical:hover {{
            background: {t["scroll_hover"]};
        }}
        QMainWindow QScrollBar::add-line:vertical, QDialog QScrollBar::add-line:vertical,
        QMainWindow QScrollBar::sub-line:vertical, QDialog QScrollBar::sub-line:vertical,
        QMainWindow QScrollBar::add-page:vertical, QDialog QScrollBar::add-page:vertical,
        QMainWindow QScrollBar::sub-page:vertical, QDialog QScrollBar::sub-page:vertical {{
            background: transparent;
            height: 0px;
        }}

        /* Status Bar */
        QMainWindow QStatusBar {{
            background: {t["sidebar"]};
            color: {t["muted"]};
            border-top: 1px solid {t["border"]};
            font-size: 11px;
            padding: 2px 10px;
        }}

        /* Menus (Modern rounded dropdowns) */
        QMenu {{
            background: {t["surface"]};
            color: {t["text"]};
            border: 1px solid {t["border_strong"]};
            border-radius: 8px;
            padding: 4px;
        }}
        QMenu::item {{
            padding: 6px 24px 6px 12px;
            border-radius: 5px;
        }}
        QMenu::item:selected {{
            background: {t["subtle"]};
            color: {t["text"]};
        }}
        QMenu::item:disabled {{
            color: {t["disabled"]};
        }}
        QMenu::separator {{
            height: 1px;
            background: {t["border"]};
            margin: 4px 8px;
        }}
    """


def apply_theme(app: QApplication, choice: str) -> None:
    dark = choice == "dark" or (
        choice == "system" and app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    )
    app.setProperty("usagedesk_dark_windows", dark)
    app.setStyle("Fusion")
    t = theme_tokens(dark)
    palette = QPalette()
    for role, hex_color in (
        (QPalette.Window, t["bg"]),
        (QPalette.WindowText, t["text"]),
        (QPalette.Base, t["surface"]),
        (QPalette.AlternateBase, t["subtle"]),
        (QPalette.Text, t["text"]),
        (QPalette.Button, t["surface"]),
        (QPalette.ButtonText, t["text"]),
        (QPalette.Highlight, t["accent"]),
        (QPalette.HighlightedText, "#ffffff"),
        (QPalette.ToolTipBase, t["surface"]),
        (QPalette.ToolTipText, t["text"]),
        (QPalette.PlaceholderText, t["muted"]),
    ):
        palette.setColor(role, QColor(hex_color))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor(t["disabled"]))
    app.setPalette(palette)
    app.setStyleSheet(build_window_stylesheet(dark))
    # Update explicit popup styles after Qt finishes palette propagation. Replacing
    # a popup from paletteChanged can destroy widgets during Qt's own traversal.
    for window in app.topLevelWidgets():
        for widget in [window, *window.findChildren(QWidget)]:
            refresh = getattr(widget, "refresh_theme", None)
            if callable(refresh):
                refresh()
