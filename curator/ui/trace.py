"""GIOVA's working animation: the run trace of eeg/ui/workbench/sheets.py, copied unchanged. It stays a copy
because importing it from there loads the whole Workbench.

Two mirrored waves, fullest in the middle and fading to the line at both ends, travelling in the accent
colour while something runs; a faint flat line that keeps its place when nothing does.
"""
import math

from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from eeg.ui.theme import color


class SignalTrace(QtWidgets.QWidget):
    """A run in progress, drawn as GIOVA's agreed trace (the 30 October 2026 draft the user picked): two mirrored
    waves along the strip, fullest in the middle and fading to the line at both ends, travelling steadily in the
    accent colour. Each wave is two rectified rhythms added, as a band-passed signal looks. Not a progress bar:
    how far the run is, and how it ended, are said in words beside it. Idle, a faint flat line that keeps its
    place; animated only while running, so an idle window costs nothing.
    """

    FRAME_MS = 16
    #: phase per frame of the two rhythms (radians at 60 frames a second): 90 % of the draft's 0.12 and 0.20,
    #: the pace the user picked
    STEPS = (0.108, 0.18)
    #: the rhythms' spatial frequencies (radians per pixel) and heights (pixels, for a 26 px strip), as drafted
    WAVES = ((0.09, 6.0), (0.23, 3.0))
    #: one point every this many pixels: smooth at the waves' width, cheap at 60 frames a second
    STRIDE = 2

    def __init__(self, parent=None, height=26):
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setMinimumWidth(160)
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        self.phases = [0.0, 0.0]
        self.fraction = 0.0
        self.state = None           # None idle, "run", "done", "stopped", "error"
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(self.FRAME_MS)
        self.timer.timeout.connect(self._step)

    def set_running(self, running):
        if running and not self.timer.isActive():
            self.timer.start()
        elif not running:
            self.timer.stop()
        self.update()

    def show_progress(self, fraction, state):
        """`fraction` of the run done (0-1, said in the strip's words) and how it stands: None, "run", "done",
        "stopped" or "error". Only "run" moves the waves."""
        self.fraction = min(max(float(fraction), 0.0), 1.0)
        self.state = state
        self.set_running(state == "run")

    def _step(self):
        self.phases = [p + step for p, step in zip(self.phases, self.STEPS)]
        self.update()

    def points(self, sign=1):
        """One wave now, a point every STRIDE pixels; `sign` -1 its mirror below the line."""
        w, h = self.width(), self.height()
        scale = h / 26.0
        out = []
        for x in range(0, w + 1, self.STRIDE):
            envelope = math.sin(math.pi * x / max(w, 1))
            height = sum(abs(math.sin(k * x - phase)) * size for (k, size), phase in zip(self.WAVES, self.phases))
            out.append(QtCore.QPointF(x, h / 2 - sign * envelope * height * scale))
        return out

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        if self.state == "run":
            painter.setPen(QtGui.QPen(QtGui.QColor(color("accent")), 1.3))
            painter.drawPolyline(self.points(1))
            painter.drawPolyline(self.points(-1))
        else:
            painter.setPen(QtGui.QPen(QtGui.QColor(color("line")), 1))
            painter.drawLine(QtCore.QPointF(0, self.height() / 2), QtCore.QPointF(self.width(), self.height() / 2))
        painter.end()
