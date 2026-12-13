"""Farbschemata (Hell, Dunkel, Hoher Kontrast) im Pixel-Look. Alle Text/Hintergrund-Paare sind auf WCAG-Kontrast geprueft."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str          # Fenster
    surface: str     # Karten, Eingabefelder
    surface2: str    # abgesetzte Flaechen, Tabellenkopf
    text: str
    muted: str       # Nebentext
    border: str
    accent: str      # Hauptknopf (Hintergrund)
    on_accent: str   # Text auf Hauptknopf
    link: str
    ok: str
    warn: str
    danger: str
    on_danger: str
    focus: str
    select_bg: str
    select_fg: str
    banner_bg: str   # Hinweisleiste (Test-Hinweis)
    banner_fg: str


LIGHT = Palette("light", bg="#f6f1e7", surface="#ffffff", surface2="#ebe3d3", text="#1d1a16", muted="#554c40", border="#3b2a1a",
                accent="#8a4b0f", on_accent="#ffffff", link="#0b4f9c", ok="#14603a", warn="#7a4b00", danger="#a11d1d",
                on_danger="#ffffff", focus="#0b57d0", select_bg="#1b4f9c", select_fg="#ffffff",
                banner_bg="#fff1c2", banner_fg="#3b2500")
DARK = Palette("dark", bg="#1c1814", surface="#2a241d", surface2="#352d24", text="#f4ede0", muted="#c9bfae", border="#e0a458",
               accent="#f0b25e", on_accent="#1c1308", link="#8ec2ff", ok="#7fe0a4", warn="#ffd27a", danger="#ff8f8f",
               on_danger="#2a0505", focus="#7fb6ff", select_bg="#f0b25e", select_fg="#1c1308",
               banner_bg="#4a3a14", banner_fg="#ffeebb")
CONTRAST = Palette("contrast", bg="#000000", surface="#000000", surface2="#1a1a1a", text="#ffffff", muted="#ffffff", border="#ffff00",
                   accent="#ffff00", on_accent="#000000", link="#00ffff", ok="#00ff66", warn="#ffff00", danger="#ff6666",
                   on_danger="#000000", focus="#00ffff", select_bg="#ffff00", select_fg="#000000",
                   banner_bg="#ffff00", banner_fg="#000000")
PALETTES = {"light": LIGHT, "dark": DARK, "contrast": CONTRAST}


def _lin(c: int) -> float:
    c = c / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hexcol: str) -> float:
    h = hexcol.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def text_pairs(p: Palette) -> list[tuple[str, str, str]]:
    """(Beschreibung, Vordergrund, Hintergrund) aller Text-Kombinationen, die im Programm vorkommen."""
    return [("text/bg", p.text, p.bg), ("text/surface", p.text, p.surface), ("text/surface2", p.text, p.surface2),
            ("muted/bg", p.muted, p.bg), ("muted/surface", p.muted, p.surface), ("accent-button", p.on_accent, p.accent),
            ("selection", p.select_fg, p.select_bg), ("danger-button", p.on_danger, p.danger),
            ("link/bg", p.link, p.bg), ("link/surface", p.link, p.surface),
            ("ok/surface", p.ok, p.surface), ("warn/surface", p.warn, p.surface), ("danger-text/surface", p.danger, p.surface),
            ("banner", p.banner_fg, p.banner_bg)]


def non_text_pairs(p: Palette) -> list[tuple[str, str, str]]:
    """Bedienelemente muessen sich mit >= 3:1 abheben (WCAG 1.4.11)."""
    return [("border/bg", p.border, p.bg), ("border/surface", p.border, p.surface), ("focus/bg", p.focus, p.bg),
            ("focus/surface", p.focus, p.surface)]


def build_qss(p: Palette, scale: float = 1.0, roomy: bool = False, thick_focus: bool = True) -> str:
    pad_v = int(round((9 if roomy else 5) * scale))
    pad_h = int(round((16 if roomy else 10) * scale))
    row = int(round((8 if roomy else 3) * scale))
    focus_w = 4 if thick_focus else 2
    return f"""
* {{ outline: none; }}
QWidget {{ background-color: {p.bg}; color: {p.text}; }}
QLabel, QCheckBox, QRadioButton, QGroupBox {{ background: transparent; }}
QMainWindow, QDialog {{ background-color: {p.bg}; }}
QToolTip {{ background-color: {p.surface}; color: {p.text}; border: 2px solid {p.border}; padding: 4px; }}
QFrame#card, QGroupBox {{ background-color: {p.surface}; border: 2px solid {p.border}; border-radius: 0px; margin-top: 1.4em; padding: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 6px; background-color: {p.bg}; color: {p.text}; font-weight: bold; }}
QFrame#banner {{ background-color: {p.banner_bg}; border: 3px solid {p.border}; border-radius: 0px; }}
QFrame#banner QLabel {{ color: {p.banner_fg}; background: transparent; }}
QFrame#header {{ background-color: {p.surface2}; border-bottom: 3px solid {p.border}; }}
QFrame#header QLabel {{ background: transparent; }}
QLabel#muted {{ color: {p.muted}; }}
QLabel#h1 {{ font-size: {int(round(20 * scale))}px; font-weight: bold; }}
QLabel#h2 {{ font-weight: bold; }}
QLabel#ok {{ color: {p.ok}; font-weight: bold; }}
QLabel#warn {{ color: {p.warn}; font-weight: bold; }}
QLabel#danger {{ color: {p.danger}; font-weight: bold; }}
QPushButton {{ background-color: {p.surface}; color: {p.text}; border: 2px solid {p.border}; border-bottom: 5px solid {p.border};
  border-right: 5px solid {p.border}; border-radius: 0px; padding: {pad_v}px {pad_h}px; min-height: 1.3em; }}
