"""Farbschemata (Hell, Dunkel, Hoher Kontrast) im Pixel-Look. Alle Text/Hintergrund-Paare sind auf WCAG-Kontrast geprueft."""
from __future__ import annotations

from dataclasses import dataclass

from .icons import ensure_icons


@dataclass(frozen=True)
class Palette:
    name: str
    bg: str          # Fenster
    surface: str     # Karten, Eingabefelder
    surface2: str    # abgesetzte Flaechen, Tabellenkopf
    text: str
    muted: str       # Nebentext
    border: str
    accent: str      # Hauptknopf (Aktion, Schleswig-Holstein-Rot)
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
    nav_bg: str = "#0b3d91"       # Navigation und Kopfzeile (Landesblau)
    nav_fg: str = "#ffffff"
    nav_sel_bg: str = "#ffffff"
    nav_sel_fg: str = "#0b3d91"
    nav_muted: str = "#d3dff5"


# Schleswig-Holstein: Blau-Weiss-Rot, etwas abgedunkelt. Blau = Orientierung, Rot = Aktion/Warnung, Weiss/Hellgrau = Flaechen.
LIGHT = Palette("light", bg="#eef2f8", surface="#ffffff", surface2="#dfe8f5", text="#101c33", muted="#46526b", border="#6b7fa3",
                accent="#a3141f", on_accent="#ffffff", link="#0b3d91", ok="#14603a", warn="#7a4b00", danger="#a3141f",
                on_danger="#ffffff", focus="#0a58d6", select_bg="#0b3d91", select_fg="#ffffff",
                banner_bg="#fff1c2", banner_fg="#3b2500")
DARK = Palette("dark", bg="#0e1626", surface="#16213a", surface2="#1f2d4d", text="#eaf0fb", muted="#b4c0d8", border="#7f95c0",
               accent="#c8333d", on_accent="#ffffff", link="#8fb4ff", ok="#7fe0a4", warn="#ffd27a", danger="#ff8f94",
               on_danger="#2a0508", focus="#8fb4ff", select_bg="#3b66c4", select_fg="#ffffff",
               banner_bg="#4a3a14", banner_fg="#ffeebb",
               nav_bg="#12306b", nav_fg="#ffffff", nav_sel_bg="#eaf0fb", nav_sel_fg="#12306b", nav_muted="#c6d4f2")
CONTRAST = Palette("contrast", bg="#000000", surface="#000000", surface2="#1a1a1a", text="#ffffff", muted="#ffffff", border="#ffff00",
                   accent="#ffff00", on_accent="#000000", link="#00ffff", ok="#00ff66", warn="#ffff00", danger="#ff6666",
                   on_danger="#000000", focus="#00ffff", select_bg="#ffff00", select_fg="#000000",
                   banner_bg="#ffff00", banner_fg="#000000",
                   nav_bg="#000000", nav_fg="#ffffff", nav_sel_bg="#ffff00", nav_sel_fg="#000000", nav_muted="#ffffff")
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
            ("banner", p.banner_fg, p.banner_bg),
            ("nav", p.nav_fg, p.nav_bg), ("nav-selected", p.nav_sel_fg, p.nav_sel_bg), ("nav-muted", p.nav_muted, p.nav_bg)]


def non_text_pairs(p: Palette) -> list[tuple[str, str, str]]:
    """Bedienelemente muessen sich mit >= 3:1 abheben (WCAG 1.4.11)."""
    return [("border/bg", p.border, p.bg), ("border/surface", p.border, p.surface), ("focus/bg", p.focus, p.bg),
            ("focus/surface", p.focus, p.surface)]


