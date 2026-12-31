"""One recording on screen: stacked channels with their events and time notes, and a player bar under them.

The player bar reads like a video's: the whole recording as one line, what lies before the cursor filled in
the accent, events and notes as marks on it; click or drag anywhere to go there. Play moves the cursor on at
the chosen speed. Display filters change only what is drawn. The wheel scrolls in time, Ctrl + wheel zooms,
a click on the signal places the cursor a new time note goes to.
"""
import time

import numpy as np
import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from eeg.ui.headmap import ChannelSelectorDialog
from eeg.ui.theme import color, plot_background
from eeg.ui.widgets import ElidedLabel, NoScrollComboBox, WrapRow, group

from ..core import library, readers
from . import jobs
from .icons import only, set_icon
from .look import SUBTLE, LongComboBox, look, repaint_plot
from .trace import SignalTrace

WINDOWS = (("5 s", 5.0), ("10 s", 10.0), ("20 s", 20.0), ("30 s", 30.0), ("60 s", 60.0), ("Whole", 0.0))
SCALES = (("20 µV", 20.0), ("50 µV", 50.0), ("100 µV", 100.0), ("200 µV", 200.0), ("500 µV", 500.0),
          ("1 mV", 1000.0))
HIGH_PASS = (("High pass off", None), ("High pass 0.5 Hz", 0.5), ("High pass 1 Hz", 1.0))
LOW_PASS = (("Low pass off", None), ("Low pass 30 Hz", 30.0), ("Low pass 40 Hz", 40.0), ("Low pass 70 Hz", 70.0))
NOTCH = (("Notch off", None), ("Notch 50 Hz", 50.0), ("Notch 60 Hz", 60.0))
SPEEDS = (0.5, 1.0, 2.0, 4.0, 8.0)
SKIP_S = 10.0
GLIDE_MS = 260
FRAME_MS = 33
#: where the cursor sits in the window, as a share of its width from the left
CURSOR_AT = 0.3
MAX_SHOWN = 32


