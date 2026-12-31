"""Colours by role on Curator's widgets, given again when GIOVA changes between dark and light.

A stylesheet holds the colours of the moment it was written. `look` takes one with the roles of GIOVA's
theme in braces ("color: {subtle};", a brace of the stylesheet itself is doubled) and keeps it on the
widget; `repaint` writes it again for a page and everything on it.
"""
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from eeg.ui.theme import color, colours, plot_background, plot_foreground
from eeg.ui.widgets import NoScrollComboBox

from .icons import draw_again

#: a section's heading, as on GIOVA's Home
HEADING = "font-size: 11pt; font-weight: 600; color: {strong};"
#: a side panel's title, as in GIOVA's rail.py
TITLE = "color: {subtle}; font-weight: 600; letter-spacing: 0.5px;"
SUBTLE = "color: {subtle};"
#: a box for longer text, as GIOVA's fields are (its stylesheet leaves this widget plain)
TEXT_BOX = ("QPlainTextEdit {{ background: {input}; color: {text}; border: 1px solid {line}; border-radius: 6px; "
            "padding: 3px 5px; }} QPlainTextEdit:focus {{ border-color: {accent}; }}")
#: a button that opens a menu: the arrow is in its text, as GIOVA's chips have it
NO_ARROW = "::menu-indicator {{ image: none; width: 0; }}"
#: a state in words with a thin border in its colour
CHIP = "border-radius: 9px; padding: 1px 9px; background: transparent;"


class LongComboBox(NoScrollComboBox):
    """A choice whose text may be longer than its place: shortened with an ellipsis."""

    def paintEvent(self, _event):
        painter = QtWidgets.QStylePainter(self)
        option = QtWidgets.QStyleOptionComboBox()
        self.initStyleOption(option)
        room = self.style().subControlRect(QtWidgets.QStyle.ComplexControl.CC_ComboBox, option,
                                           QtWidgets.QStyle.SubControl.SC_ComboBoxEditField, self).width()
        option.currentText = self.fontMetrics().elidedText(option.currentText, QtCore.Qt.TextElideMode.ElideRight,
                                                           room - 4)
        painter.drawComplexControl(QtWidgets.QStyle.ComplexControl.CC_ComboBox, option)
        painter.drawControl(QtWidgets.QStyle.ControlElement.CE_ComboBoxLabel, option)


def look(widget, style):
    widget.setProperty("curator_look", style)
    widget.setStyleSheet(style.format_map(colours()))
    return widget


def repaint(root):
    """Every look and icon on `root` in the theme as it is now."""
    for widget in [root] + root.findChildren(QtWidgets.QWidget):
        style = widget.property("curator_look")
        if style:
            widget.setStyleSheet(style.format_map(colours()))
        if isinstance(widget, QtWidgets.QAbstractButton):
            draw_again(widget)


def repaint_plot(plot):
    """A pyqtgraph plot's ground and axes in the theme as it is now (its curves are drawn again by the caller)."""
    plot.setBackground(plot_background())
    for name in ("left", "bottom"):
        axis = plot.getAxis(name)
        axis.setPen(plot_foreground())
        axis.setTextPen(plot_foreground())


def subtle(text="", wrap=True):
    """A quiet line of plain text."""
    label = QtWidgets.QLabel(text)
    label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    return look(label, SUBTLE)


def paint_hint(view, text):
    """`text` in the middle of an empty list or table (called from its paintEvent)."""
    painter = QtGui.QPainter(view.viewport())
    painter.setPen(QtGui.QColor(color("dim")))
    painter.drawText(QtCore.QRectF(view.viewport().rect()).adjusted(16, 8, -16, -8),
                     int(QtCore.Qt.AlignmentFlag.AlignCenter) | int(QtCore.Qt.TextFlag.TextWordWrap), text)
    painter.end()
