"""Layout scaffolding shared by the three windows.

The windows follow the style mockups in ``docs/ui_mockup``: a fixed top
bar, then a three-column body made of a scrollable left rail, a flexible
centre column and a scrollable right rail.  These helpers build those
containers without imposing any widget type, so each window can decide
which cards go where.
"""

from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ofdm_txrx.app.gui.theme import BrandBanner

RAIL_WIDTH = 300
RIGHT_RAIL_WIDTH = 304
GAP = 9


def make_rail(cards, width: int = RAIL_WIDTH, stretch_last: bool = True,
              spacing: int = GAP, brand: bool = False) -> QWidget:
    """Return a fixed-width rail with vertically stacked, scrollable cards.

    ``stretch_last`` lets the final card (normally the log) absorb the
    remaining height; when the content is taller than the window the rail
    scrolls instead of clipping.  ``brand`` pins the company logo above
    the scroll area, matching the reference left rail.
    """
    rail = QWidget()
    rail.setFixedWidth(width)
    outer = QVBoxLayout(rail)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)
    if brand:
        outer.addWidget(BrandBanner())
        outer.addSpacing(spacing)

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    inner = QWidget()
    layout = QVBoxLayout(inner)
    layout.setContentsMargins(0, 0, 2, 0)
    layout.setSpacing(spacing)
    cards = list(cards)
    for index, card in enumerate(cards):
        stretch = 1 if (stretch_last and index == len(cards) - 1) else 0
        layout.addWidget(card, stretch)
    if not (stretch_last and cards):
        layout.addStretch(1)
    scroll.setWidget(inner)
    outer.addWidget(scroll)
    return rail


def make_column(widgets, spacing: int = GAP,
                stretch_last: bool = False,
                stretches=None) -> QWidget:
    """Return a vertical stack of widgets for a centre column."""
    column = QWidget()
    layout = QVBoxLayout(column)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    widgets = list(widgets)
    if stretches is not None and len(stretches) != len(widgets):
        raise ValueError("stretches must match the widget count")
    for index, widget in enumerate(widgets):
        if stretches is not None:
            stretch = int(stretches[index])
        else:
            stretch = 1 if (stretch_last and
                            index == len(widgets) - 1) else 0
        layout.addWidget(widget, stretch)
    return column


def make_split(widgets, stretches, spacing: int = GAP) -> QWidget:
    """Return a horizontal row with per-widget stretch factors."""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    for widget, stretch in zip(widgets, stretches):
        layout.addWidget(widget, stretch)
    return row


def make_shell(left: QWidget, center: QWidget, right: QWidget,
               spacing: int = GAP) -> QWidget:
    """Wrap the three columns in the outer body with mockup margins."""
    shell = QWidget()
    layout = QHBoxLayout(shell)
    layout.setContentsMargins(9, 9, 9, 9)
    layout.setSpacing(spacing)
    layout.addWidget(left, 0)
    layout.addWidget(center, 1)
    layout.addWidget(right, 0)
    return shell


def make_page(nav: QWidget, body: QWidget) -> QWidget:
    """Stack a top bar above the window body."""
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    layout.addWidget(nav, 0)
    layout.addWidget(body, 1)
    return page


__all__ = [
    "GAP", "RAIL_WIDTH", "RIGHT_RAIL_WIDTH", "make_column", "make_page",
    "make_rail", "make_shell", "make_split",
]
