"""A single dark theme stylesheet for the whole application.

Colours lean on FFXIV's parchment-gold accent against a slate background.
Keeping this in one place makes the look easy to tweak.
"""

# Palette
BG = "#12151c"          # window background
PANEL = "#1a1f29"       # cards / inputs
PANEL_HI = "#222835"    # hovered / selected
BORDER = "#2c3444"
TEXT = "#e6e8ec"
TEXT_DIM = "#96a0b5"
ACCENT = "#c8a45c"       # gold
ACCENT_HI = "#dcb96f"
ACCENT_DIM = "#8a7440"

STYLESHEET = f"""
* {{
    font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
    font-size: 13px;
    color: {TEXT};
}}

QMainWindow, QWidget#Root {{
    background: {BG};
}}

/* ---- inputs -------------------------------------------------------- */
QLineEdit, QComboBox, QSpinBox {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 10px;
    selection-background-color: {ACCENT_DIM};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
    border: 1px solid {ACCENT};
}}
QLineEdit#QueryEdit {{
    font-size: 15px;
    padding: 10px 14px;
}}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {PANEL};
    border: 1px solid {BORDER};
    selection-background-color: {ACCENT_DIM};
    outline: none;
}}

/* ---- buttons ------------------------------------------------------- */
QPushButton {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 8px 14px;
}}
QPushButton:hover {{ background: {PANEL_HI}; border-color: {ACCENT_DIM}; }}
QPushButton:pressed {{ background: {BORDER}; }}
QPushButton:disabled {{ color: {TEXT_DIM}; border-color: {BORDER}; }}

QPushButton#PrimaryButton {{
    background: {ACCENT};
    color: #201a08;
    font-weight: 600;
    border: 1px solid {ACCENT_HI};
}}
QPushButton#PrimaryButton:hover {{ background: {ACCENT_HI}; }}
QPushButton#PrimaryButton:disabled {{
    background: {PANEL}; color: {TEXT_DIM}; border-color: {BORDER};
}}

/* sheet quick-pick chips */
QPushButton#Chip {{
    padding: 4px 11px;
    border-radius: 12px;
    font-size: 12px;
    color: {TEXT_DIM};
}}
QPushButton#Chip:checked {{
    background: {ACCENT_DIM};
    color: #14100a;
    border-color: {ACCENT};
    font-weight: 600;
}}

/* ---- results list -------------------------------------------------- */
QListWidget {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 10px;
    outline: none;
    padding: 4px;
}}
QListWidget::item {{
    border-radius: 8px;
    margin: 2px;
}}
QListWidget::item:selected {{ background: {PANEL_HI}; }}
QListWidget::item:hover {{ background: {PANEL_HI}; }}

/* ---- detail tree --------------------------------------------------- */
QTreeWidget {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 10px;
    outline: none;
}}
QTreeWidget::item {{ padding: 3px 2px; }}
QHeaderView::section {{
    background: {PANEL_HI};
    border: none;
    border-bottom: 1px solid {BORDER};
    padding: 6px 8px;
    color: {TEXT_DIM};
    font-weight: 600;
}}

/* ---- misc ---------------------------------------------------------- */
QLabel#Title {{ font-size: 15px; font-weight: 700; }}
QLabel#Hint {{ color: {TEXT_DIM}; font-size: 12px; }}
QLabel#SectionLabel {{ color: {TEXT_DIM}; font-weight: 600; font-size: 11px; }}
QLabel#DetailName {{ font-size: 18px; font-weight: 700; }}
QLabel#DetailMeta {{ color: {ACCENT}; font-size: 12px; }}
QLabel#Placeholder {{ color: {TEXT_DIM}; font-size: 14px; }}

QSplitter::handle {{ background: transparent; }}
QStatusBar {{ background: {PANEL}; color: {TEXT_DIM}; }}
QStatusBar::item {{ border: none; }}

QProgressBar {{
    background: {PANEL};
    border: 1px solid {BORDER};
    border-radius: 6px;
    max-height: 6px;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 6px; }}

QScrollBar:vertical {{
    background: transparent; width: 10px; margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER}; border-radius: 5px; min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{ background: {ACCENT_DIM}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar:horizontal {{
    background: transparent; height: 10px; margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: {BORDER}; border-radius: 5px; min-width: 24px;
}}
"""
