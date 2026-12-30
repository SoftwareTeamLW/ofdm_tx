"""Dark application theme and small building blocks shared by the windows.

The palette mirrors the HTML style mockups in ``docs/ui_mockup``: a slate
background, three panel shades, low-saturation status colours and compact
11-12 px typography.  Everything here is plain PyQt5/pyqtgraph; no web
engine or HTML is involved in the application itself.
"""

from __future__ import annotations

import html
import time
from collections import deque
from pathlib import Path
from typing import Optional

import numpy as np
from PyQt5.QtCore import QDir, QPoint, QSize, QStandardPaths, Qt
from PyQt5.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
)
from PyQt5.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ofdm_txrx.app.gui import i18n

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
BG = "#273137"
BG_DEEP = "#1f282d"
PANEL = "#354249"
PANEL_2 = "#404f56"
PANEL_3 = "#4b5a61"
BORDER = "#65747b"
GRID = "#435158"
PLOT_BG = "#222b30"
TEXT = "#f0f3f4"
TEXT_2 = "#c8d0d3"
MUTED = "#9ba8ad"
OK = "#77a58d"
WARN = "#d0b06b"
ERR = "#c97873"
ACTIVE = "#8fa5af"
START = "#486157"
START_BORDER = "#6f9483"
STOP_BORDER = "#87979e"
CH1 = "#e1c56f"
CH2 = "#80b7bd"
CH3 = "#ad91b8"
CH4 = "#83aa8e"

UI_FONT = '"Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Micro Hei", sans-serif'
MONO_FONT = '"DejaVu Sans Mono", "Noto Sans Mono CJK SC", "Noto Sans Mono", monospace'

# Keep the WM title bar blank without the desktop falling back to the
# process name ("app.py" when launched as ``python3 app.py``).  A
# non-breaking space is a non-empty title that renders as nothing.
BLANK_TITLE = " "

_ASSET_DIR: Optional[Path] = None


def _asset(name: str) -> str:
    """Return an absolute QSS-friendly path to a generated icon."""
    assert _ASSET_DIR is not None
    return (Path(_ASSET_DIR) / name).as_posix()


def _ensure_assets() -> None:
    """Draw the few icons QSS needs (check mark, combo arrow)."""
    global _ASSET_DIR
    if _ASSET_DIR is not None:
        return
    base = QStandardPaths.writableLocation(
        QStandardPaths.CacheLocation)
    directory = Path(base or QDir.tempPath()) / "ofdm_txrx_ui"
    directory.mkdir(parents=True, exist_ok=True)
    _ASSET_DIR = directory

    check = QImage(13, 13, QImage.Format_ARGB32)
    check.fill(Qt.transparent)
    painter = QPainter(check)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setPen(QPen(QColor(BG_DEEP), 2.0, Qt.SolidLine, Qt.RoundCap,
                        Qt.RoundJoin))
    painter.drawPolyline(
        *[QPoint(x, y) for x, y in ((3, 7), (5, 9), (10, 4))])
    painter.end()
    check.save(str(directory / "check.png"))

    for name, points in (
        ("arrow.png", ((0, 0), (8, 0), (4, 5))),
        ("arrow_up.png", ((0, 5), (8, 5), (4, 0))),
    ):
        arrow = QImage(8, 5, QImage.Format_ARGB32)
        arrow.fill(Qt.transparent)
        painter = QPainter(arrow)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(MUTED))
        painter.drawPolygon(*[QPoint(x, y) for x, y in points])
        painter.end()
        arrow.save(str(directory / name))