def fmt_time(t):
    return "{:02d}:{:05.2f}".format(int(t // 60), t % 60)


def clock(t):
    t = max(int(t), 0)
    hours, rest = divmod(t, 3600)
    return "{}:{:02d}:{:02d}".format(hours, *divmod(rest, 60)) if hours else "{}:{:02d}".format(*divmod(rest, 60))


def _combo(items, current=0):
    box = NoScrollComboBox()
    for text, value in items:
        box.addItem(text, value)
    box.setCurrentIndex(current)
    return box


class TimeViewBox(pg.ViewBox):
    """The wheel moves through time; with Ctrl it zooms in time. The channels' axis never moves."""

    clicked = QtCore.Signal(float)

    def __init__(self):
        super().__init__(enableMenu=False)
        self.setMouseEnabled(x=True, y=False)

    def wheelEvent(self, event, axis=None):
        delta = event.delta() if hasattr(event, "delta") else event.angleDelta().y()
        (left, right), _ = self.viewRange()
        span = right - left
        if event.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier:
            factor = 0.8 if delta > 0 else 1.25
            centre = self.mapSceneToView(event.scenePos()).x()
            self.setXRange(centre - (centre - left) * factor, centre + (right - centre) * factor, padding=0)
        else:
            step = -span * 0.15 if delta > 0 else span * 0.15
            self.setXRange(left + step, right + step, padding=0)
        event.accept()

    def mouseClickEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.clicked.emit(float(self.mapSceneToView(event.scenePos()).x()))
            event.accept()
        else:
            super().mouseClickEvent(event)


class TimeBar(QtWidgets.QWidget):
    """The whole recording as one line, like a video's: filled up to the cursor, the window on screen a lighter
    band, events above the line and notes below it. Hovering shows the time under the pointer; a press or a
    drag goes there."""

    seek = QtCore.Signal(float, bool)          # seconds, True while dragging

    HEIGHT = 22

    def __init__(self):
        super().__init__()
        self.setFixedHeight(self.HEIGHT)
        self.setMouseTracking(True)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.duration = 0.0
        self.position = 0.0
        self.window = (0.0, 0.0)
        self.events = []
        self.notes = []
        self.flagged = []
        self.hover = None
        self.dragging = False

    def set_marks(self, duration, events=(), notes=(), flagged=()):
        self.duration = float(duration)
        self.events, self.notes, self.flagged = list(events), list(notes), list(flagged)
        self.update()

    def set_position(self, t, window=None):
        self.position = float(t)
        if window is not None:
            self.window = window
        self.update()

    def _x(self, t):
        return 6 + (self.width() - 12) * (t / self.duration if self.duration > 0 else 0.0)

    def _t(self, x):
        if self.duration <= 0:
            return 0.0
        return min(max((x - 6) / max(self.width() - 12, 1), 0.0), 1.0) * self.duration

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self.duration > 0:
            self.dragging = True
            self.seek.emit(self._t(event.position().x()), False)

    def mouseMoveEvent(self, event):
        self.hover = event.position().x()
        if self.duration > 0:
            QtWidgets.QToolTip.showText(event.globalPosition().toPoint(), clock(self._t(self.hover)), self)
        if self.dragging:
            self.seek.emit(self._t(self.hover), True)
        self.update()

    def mouseReleaseEvent(self, event):
        self.dragging = False

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        mid = self.height() / 2
        thick = 5 if (self.hover is not None or self.dragging) else 3
        left, right = 6, self.width() - 6
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(color("field")))
        painter.drawRoundedRect(QtCore.QRectF(left, mid - thick / 2, right - left, thick), thick / 2, thick / 2)
        if self.duration > 0:
            band = QtGui.QColor(color("accent"))
            band.setAlpha(70)
            a, b = self._x(self.window[0]), self._x(self.window[1])
            painter.setBrush(band)
            painter.drawRect(QtCore.QRectF(a, mid - thick / 2, max(b - a, 2), thick))
            painter.setBrush(QtGui.QColor(color("accent")))
            x = self._x(self.position)
            painter.drawRoundedRect(QtCore.QRectF(left, mid - thick / 2, max(x - left, 0), thick), thick / 2,
                                    thick / 2)
            flagged = {round(t, 3) for t in self.flagged}
            for t in self.events:
                bad = round(t, 3) in flagged
                painter.setPen(QtGui.QPen(QtGui.QColor(color("warning") if bad else color("subtle")),
                                          2 if bad else 1))
                xx = self._x(t)
                painter.drawLine(QtCore.QPointF(xx, mid - 7), QtCore.QPointF(xx, mid - thick / 2 - 1))
            painter.setPen(QtGui.QPen(QtGui.QColor(color("accent")), 2))
            for t in self.notes:
                xx = self._x(t)
                painter.drawLine(QtCore.QPointF(xx, mid + thick / 2 + 1), QtCore.QPointF(xx, mid + 8))
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(QtGui.QColor(color("strong")))
            radius = 6 if thick > 3 else 5
            painter.drawEllipse(QtCore.QPointF(x, mid), radius, radius)
        painter.end()


class SignalView(QtWidgets.QWidget):
    #: a time note is asked for at this time (s) on the recording shown
    note_wanted = QtCore.Signal(float)
    #: the recording shown changed (its key under the subject folder, "" for none)
    recording_changed = QtCore.Signal(str)
    #: the chosen recording has been read (or None when it could not be)
    loaded = QtCore.Signal(object)

    def __init__(self):
        super().__init__()
        self.subject = None
        self.signal = None
        self.shown = []
        self.filtered = None
        self.notes = None
        self.flagged = []
        self.cursor_t = 0.0
        self.cursor = None
        self._job = None
        self._glide = QtCore.QVariantAnimation(self)
        self._glide.setDuration(GLIDE_MS)
        self._glide.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self._glide.valueChanged.connect(self._glide_step)
        self._glide_span = 10.0
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(FRAME_MS)
        self.timer.timeout.connect(self._play_step)
        self._last = 0.0
        self._build()

    # ------------------------------------------------------------------ layout

    def _build(self):
        column = QtWidgets.QVBoxLayout(self)
        column.setContentsMargins(0, 6, 0, 0)
        column.setSpacing(6)
        bar = WrapRow(spacing=6)
        self.recording = LongComboBox()
        self.recording.setMinimumContentsLength(9)
        self.recording.setSizeAdjustPolicy(
            QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.recording.currentIndexChanged.connect(self._recording_chosen)
        self.window = _combo(WINDOWS, 1)
        self.window.setToolTip("Seconds of signal on screen")
        self.window.currentIndexChanged.connect(lambda _i: self.show_window(self.cursor_t, glide=True))
        self.scale = _combo(SCALES, 2)
        self.scale.setToolTip("Space between two channels")
        self.scale.currentIndexChanged.connect(self._draw)
        self.high = _combo(HIGH_PASS, 1)
        self.low = _combo(LOW_PASS, 2)
        self.notch = _combo(NOTCH, 1)
        for box in (self.high, self.low, self.notch):
            box.setToolTip("For display only; the recording is not changed")
            box.currentIndexChanged.connect(self._refilter)
        self.channels_button = only(QtWidgets.QToolButton(), "head-map", "Channels", more="Choose them on a head")
        self.channels_button.clicked.connect(self._choose_channels)
        self.add_note = only(QtWidgets.QToolButton(), "sticky-note", "Time note at the cursor", "Ctrl+N")
        self.add_note.clicked.connect(lambda: self.note_wanted.emit(self.cursor_t))
        bar.add(self.recording, stretch=True)
        bar.add(group(self.window, self.scale))
        bar.add(group(self.high, self.low, self.notch))
        bar.add(self.channels_button)
        column.addLayout(bar)

        self.viewbox = TimeViewBox()
        self.viewbox.clicked.connect(self._set_cursor)
        self.plot = pg.PlotWidget(viewBox=self.viewbox)
        self.plot.setBackground(plot_background())
        self.plot.showGrid(x=True, y=False, alpha=0.15)
        self.plot.getPlotItem().hideButtons()
        self.plot.setLabel("bottom", "Time", units="s")
        self.viewbox.sigXRangeChanged.connect(self._range_changed)
        column.addWidget(self.plot, 1)

        self.timebar = TimeBar()
        self.timebar.seek.connect(lambda t, dragging: self.jump(t, glide=not dragging))
        column.addWidget(self.timebar)

        controls = QtWidgets.QHBoxLayout()
        controls.setSpacing(4)
        self.play_button = only(QtWidgets.QToolButton(), "play", "Play", "Space")
        self.play_button.clicked.connect(self.toggle_play)
        self.back_button = only(QtWidgets.QToolButton(), "rewind", "Back {:g} s".format(SKIP_S))
        self.back_button.clicked.connect(lambda: self.jump(self.cursor_t - SKIP_S))
        self.previous = only(QtWidgets.QToolButton(), "chevron-left", "Previous event", "Alt+Left")
        self.previous.clicked.connect(lambda: self.step_event(-1))
        self.next = only(QtWidgets.QToolButton(), "chevron-right", "Next event", "Alt+Right")
        self.next.clicked.connect(lambda: self.step_event(1))
        self.forward_button = only(QtWidgets.QToolButton(), "fast-forward", "Forward {:g} s".format(SKIP_S))
        self.forward_button.clicked.connect(lambda: self.jump(self.cursor_t + SKIP_S))
        self.clock = QtWidgets.QLabel("0:00 / 0:00")
        self.speed = NoScrollComboBox()
        for value in SPEEDS:
            self.speed.addItem("{:g}×".format(value), value)
        self.speed.setCurrentIndex(SPEEDS.index(1.0))
        self.speed.setToolTip("Seconds of recording per second of watching")
        for widget in (self.play_button, self.back_button, self.previous, self.next, self.forward_button):
            controls.addWidget(widget)
        controls.addSpacing(8)
        controls.addWidget(self.clock)
        controls.addSpacing(8)
        controls.addWidget(self.speed)
        controls.addWidget(self.add_note)            # beside what moves the cursor it goes to
        controls.addSpacing(8)
        self.status = look(ElidedLabel(""), SUBTLE)
        controls.addWidget(self.status, 3)
        self.trace = SignalTrace(height=20)
        self.trace.setMinimumWidth(40)               # the first to give way on a narrow page
        self.trace.setMaximumWidth(170)
        controls.addWidget(self.trace, 1)
        column.addLayout(controls)
        space = QtGui.QShortcut(QtGui.QKeySequence("Space"), self)
        space.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
        space.activated.connect(self.toggle_play)
        self._items = []
        self._marks = []
        self._enable(False)

    def _enable(self, on):
        for widget in (self.window, self.scale, self.high, self.low, self.notch, self.channels_button,
                       self.previous, self.next, self.add_note, self.play_button, self.back_button,
                       self.forward_button, self.speed, self.timebar):
            widget.setEnabled(on)

    def _busy(self, on):
        self.trace.show_progress(0.0, "run" if on else None)

    def theme_changed(self):
        repaint_plot(self.plot)
        self._draw()
        self.timebar.update()

    # ------------------------------------------------------------------ data

    @property
    def reading(self):
        """True while the chosen recording is being read."""
        return self.trace.state == "run"

    def set_subject(self, subject, notes=None):
        self.subject = subject
        self.notes = notes
        self.flagged = []
        self.recording.blockSignals(True)
        self.recording.clear()
        for rec in subject.recordings if subject else ():
            self.recording.addItem("{}  ·  {}".format(rec.label, rec.format), rec)
        main = library.main_recording(subject) if subject else None
        if main is not None:
            self.recording.setCurrentIndex(subject.recordings.index(main))
        self.recording.blockSignals(False)
        self._recording_chosen()

    def current_key(self):
        rec = self.recording.currentData()
        if rec is None or self.subject is None:
            return ""
        return rec.path.relative_to(self.subject.folder).as_posix()

    def _recording_chosen(self, *_):
        rec = self.recording.currentData()
        self.pause()
        self._clear()
        self.recording_changed.emit(self.current_key())
        if rec is None:
            self.status.setText("No recording in this subject's folder" if self.subject else "")
            self.loaded.emit(None)
            return
        self.recording.setToolTip(str(rec.path))
        self.status.setText("Reading {}".format(rec.path.name))
        self._busy(True)
        path = rec.path
        self._job = jobs.start(lambda _log, _p: readers.read_signal(path), lambda s, p=path: self._loaded(p, s),
                               lambda message, p=path: self._failed(p, message))

    def _failed(self, path, message):
        rec = self.recording.currentData()
        if rec is None or rec.path != path:
            return                                   # another recording was chosen meanwhile
        self._busy(False)
        self.status.setText(message)
        self.loaded.emit(None)

    def _loaded(self, path, signal):
        rec = self.recording.currentData()
        if rec is None or rec.path != path:
            return                                   # another recording was chosen meanwhile
        self._busy(False)
        self.signal = signal
        self.shown = list(range(min(len(signal.channels), MAX_SHOWN)))
        self.cursor_t = 0.0
        self._refilter()
        self._enable(True)
        self.show_window(0.0, glide=False)
        more = "" if len(signal.channels) <= MAX_SHOWN else "  ·  first {} shown".format(MAX_SHOWN)
        warn = "  ·  " + "; ".join(signal.warnings) if signal.warnings else ""
        self.status.setText("{} channels  ·  {:g} Hz  ·  {} events{}{}".format(
            len(signal.channels), signal.fs, len(signal.events), more, warn))
        self._update_bar()
        self._show_clock()
        self.loaded.emit(signal)

    def _clear(self):
        self.signal = None
        self.filtered = None
        self.cursor = None
        self.plot.clear()
        self.plot.getAxis("left").setTicks([[]])
        self._items, self._marks = [], []
        self.timebar.set_marks(0.0)
        self.clock.setText("0:00 / 0:00")
        self._enable(False)

    def _refilter(self, *_):
        if self.signal is None:
            return
        data = self.signal.data[self.shown] if self.shown else np.zeros((0, self.signal.n_samples), np.float32)
        self.filtered = readers.display_filter(data, self.signal.fs, self.high.currentData(),
                                               self.low.currentData(), self.notch.currentData())
        self._draw()

    def set_notes(self, notes):
        self.notes = notes
        self._draw_marks()
        self._update_bar()

    def set_flagged(self, times):
        """Event times the design check found wrong: drawn in the warning colour."""
        self.flagged = list(times)
        self._draw_marks()
        self._update_bar()

    def _note_times(self):
        return [n.t_s for n in self.notes.for_recording(self.current_key())] if self.notes else []

    def _update_bar(self):
        if self.signal is None:
            return
        self.timebar.set_marks(self.signal.duration_s, [e.t_s for e in self.signal.events], self._note_times(),
                               self.flagged)
        self._range_changed()

    # ------------------------------------------------------------------ drawing

    def _draw(self, *_):
        if self.signal is None or self.filtered is None:
            return
        keep = self.viewbox.viewRange()[0]
        for item in self._items:
            self.plot.removeItem(item)
        self._items = []
        spacing = float(self.scale.currentData())
        t = np.arange(self.signal.n_samples, dtype=np.float64) / self.signal.fs
        pen = pg.mkPen(color("ink"), width=1)
        ticks = []
        n = len(self.shown)
        for row, values in enumerate(self.filtered):
            offset = (n - 1 - row) * spacing
            curve = pg.PlotDataItem(t, values + offset, pen=pen, skipFiniteCheck=True)
            self.plot.addItem(curve)
            # only once it is in the plot: earlier, pyqtgraph takes the widget for the view box and fails
            curve.setDownsampling(auto=True, method="peak")
            curve.setClipToView(True)
            self._items.append(curve)
            ticks.append((offset, self.signal.channels[self.shown[row]]))
        self.plot.getAxis("left").setTicks([ticks])
        self.plot.setYRange(-spacing, max(n, 1) * spacing, padding=0)
        self._draw_marks()
        self.viewbox.setXRange(*keep, padding=0)

    def _draw_marks(self):
        for item in self._marks:
            self.plot.removeItem(item)
        self._marks = []
        self.cursor = None
        if self.signal is None:
            return
        flagged = {round(t, 3) for t in self.flagged}
        for event in self.signal.events:
            label = library.event_label(self.subject, event.label) if self.subject else event.label
            bad = round(event.t_s, 3) in flagged
            tone = color("warning") if bad else color("subtle")
            pen = pg.mkPen(tone, width=1.5 if bad else 1, style=QtCore.Qt.PenStyle.DashLine)
            line = pg.InfiniteLine(event.t_s, angle=90, pen=pen, movable=False, label=label,
                                   labelOpts={"position": 0.97, "color": tone, "anchors": [(0, 0), (0, 0)]})
            self.plot.addItem(line)
            self._marks.append(line)
        note_pen = pg.mkPen(color("accent"), width=1.5)
        for note in self.notes.for_recording(self.current_key()) if self.notes else ():
            text = note.tag or note.text
            line = pg.InfiniteLine(note.t_s, angle=90, pen=note_pen, movable=False, label=text[:28],
                                   labelOpts={"position": 0.06, "color": color("accent"),
                                              "anchors": [(0, 1), (0, 1)]})
            line.setToolTip("{}  {}".format(fmt_time(note.t_s), " · ".join(x for x in (note.tag, note.text) if x)))
            self.plot.addItem(line)
            self._marks.append(line)
        self.cursor = pg.InfiniteLine(self.cursor_t, angle=90, pen=pg.mkPen(color("strong"), width=1), movable=True)
        self.cursor.sigPositionChanged.connect(self._cursor_dragged)
        self.plot.addItem(self.cursor)
        self._marks.append(self.cursor)

    def _cursor_dragged(self, line):
        self.cursor_t = float(line.value())
        self._show_clock()

    # ------------------------------------------------------------------ moving

    def _span(self):
        if self.signal is None:
            return 10.0
        wanted = float(self.window.currentData())
        return self.signal.duration_s if wanted <= 0 else min(wanted, self.signal.duration_s)

    def _left_for(self, centre):
        span = self._span()
        return max(0.0, min(centre - span * CURSOR_AT, self.signal.duration_s - span))

    def show_window(self, centre=None, glide=True):
        if self.signal is None:
            return
        span = self._span()
        left = self.viewbox.viewRange()[0][0] if centre is None else self._left_for(centre)
        left = max(0.0, min(left, self.signal.duration_s - span))
        if glide:
            self._glide.stop()
            self._glide_span = span
            self._glide.setStartValue(float(self.viewbox.viewRange()[0][0]))
            self._glide.setEndValue(float(left))
            self._glide_step(self._glide.startValue())     # the new width; a glide that goes nowhere says nothing
            self._glide.start()
        else:
            self.viewbox.setXRange(left, left + span, padding=0)

    def _glide_step(self, value):
        self.viewbox.setXRange(float(value), float(value) + self._glide_span, padding=0)

    def _set_cursor(self, t):
        if self.signal is None:
            return
        self.cursor_t = float(min(max(t, 0.0), self.signal.duration_s))
        if self.cursor is not None:
            self.cursor.blockSignals(True)
            self.cursor.setValue(self.cursor_t)
            self.cursor.blockSignals(False)
        self._show_clock()

    def jump(self, t, glide=True):
        self._set_cursor(t)
        self.show_window(self.cursor_t, glide)

    def step_event(self, direction):
        if self.signal is None or not self.signal.events:
            return
        times = sorted(e.t_s for e in self.signal.events)
        if direction > 0:
            later = [t for t in times if t > self.cursor_t + 1e-6]
            target = later[0] if later else times[-1]
        else:
            earlier = [t for t in times if t < self.cursor_t - 1e-6]
            target = earlier[-1] if earlier else times[0]
        self.jump(target)

    def _range_changed(self, *_):
        left, right = self.viewbox.viewRange()[0]
        self.timebar.set_position(self.cursor_t, (left, right))

    def _show_clock(self):
        if self.signal is not None:
            self.clock.setText("{} / {}".format(clock(self.cursor_t), clock(self.signal.duration_s)))
        self.timebar.set_position(self.cursor_t)

    # ------------------------------------------------------------------ playing

    def toggle_play(self):
        if self.timer.isActive():
            self.pause()
        elif self.signal is not None:
            if self.cursor_t >= self.signal.duration_s - 1e-3:
                self._set_cursor(0.0)
            self._glide.stop()
            self._last = time.monotonic()
            self.timer.start()
            set_icon(self.play_button, "pause")
            self.play_button.setToolTip("Pause (Space)")

    def pause(self):
        self.timer.stop()
        set_icon(self.play_button, "play")
        self.play_button.setToolTip("Play (Space)")

    def _play_step(self):
        if self.signal is None:
            self.pause()
            return
        now = time.monotonic()
        dt, self._last = now - self._last, now
        self._set_cursor(self.cursor_t + dt * float(self.speed.currentData()))
        left = self._left_for(self.cursor_t)
        self.viewbox.setXRange(left, left + self._span(), padding=0)
        if self.cursor_t >= self.signal.duration_s - 1e-3:
            self.pause()

    def _choose_channels(self):
        if self.signal is None:
            return
        chosen = ChannelSelectorDialog.ask(self, self.signal.channels, self.shown)
        if chosen is not None:
            self.shown = list(chosen)
            self._refilter()