def build_qss(p: Palette, scale: float = 1.0, roomy: bool = False, thick_focus: bool = True) -> str:
    pad_v = int(round((9 if roomy else 6) * scale))
    pad_h = int(round((18 if roomy else 14) * scale))
    row = int(round((8 if roomy else 3) * scale))
    focus_w = 3 if thick_focus else 2
    hc = p.name == "contrast"
    rad = 0 if hc else 8                     # Hoher Kontrast bleibt eckig und klar
    bw = 2 if hc else 1                      # Rahmenstaerke
    ic = ensure_icons(p.select_fg, p.text)
    check = f"image: url('{ic['check']}');" if "check" in ic else ""
    dot = f"image: url('{ic['dot']}');" if "dot" in ic else ""
    up = f"image: url('{ic['up']}');" if "up" in ic else ""
    down = f"image: url('{ic['down']}');" if "down" in ic else ""
    return f"""
* {{ outline: none; }}
QWidget {{ background-color: {p.bg}; color: {p.text}; }}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}
QMainWindow, QDialog {{ background-color: {p.bg}; }}
QToolTip {{ background-color: {p.surface}; color: {p.text}; border: 2px solid {p.border}; padding: 6px; }}
QFrame#card {{ background-color: {p.surface}; border: {bw}px solid {p.border}; border-radius: {rad}px; }}
QGroupBox {{ background-color: {p.surface}; border: {bw}px solid {p.border}; border-radius: {rad + 2}px; margin-top: 1.6em; padding: 12px 10px 10px 10px; }}
QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 12px; padding: 2px 10px; background-color: {p.nav_bg}; color: {p.nav_fg};
  border-radius: {max(0, rad - 2)}px; font-weight: bold; }}
QGroupBox QWidget {{ background-color: transparent; }}
QGroupBox QLineEdit, QGroupBox QSpinBox, QGroupBox QDoubleSpinBox, QGroupBox QComboBox, QGroupBox QListWidget, QGroupBox QTreeWidget {{ background-color: {p.surface}; }}
QGroupBox QPushButton {{ background-color: {p.surface2}; }}
QGroupBox QPushButton#primary {{ background-color: {p.accent}; }}
QFrame#banner {{ background-color: {p.banner_bg}; border: {bw + 1}px solid {p.border}; border-radius: {rad}px; }}
QFrame#banner QLabel {{ color: {p.banner_fg}; background: transparent; }}
QFrame#header {{ background-color: {p.nav_bg}; border-bottom: {bw + 2}px solid {p.accent}; }}
QFrame#header QLabel {{ background: transparent; color: {p.nav_fg}; }}
QFrame#header QLabel#bubble {{ background-color: {p.surface}; color: {p.text}; border: {bw + 1}px solid {p.nav_fg}; }}
QFrame#header QLabel#muted {{ color: {p.nav_muted}; }}
QFrame#header QPushButton {{ background-color: {p.nav_sel_bg}; color: {p.nav_sel_fg}; border: {bw}px solid {p.nav_fg}; }}
QFrame#header QPushButton:hover {{ background-color: {p.surface2}; color: {p.text}; }}
QLabel#bubble {{ background-color: {p.surface}; color: {p.text}; border: {bw + 1}px solid {p.border}; border-radius: {rad + 4}px; padding: 6px 12px; }}
QLabel#muted {{ color: {p.muted}; }}
QLabel#h1 {{ font-size: {int(round(21 * scale))}px; font-weight: bold; }}
QLabel#h2 {{ font-weight: bold; font-size: {int(round(15 * scale))}px; color: {p.link}; }}
QLabel#h3 {{ font-weight: bold; }}
QLabel#ok {{ color: {p.ok}; font-weight: bold; }}
QLabel#warn {{ color: {p.warn}; font-weight: bold; }}
QLabel#danger {{ color: {p.danger}; font-weight: bold; }}
QPushButton {{ background-color: {p.surface}; color: {p.text}; border: {bw}px solid {p.border}; border-radius: {rad}px; padding: {pad_v}px {pad_h}px; min-height: 1.3em; }}
QPushButton:hover {{ background-color: {p.surface2}; border-color: {p.link}; }}
QPushButton:pressed {{ background-color: {p.select_bg}; color: {p.select_fg}; }}
QPushButton:disabled {{ color: {p.muted}; border-color: {p.surface2}; background-color: {p.surface2}; }}
QPushButton:focus, QToolButton:focus {{ border: {focus_w}px solid {p.focus}; }}
QPushButton#primary {{ background-color: {p.accent}; color: {p.on_accent}; border: {bw}px solid {p.accent}; font-weight: bold; }}
QPushButton#primary:hover {{ border-color: {p.text}; }}
QPushButton#primary:focus {{ border: {focus_w}px solid {p.focus}; }}
QPushButton#primary:disabled {{ background-color: {p.surface2}; color: {p.muted}; border-color: {p.surface2}; }}
QPushButton#danger {{ background-color: {p.danger}; color: {p.on_danger}; border: {bw}px solid {p.danger}; font-weight: bold; }}
QPushButton#danger:disabled {{ background-color: {p.surface2}; color: {p.muted}; }}
QToolButton {{ background-color: {p.surface}; color: {p.text}; border: {bw}px solid {p.border}; border-radius: {rad}px; padding: {max(2, pad_v - 2)}px; }}
QToolButton:hover {{ background-color: {p.surface2}; }}
QToolButton#info {{ border: none; background: transparent; color: {p.link}; font-weight: bold; padding: 0 4px; font-size: {int(round(16 * scale))}px; }}
QToolButton#info:hover {{ color: {p.accent}; }}
QToolButton#info:focus {{ border: {focus_w}px solid {p.focus}; border-radius: {rad}px; }}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background-color: {p.surface}; color: {p.text};
  border: {bw}px solid {p.border}; border-radius: {max(0, rad - 2)}px; padding: {max(3, pad_v - 1)}px 8px; selection-background-color: {p.select_bg}; selection-color: {p.select_fg}; }}
QSpinBox, QDoubleSpinBox {{ padding-right: 26px; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right; width: 24px; border-left: {bw}px solid {p.border}; border-top-right-radius: {max(0, rad - 2)}px; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; width: 24px; border-left: {bw}px solid {p.border}; border-bottom-right-radius: {max(0, rad - 2)}px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ {up} width: 12px; height: 12px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ {down} width: 12px; height: 12px; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border: {focus_w}px solid {p.focus}; }}
QComboBox QAbstractItemView {{ background-color: {p.surface}; color: {p.text}; selection-background-color: {p.select_bg}; selection-color: {p.select_fg}; border: {bw}px solid {p.border}; }}
QCheckBox, QRadioButton {{ spacing: 10px; padding: {row}px 2px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 18px; height: 18px; border: 2px solid {p.border}; background: {p.surface}; border-radius: {0 if hc else 5}px; }}
QRadioButton::indicator {{ border-radius: 10px; }}
QCheckBox::indicator:checked {{ background: {p.select_bg}; {check} border: 2px solid {p.select_bg}; }}
QRadioButton::indicator:checked {{ background: {p.select_bg}; {dot} border: 2px solid {p.select_bg}; }}
QCheckBox:focus, QRadioButton:focus {{ border: {focus_w}px solid {p.focus}; border-radius: {rad}px; }}
QListWidget, QTreeWidget, QTableView, QTableWidget, QListView, QTreeView {{ background-color: {p.surface}; alternate-background-color: {p.surface2};
  color: {p.text}; border: {bw}px solid {p.border}; border-radius: {rad}px; gridline-color: {p.surface2}; selection-background-color: {p.select_bg}; selection-color: {p.select_fg}; }}
QListWidget:focus, QTreeWidget:focus, QTableView:focus, QTableWidget:focus {{ border: {focus_w}px solid {p.focus}; }}
QListWidget::item {{ padding: {row + 6}px; }}
QListWidget::item:selected, QTreeWidget::item:selected, QTableView::item:selected {{ background-color: {p.select_bg}; color: {p.select_fg}; }}
QListWidget#nav {{ background-color: {p.nav_bg}; color: {p.nav_fg}; border: none; border-radius: 0px; padding-top: 8px; }}
QListWidget#nav::item {{ color: {p.nav_fg}; padding: {row + 7}px 12px; margin: 2px 8px; border-radius: {rad}px; }}
QListWidget#nav::item:hover {{ background-color: {p.select_bg}; color: {p.select_fg}; }}
QListWidget#nav::item:selected {{ background-color: {p.nav_sel_bg}; color: {p.nav_sel_fg}; font-weight: bold; border-left: 6px solid {p.accent}; }}
QListWidget#nav:focus {{ border: {focus_w}px solid {p.focus}; }}
QHeaderView::section {{ background-color: {p.nav_bg}; color: {p.nav_fg}; border: none; border-right: 1px solid {p.nav_fg}; padding: 6px 8px; font-weight: bold; }}
QTabWidget::pane {{ border: {bw}px solid {p.border}; border-radius: {rad}px; background: {p.bg}; top: -1px; }}
QTabBar::tab {{ background: {p.surface2}; color: {p.text}; border: {bw}px solid {p.border}; border-bottom: none; border-top-left-radius: {rad}px; border-top-right-radius: {rad}px;
  padding: {pad_v + 1}px {pad_h}px; margin-right: 3px; }}
QTabBar::tab:hover {{ background: {p.surface}; }}
QTabBar::tab:selected {{ background: {p.nav_bg}; color: {p.nav_fg}; font-weight: bold; border-bottom: 4px solid {p.accent}; }}
QTabBar::tab:focus {{ border: {focus_w}px solid {p.focus}; }}
QProgressBar {{ border: {bw}px solid {p.border}; background: {p.surface}; color: {p.text}; text-align: center; border-radius: {rad}px; min-height: 1.5em; }}
QProgressBar::chunk {{ background-color: {p.select_bg}; border-radius: {max(0, rad - 2)}px; }}
QScrollBar:vertical {{ background: {p.surface2}; width: 16px; border-radius: {rad}px; }}
QScrollBar:horizontal {{ background: {p.surface2}; height: 16px; border-radius: {rad}px; }}
QScrollBar::handle {{ background: {p.border}; min-height: 28px; min-width: 28px; border-radius: {rad}px; margin: 2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QSlider::groove:horizontal {{ height: 8px; background: {p.surface2}; border: {bw}px solid {p.border}; border-radius: 4px; }}
QSlider::handle:horizontal {{ background: {p.accent}; border: 2px solid {p.border}; width: 18px; margin: -8px 0; border-radius: 9px; }}
QSlider::handle:horizontal:focus {{ border: {focus_w}px solid {p.focus}; }}
QSplitter::handle {{ background: {p.border}; }}
QMenu {{ background-color: {p.surface}; color: {p.text}; border: {bw}px solid {p.border}; }}
QMenu::item:selected {{ background-color: {p.select_bg}; color: {p.select_fg}; }}
QStatusBar {{ background: {p.surface2}; color: {p.text}; border-top: {bw}px solid {p.border}; }}
"""