def stylesheet() -> str:
    _ensure_assets()
    return f"""
* {{ outline: 0; }}
QWidget {{
    background: transparent; color: {TEXT};
    font-family: {UI_FONT}; font-size: 12px;
}}
QMainWindow, QDialog {{ background: {BG}; }}
QScrollArea {{ border: 0; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}

QFrame#card {{
    background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px;
}}
QFrame#cardHeader {{
    background: {PANEL_3}; border: 0; border-bottom: 1px solid {BORDER};
    border-top-left-radius: 7px; border-top-right-radius: 7px;
}}
QLabel#cardTitle {{ color: {TEXT_2}; font-weight: 600; font-size: 12px; }}
QLabel#cardIcon {{ color: {ACTIVE}; font-size: 13px; }}
QLabel[role="note"] {{ color: {MUTED}; font-size: 11px; }}
QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel[role="caption"] {{ color: {MUTED}; font-size: 10px; }}
QLabel[role="value"] {{ color: {TEXT}; font-size: 12px; }}
QLabel[role="valueSmall"] {{ color: {TEXT_2}; font-size: 11px; }}
QLabel[role="mono"] {{ font-family: {MONO_FONT}; }}
QLabel[role="ok"] {{ color: {OK}; }}
QLabel[role="warn"] {{ color: {WARN}; }}
QLabel[role="err"] {{ color: {ERR}; }}

QFrame#statItem {{
    background: {PANEL_2}; border: 1px solid {BORDER}; border-radius: 4px;
}}
QLabel#statLabel {{ color: {MUTED}; font-size: 10px; }}
QLabel#statValue {{
    color: {TEXT}; font-size: 12px; font-weight: 600;
    font-family: {MONO_FONT};
}}
QLabel#bigValue {{
    color: {TEXT}; font-size: 15px; font-weight: 600;
    font-family: {MONO_FONT};
}}
QLabel#chip {{
    background: {PANEL_2}; border: 1px solid {BORDER}; border-radius: 9px;
    color: {TEXT_2}; font-size: 10px; padding: 1px 7px;
}}
QLabel[badge="ok"] {{
    color: #b7d2c3; border: 1px solid {START_BORDER};
    background: #3c4b45; border-radius: 9px; padding: 1px 7px;
    font-size: 10px;
}}
QLabel[badge="warn"] {{
    color: #e2cf9b; border: 1px solid #9d8351;
    background: #4a4334; border-radius: 9px; padding: 1px 7px;
    font-size: 10px;
}}
QLabel[badge="err"] {{
    color: #e3aba6; border: 1px solid #9a5f5a;
    background: #4a3738; border-radius: 9px; padding: 1px 7px;
    font-size: 10px;
}}
QLabel[badge="muted"] {{
    color: {MUTED}; border: 1px solid {BORDER};
    background: {PANEL_2}; border-radius: 9px; padding: 1px 7px;
    font-size: 10px;
}}
QLabel[badge="active"] {{
    color: #cfdce1; border: 1px solid {ACTIVE};
    background: #42525a; border-radius: 9px; padding: 1px 7px;
    font-size: 10px;
}}

QFrame#topNav {{ background: {PANEL_3}; border-bottom: 1px solid {BORDER}; }}
QLabel#brandMark {{
    color: {ACTIVE}; border: 1.5px solid {ACTIVE}; border-radius: 5px;
    padding: 0 4px; font-size: 13px; font-weight: 600;
}}
QLabel#brandTitle {{ font-size: 13px; font-weight: 600; color: {TEXT}; }}
QLabel#brandSub {{ color: {MUTED}; font-size: 11px; }}
QFrame#navPill {{
    background: {PANEL_2}; border: 1px solid {BORDER}; border-radius: 10px;
}}
QLabel#pillText {{ color: {MUTED}; font-size: 10px; }}
QLabel#pillValue {{ color: {TEXT}; font-size: 10px; font-weight: 600; }}
QLabel#dot {{ background: {MUTED}; border-radius: 4px; }}
QLabel#dot[state="ok"] {{ background: {OK}; }}
QLabel#dot[state="warn"] {{ background: {WARN}; }}
QLabel#dot[state="err"] {{ background: {ERR}; }}
QLabel#dot[state="run"] {{ background: {OK}; }}
QFrame#langToggle {{ background: transparent; border: 0; }}
QPushButton#langToggle {{
    min-height: 18px; max-height: 18px; padding: 0 7px;
    background: transparent; border: 1px solid transparent;
    border-radius: 9px; color: {MUTED}; font-size: 10px;
}}
QPushButton#langToggle:hover {{ color: {TEXT}; }}
QPushButton#langToggle:checked {{
    background: {PANEL_2}; border-color: {ACTIVE}; color: {TEXT};
    font-weight: 600;
}}

QPushButton {{
    background: {PANEL_2}; border: 1px solid {BORDER}; border-radius: 4px;
    color: {TEXT}; padding: 4px 10px; min-height: 20px; font-size: 12px;
}}
QPushButton:hover {{ background: {PANEL_3}; }}
QPushButton:pressed {{ background: {BG_DEEP}; }}
QPushButton:disabled {{ color: {MUTED}; border-color: {GRID}; }}
QPushButton[variant="primary"] {{
    background: {PANEL_3}; border-color: {ACTIVE}; color: {TEXT};
    font-weight: 600;
}}
QPushButton[variant="start"] {{
    background: {START}; border-color: {START_BORDER}; color: #e8f2ec;
}}
QPushButton[variant="start"]:disabled {{
    background: #3a4842; border-color: {GRID}; color: {MUTED};
}}
QPushButton[variant="stop"] {{
    background: {PANEL_2}; border-color: {ERR}; color: #e3aba6;
}}
QPushButton[variant="stop"]:disabled {{
    color: {MUTED}; border-color: {GRID};
}}
QPushButton[variant="info"] {{
    background: {PANEL_2}; border-color: {BORDER}; color: {TEXT_2};
}}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {PANEL_2}; border: 1px solid {BORDER}; border-radius: 4px;
    color: {TEXT}; padding: 2px 6px; min-height: 20px; font-size: 12px;
    selection-background-color: {ACTIVE}; selection-color: {BG_DEEP};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border-color: {ACTIVE};
}}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled,
QComboBox:disabled {{
    color: {MUTED}; background: #39464c; border-color: {GRID};
}}
QComboBox::drop-down {{
    width: 16px; border-left: 1px solid {BORDER}; background: {PANEL_3};
    border-top-right-radius: 4px; border-bottom-right-radius: 4px;
}}
QComboBox::down-arrow {{
    image: url({_asset("arrow.png")}); width: 8px; height: 5px;
}}
QComboBox QAbstractItemView {{
    background: {PANEL}; color: {TEXT}; border: 1px solid {BORDER};
    selection-background-color: {PANEL_3};
}}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {{
    width: 14px; background: {PANEL_3}; border-left: 1px solid {BORDER};
}}
QSpinBox::up-button {{ border-top-right-radius: 4px; }}
QSpinBox::down-button {{ border-bottom-right-radius: 4px; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{
    image: url({_asset("arrow_up.png")}); width: 6px; height: 4px;
}}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{
    image: url({_asset("arrow.png")}); width: 6px; height: 4px;
}}

QCheckBox {{ color: {TEXT_2}; spacing: 6px; font-size: 12px; }}
QCheckBox:disabled {{ color: {MUTED}; }}
QCheckBox::indicator {{
    width: 13px; height: 13px; border: 1px solid {BORDER};
    border-radius: 3px; background: {PANEL_2};
}}
QCheckBox::indicator:checked {{
    background: {ACTIVE}; border-color: {ACTIVE};
    image: url({_asset("check.png")});
}}
QCheckBox::indicator:disabled {{ border-color: {GRID}; background: #39464c; }}

QTableWidget {{
    background: #2e3a40; alternate-background-color: {PANEL};
    gridline-color: {GRID}; border: 1px solid {BORDER}; border-radius: 4px;
    color: {TEXT_2}; selection-background-color: {PANEL_3};
    selection-color: {TEXT}; font-size: 11px;
}}
QTableWidget::item {{ padding: 1px 4px; }}
QHeaderView::section {{
    background: {PANEL_3}; color: {TEXT_2}; border: 0;
    border-right: 1px solid {BORDER}; border-bottom: 1px solid {BORDER};
    padding: 3px 5px; font-size: 10px;
}}
QTableCornerButton::section {{
    background: {PANEL_3}; border: 0;
    border-bottom: 1px solid {BORDER};
}}
QProgressBar {{
    background: {BG_DEEP}; border: 1px solid {BORDER}; border-radius: 4px;
    min-height: 8px; max-height: 8px; color: transparent;
}}
QProgressBar::chunk {{ background: {OK}; border-radius: 3px; }}

QTextEdit#logView {{
    background: {PLOT_BG}; border: 1px solid {GRID}; border-radius: 4px;
    color: {TEXT_2}; font-family: {MONO_FONT}; font-size: 10px;
    padding: 3px;
}}

QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{
    background: {PANEL_3}; border-radius: 3px; min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{ background: {BORDER}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0; background: transparent;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle:horizontal {{
    background: {PANEL_3}; border-radius: 3px; min-width: 24px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0; background: transparent;
}}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
}}

QSplitter::handle {{ background: transparent; }}
QToolTip {{
    background: {PANEL_3}; color: {TEXT}; border: 1px solid {BORDER};
    padding: 4px;
}}
"""