QPushButton:hover {{ background-color: {p.surface2}; }}
QPushButton:pressed {{ border-bottom: 2px solid {p.border}; border-right: 2px solid {p.border}; padding-top: {pad_v + 3}px; padding-left: {pad_h + 3}px; }}
QPushButton:disabled {{ color: {p.muted}; border-color: {p.muted}; }}
QPushButton:focus, QToolButton:focus {{ border: {focus_w}px solid {p.focus}; border-bottom: {focus_w + 3}px solid {p.focus}; border-right: {focus_w + 3}px solid {p.focus}; }}
QPushButton#primary {{ background-color: {p.accent}; color: {p.on_accent}; font-weight: bold; }}
QPushButton#primary:disabled {{ background-color: {p.surface2}; color: {p.muted}; }}
QPushButton#danger {{ background-color: {p.danger}; color: {p.on_danger}; font-weight: bold; }}
QPushButton#danger:disabled {{ background-color: {p.surface2}; color: {p.muted}; }}
QToolButton {{ background-color: {p.surface}; color: {p.text}; border: 2px solid {p.border}; border-radius: 0px; padding: {pad_v}px; }}
QToolButton:hover {{ background-color: {p.surface2}; }}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background-color: {p.surface}; color: {p.text};
  border: 2px solid {p.border}; border-radius: 0px; padding: {max(2, pad_v - 1)}px 6px; selection-background-color: {p.select_bg}; selection-color: {p.select_fg}; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border: {focus_w}px solid {p.focus}; }}
QComboBox QAbstractItemView {{ background-color: {p.surface}; color: {p.text}; selection-background-color: {p.select_bg}; selection-color: {p.select_fg}; border: 2px solid {p.border}; }}
QCheckBox, QRadioButton {{ spacing: 8px; padding: {row}px 2px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 18px; height: 18px; border: 2px solid {p.border}; background: {p.surface}; border-radius: 0px; }}
QRadioButton::indicator {{ border-radius: 9px; }}
QCheckBox::indicator:checked {{ background: {p.accent}; image: none; border: 2px solid {p.border}; }}
QRadioButton::indicator:checked {{ background: {p.accent}; }}
QCheckBox:focus, QRadioButton:focus {{ border: {focus_w}px solid {p.focus}; }}
QListWidget, QTreeWidget, QTableView, QTableWidget, QListView, QTreeView {{ background-color: {p.surface}; alternate-background-color: {p.surface2};
  color: {p.text}; border: 2px solid {p.border}; border-radius: 0px; gridline-color: {p.muted}; selection-background-color: {p.select_bg}; selection-color: {p.select_fg}; }}
QListWidget:focus, QTreeWidget:focus, QTableView:focus, QTableWidget:focus {{ border: {focus_w}px solid {p.focus}; }}
QListWidget::item {{ padding: {row + 6}px; }}
QListWidget::item:selected, QTreeWidget::item:selected, QTableView::item:selected {{ background-color: {p.select_bg}; color: {p.select_fg}; }}
QHeaderView::section {{ background-color: {p.surface2}; color: {p.text}; border: 1px solid {p.border}; padding: 4px 6px; font-weight: bold; }}
QTabWidget::pane {{ border: 2px solid {p.border}; background: {p.bg}; top: -2px; }}
QTabBar::tab {{ background: {p.surface2}; color: {p.text}; border: 2px solid {p.border}; padding: {pad_v + 1}px {pad_h}px; margin-right: 2px; }}
QTabBar::tab:selected {{ background: {p.accent}; color: {p.on_accent}; font-weight: bold; }}
QTabBar::tab:focus {{ border: {focus_w}px solid {p.focus}; }}
QProgressBar {{ border: 2px solid {p.border}; background: {p.surface}; color: {p.text}; text-align: center; border-radius: 0px; min-height: 1.4em; }}
QProgressBar::chunk {{ background-color: {p.accent}; }}
QScrollBar:vertical {{ background: {p.surface2}; width: 16px; border: 1px solid {p.border}; }}
QScrollBar:horizontal {{ background: {p.surface2}; height: 16px; border: 1px solid {p.border}; }}
QScrollBar::handle {{ background: {p.border}; min-height: 28px; min-width: 28px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QSlider::groove:horizontal {{ height: 8px; background: {p.surface2}; border: 2px solid {p.border}; }}
QSlider::handle:horizontal {{ background: {p.accent}; border: 2px solid {p.border}; width: 18px; margin: -8px 0; }}
QSlider::handle:horizontal:focus {{ border: {focus_w}px solid {p.focus}; }}
QSplitter::handle {{ background: {p.border}; }}
QMenu {{ background-color: {p.surface}; color: {p.text}; border: 2px solid {p.border}; }}
QMenu::item:selected {{ background-color: {p.select_bg}; color: {p.select_fg}; }}
QStatusBar {{ background: {p.surface2}; color: {p.text}; border-top: 2px solid {p.border}; }}
"""