def configure_pyqtgraph() -> None:
    import pyqtgraph as pg

    pg.setConfigOptions(
        background=PLOT_BG, foreground=MUTED, antialias=False)
    pg.setConfigOption("imageAxisOrder", "row-major")


def apply_theme(app: Optional[QApplication] = None) -> None:
    """Install the Fusion style, palette and stylesheet once."""
    app = app or QApplication.instance()
    if app is None or getattr(app, "_ofdm_theme_applied", False):
        return
    configure_pyqtgraph()
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(BG))
    palette.setColor(QPalette.WindowText, QColor(TEXT))
    palette.setColor(QPalette.Base, QColor(PANEL_2))
    palette.setColor(QPalette.AlternateBase, QColor(PANEL))
    palette.setColor(QPalette.Text, QColor(TEXT))
    palette.setColor(QPalette.Button, QColor(PANEL_2))
    palette.setColor(QPalette.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.Highlight, QColor(ACTIVE))
    palette.setColor(QPalette.HighlightedText, QColor(BG_DEEP))
    palette.setColor(QPalette.ToolTipBase, QColor(PANEL_3))
    palette.setColor(QPalette.ToolTipText, QColor(TEXT))
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor(MUTED))
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(MUTED))
    app.setPalette(palette)
    app.setStyleSheet(stylesheet())
    app._ofdm_theme_applied = True


# ---------------------------------------------------------------------------
# Reusable widgets
# ---------------------------------------------------------------------------
def divider() -> QFrame:
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background: {BORDER}; border: 0;")
    return line


def hline_layout(widget: QWidget, spacing: int = 7) -> QHBoxLayout:
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    return layout


class Badge(QLabel):
    """Small rounded state label (``ok`` / ``warn`` / ``err`` / ``muted``)."""

    def __init__(self, text: str = "", kind: str = "muted",
                 parent=None) -> None:
        super().__init__(text, parent)
        self.setProperty("badge", kind)
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)

    def set_state(self, text: str, kind: str) -> None:
        self.setText(text)
        if self.property("badge") != kind:
            self.setProperty("badge", kind)
            _repolish(self)


class StatItem(QFrame):
    """Bordered label/value cell used in readout strips and metric grids."""

    def __init__(self, label: str = "", value: str = "—",
                 parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("statItem")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 3, 6, 4)
        layout.setSpacing(1)
        self.label = QLabel(label)
        self.label.setObjectName("statLabel")
        i18n.bind(self.label, label)
        self.value = QLabel(value)
        self.value.setObjectName("statValue")
        self.value.setWordWrap(True)
        # Long readback strings must not widen (and clip) a fixed rail.
        self.value.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.value.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.label)
        layout.addWidget(self.value)

    def set_value(self, text: str, color: str = "",
                  small: bool = False) -> None:
        self.value.setText(text)
        self.value.setObjectName("statValue")
        if small:
            self.value.setStyleSheet(f"font-size: 10px; color: {TEXT_2};")
        elif color:
            self.value.setStyleSheet(f"color: {color};")
        else:
            self.value.setStyleSheet("")
        self.value.setToolTip(text)


class StatStrip(QFrame):
    """Horizontal row of :class:`StatItem` cells."""

    def __init__(self, labels=(), parent=None) -> None:
        super().__init__(parent)
        self.items: dict[str, StatItem] = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self._layout = layout
        for label in labels:
            self.add(label)
        layout.addStretch(1)

    def add(self, label: str, key: Optional[str] = None) -> StatItem:
        item = StatItem(label)
        self.items[key or label] = item
        self._layout.addWidget(item, 1)
        return item

    def set(self, key: str, text: str, color: str = "") -> None:
        item = self.items.get(key)
        if item is not None:
            item.set_value(text, color)


class Field(QWidget):
    """A caption above a control, matching the mockup parameter grid."""

    def __init__(self, label: str, widget: QWidget, parent=None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.label = QLabel(label)
        self.label.setProperty("role", "caption")
        self.label.setWordWrap(True)
        i18n.bind(self.label, label)
        self.control = widget
        layout.addWidget(self.label)
        layout.addWidget(widget)


class KVLine(QWidget):
    """Compact ``key: value`` row with a selectable value label."""

    def __init__(self, key: str = "", value: str = "", parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.key_label = QLabel(key)
        self.key_label.setProperty("role", "caption")
        self.key_label.setFixedWidth(54)
        i18n.bind(self.key_label, key)
        self.value_label = QLabel(value)
        self.value_label.setProperty("role", "valueSmall")
        self.value_label.setWordWrap(True)
        self.value_label.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.value_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse)
        layout.addWidget(self.key_label, 0, Qt.AlignTop)
        layout.addWidget(self.value_label, 1)

    def set_value(self, text: str, color: str = "") -> None:
        self.value_label.setText(text)
        self.value_label.setStyleSheet(f"color: {color};" if color else "")


class ElidedLabel(QLabel):
    """Text label that elides instead of widening a fixed-width rail.

    ``text()`` still returns the full string so state checks and tooltips
    keep working; only the painted text is shortened.
    """

    def setText(self, text: str) -> None:  # noqa: N802 (Qt API)
        super().setText(text)
        self.setToolTip(text)

    def minimumSizeHint(self):  # noqa: N802 (Qt API)
        return QSize(16, super().minimumSizeHint().height())

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        metrics = painter.fontMetrics()
        rect = self.contentsRect()
        text = metrics.elidedText(
            self.text(), Qt.ElideRight, rect.width())
        painter.drawText(rect, int(self.alignment()) | Qt.TextSingleLine,
                         text)


class Card(QFrame):
    """Panel with the shared header/body structure."""

    def __init__(self, title: str = "", icon: str = "", note: str = "",
                 parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.header = QFrame()
        self.header.setObjectName("cardHeader")
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(9, 5, 9, 5)
        header_layout.setSpacing(6)

        self.title_label = QLabel()
        self.title_label.setObjectName("cardTitle")
        self._title_key: Optional[str] = None
        self._title_icon = icon
        self.set_title(title, icon)
        if title:
            # Static header text: follow language switches.  A later
            # ``set_title`` turns it into runtime text and unbinds it.
            self._title_key = title
            i18n.bind_method(self.title_label, self._apply_title_text)
        header_layout.addWidget(self.title_label)
        header_layout.addStretch(1)

        self.header_right = QHBoxLayout()
        self.header_right.setContentsMargins(0, 0, 0, 0)
        self.header_right.setSpacing(6)
        self.note_label = ElidedLabel(note)
        self.note_label.setText(note)
        self.note_label.setProperty("role", "note")
        self.note_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.note_label.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Preferred)
        self._note_key: Optional[str] = None
        if note:
            self._note_key = note
            i18n.bind(self.note_label, note)
        self.header_right.addWidget(self.note_label)
        header_layout.addLayout(self.header_right)

        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(9, 8, 9, 9)
        self.body_layout.setSpacing(7)

        outer.addWidget(self.header)
        outer.addWidget(self.body, 1)

    def _apply_title_text(self) -> None:
        if self._title_key is None:
            return
        self._render_title(i18n.tr(self._title_key), self._title_icon)

    def _render_title(self, title: str, icon: str) -> None:
        text = f"{icon}  {title}" if icon else title
        self.title_label.setText(text)
        self.title_label.setToolTip(title if icon else "")

    def set_title(self, title: str, icon: str = "") -> None:
        # Runtime title (e.g. 运行控制 / 接收控制): stop following the
        # constructor key; the window re-renders it after a language switch.
        i18n.unbind(self.title_label)
        self._title_key = None
        self._title_icon = icon
        self._render_title(title, icon)

    def set_note(self, text: str) -> None:
        i18n.unbind(self.note_label)
        self._note_key = None
        self.note_label.setText(text)

    def add_header_widget(self, widget: QWidget) -> None:
        self.header_right.addWidget(widget)

    def set_header_badge(self, badge: Badge) -> None:
        self.header_right.addWidget(badge)


_BRAND_LOGO = (
    Path(__file__).resolve().parent / "assets" / "luo-wave-logo-white.png")


class BrandBanner(QFrame):
    """Company wordmark above the left rail (reference layout).

    The reference UI keeps the logo outside the scrollable task column so
    it stays visible while the rail scrolls; ``make_rail(brand=True)``
    places it accordingly.
    """

    def __init__(self, height: int = 40, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("railBrand")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(0)

        self.logo_label = QLabel()
        self.logo_label.setAlignment(Qt.AlignCenter)
        pixmap = QPixmap(str(_BRAND_LOGO))
        if pixmap.isNull():
            self.logo_label.setText("LUO WAVE")
            self.logo_label.setStyleSheet(
                f"color: {TEXT_2}; font-size: 16px; font-weight: 600;")
        else:
            self.logo_label.setPixmap(pixmap.scaledToHeight(
                height, Qt.SmoothTransformation))
        i18n.bind_tooltip(self.logo_label, "LUO WAVE 珞光电子")
        layout.addStretch(1)
        layout.addWidget(self.logo_label)
        layout.addStretch(1)


class LanguageToggle(QFrame):
    """Top-right 中文 / EN switch; both labels stay in their own language."""

    _CHOICES = (("zh", "中文"), ("en", "EN"))

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("langToggle")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self._buttons: dict[str, QPushButton] = {}
        for code, label in self._CHOICES:
            button = QPushButton(label)
            button.setObjectName("langToggle")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(
                lambda _checked=False, code=code: i18n.set_language(code))
            layout.addWidget(button)
            self._buttons[code] = button
        i18n.changed.connect(self._sync)
        self._sync()

    def _sync(self, _lang: str = "") -> None:
        for code, button in self._buttons.items():
            checked = code == i18n.language()
            if button.isChecked() != checked:
                button.setChecked(checked)
            _repolish(button)


class NavBar(QFrame):
    """Fixed-height top bar with brand and status pills."""

    def __init__(self, title: str, subtitle: str = "", mark: str = "≋",
                 parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("topNav")
        self.setFixedHeight(40)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(11, 0, 11, 0)
        layout.setSpacing(9)

        self.mark_label = QLabel(mark)
        self.mark_label.setObjectName("brandMark")
        self.mark_label.setAlignment(Qt.AlignCenter)
        self.mark_label.setFixedHeight(20)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("brandTitle")
        i18n.bind(self.title_label, title)
        self.subtitle_label = QLabel(i18n.tr(subtitle))
        self.subtitle_label.setObjectName("brandSub")

        layout.addWidget(self.mark_label)
        layout.addWidget(self.title_label)
        layout.addWidget(self.subtitle_label)
        layout.addStretch(1)

        self.pills_layout = QHBoxLayout()
        self.pills_layout.setContentsMargins(0, 0, 0, 0)
        self.pills_layout.setSpacing(8)
        layout.addLayout(self.pills_layout)
        self.pills: dict[str, NavPill] = {}

    def add_pill(self, label: str, value: str = "", state: str = "",
                 key: Optional[str] = None) -> "NavPill":
        if self.pills_layout.count():
            sep = QLabel("|")
            sep.setStyleSheet(f"color: {GRID};")
            self.pills_layout.addWidget(sep)
        pill = NavPill(label, value, state)
        self.pills_layout.addWidget(pill)
        self.pills[key or label] = pill
        return pill

    def add_widget(self, widget: QWidget) -> None:
        self.pills_layout.addWidget(widget)

    def set_subtitle(self, text: str) -> None:
        # Mode-dependent text; windows re-render it after a language switch.
        i18n.unbind(self.subtitle_label)
        self.subtitle_label.setText(text)

    def add_language_toggle(self) -> "LanguageToggle":
        toggle = getattr(self, "_language_toggle", None)
        if toggle is None:
            toggle = LanguageToggle(self)
            self._language_toggle = toggle
            self.pills_layout.addWidget(toggle)
        return toggle


class NavPill(QFrame):
    def __init__(self, label: str, value: str = "", state: str = "",
                 parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("navPill")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(7, 2, 8, 2)
        layout.setSpacing(4)
        self.dot = QLabel()
        self.dot.setObjectName("dot")
        self.dot.setFixedSize(8, 8)
        self.dot.setProperty("state", state)
        self.dot.setVisible(bool(state))
        self.text_label = QLabel(label)
        self.text_label.setObjectName("pillText")
        i18n.bind(self.text_label, label)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("pillValue")
        layout.addWidget(self.dot)
        layout.addWidget(self.text_label)
        layout.addWidget(self.value_label)

    def set_label(self, text: str) -> None:
        i18n.unbind(self.text_label)
        self.text_label.setText(text)

    def set_value(self, value: str, state: Optional[str] = None) -> None:
        self.value_label.setText(value)
        if state is not None:
            self.dot.setVisible(bool(state))
            if self.dot.property("state") != state:
                self.dot.setProperty("state", state)
                _repolish(self.dot)


class LogCard(Card):
    """Rolling in-window event log (newest first, last 50 lines kept)."""

    _COLORS = {
        "info": MUTED,
        "ok": OK,
        "warn": WARN,
        "err": ERR,
        "tag": ACTIVE,
    }

    def __init__(self, title: str = "运行日志", icon: str = "≡",
                 limit: int = 50, parent=None) -> None:
        super().__init__(title, icon, "最新在上 · 保留 50 行", parent)
        self.limit = int(limit)
        self._lines: deque[tuple[str, str, str]] = deque(maxlen=self.limit)
        self.view = QTextEdit()
        self.view.setObjectName("logView")
        self.view.setReadOnly(True)
        self.view.setFrameShape(QFrame.NoFrame)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.view.setLineWrapMode(QTextEdit.WidgetWidth)
        self.body_layout.addWidget(self.view, 1)

    def append(self, text: str, level: str = "info",
               tag: str = "") -> None:
        stamp = time.strftime("%H:%M:%S")
        self._lines.appendleft((stamp, level, f"{tag} {text}".strip()))
        rows = []
        for stamp_i, level_i, text_i in self._lines:
            color = self._COLORS.get(level_i, MUTED)
            tag_text = ""
            body = text_i
            if body.startswith("[") and "]" in body:
                tag_text, body = body.split("]", 1)
                tag_text += "]"
            rows.append(
                f'<div style="white-space:pre-wrap;">'
                f'<span style="color:{MUTED}">{stamp_i}</span> '
                f'<span style="color:{ACTIVE}">{html.escape(tag_text)}</span>'
                f'<span style="color:{color}">'
                f'{html.escape(body)}</span></div>')
        self.view.setHtml("".join(rows))


class InfoCard(Card):
    """Read-only parameter card made of :class:`KVLine` rows."""

    def __init__(self, title: str, icon: str = "", note: str = "",
                 parent=None) -> None:
        super().__init__(title, icon, note, parent)
        self.rows: dict[str, KVLine] = {}

    def add_row(self, key: str, value: str = "") -> KVLine:
        row = KVLine(key, value)
        self.rows[key] = row
        self.body_layout.addWidget(row)
        return row

    def add_hint(self, text: str, kind: str = "muted") -> QLabel:
        label = QLabel(text)
        label.setProperty("role", kind)
        label.setWordWrap(True)
        i18n.bind(label, text)
        self.body_layout.addWidget(label)
        return label


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


# ---------------------------------------------------------------------------
# pyqtgraph helpers
# ---------------------------------------------------------------------------
def style_plot(plot, left: str = "", bottom: str = "",
               hide_x: bool = False, hide_y: bool = False,
               grid_alpha: float = 0.18, title: str = "") -> None:
    """Apply the dark palette to a ``PlotItem``."""
    import pyqtgraph as pg

    plot.setMenuEnabled(False)
    plot.hideButtons()
    plot.showGrid(x=True, y=True, alpha=grid_alpha)
    if title:
        plot.setTitle(title, color=MUTED, size="9pt")
    for name in ("left", "bottom"):
        axis = plot.getAxis(name)
        axis.setPen(pg.mkPen(BORDER))
        axis.setTextPen(pg.mkPen(MUTED))
        try:
            axis.setTickFont(QFont("DejaVu Sans Mono", 7))
        except Exception:
            pass
    if left:
        plot.setLabel("left", left, color=MUTED)
        plot.getAxis("left").label.setFont(QFont("Noto Sans CJK SC", 7))
    if bottom:
        plot.setLabel("bottom", bottom, color=MUTED)
        plot.getAxis("bottom").label.setFont(QFont("Noto Sans CJK SC", 7))
    if hide_x:
        plot.getAxis("bottom").setStyle(showValues=False)
    if hide_y:
        plot.getAxis("left").setStyle(showValues=False)


def style_plot_widget(widget) -> None:
    widget.setBackground(PLOT_BG)
    widget.setFrameShape(QFrame.NoFrame)


def waterfall_lut(n: int = 256) -> np.ndarray:
    """Slate → teal → gold colormap matching the style mockup."""
    stops = (
        (0.00, (31, 40, 45)),
        (0.22, (39, 49, 55)),
        (0.38, (53, 66, 73)),
        (0.52, (72, 97, 87)),
        (0.66, (111, 148, 131)),
        (0.80, (128, 183, 189)),
        (0.90, (208, 176, 107)),
        (1.00, (225, 197, 111)),
    )
    xs = np.linspace(0.0, 1.0, len(stops))
    grid = np.linspace(0.0, 1.0, n)
    lut = np.zeros((n, 4), dtype=np.uint8)
    for channel in range(3):
        values = [stop[1][channel] for stop in stops]
        lut[:, channel] = np.interp(grid, xs, values).astype(np.uint8)
    lut[:, 3] = 255
    return lut


__all__ = [
    "Badge", "Card", "Field", "InfoCard", "KVLine", "LogCard",
    "NavBar", "NavPill", "StatItem", "StatStrip", "apply_theme",
    "configure_pyqtgraph", "divider", "style_plot", "style_plot_widget",
    "waterfall_lut", "BG", "BG_DEEP", "PANEL", "PANEL_2", "PANEL_3",
    "BORDER", "GRID", "PLOT_BG", "TEXT", "TEXT_2", "MUTED", "OK", "WARN",
    "ERR", "ACTIVE", "CH1", "CH2", "CH3", "CH4", "MONO_FONT",
]
