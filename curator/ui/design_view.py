"""The Design tab: does this recording follow the experiment? Every comparison is shown, nothing is hidden.

On top the verdict and the design in one line. Under it the recording drawn as a line: the baseline the design
asks for shaded, each stimulus a mark in its condition's colour, a mark that differs drawn in the warning
colour. Then what was compared (expected, found, why it differs) and every event with its gap to the one
before. A double click on an event shows it in the signal.

A design is written by hand or taken from the device session, from a recording known to be right, or from a
file: Anitta's design.json (read from a paper) or another library's curator.json. Whatever it was taken from,
it is seen in the editor before it is used.
"""
import html
import json
import math
from pathlib import Path

from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from eeg.ui.theme import CONDITIONS, color
from eeg.ui.widgets import NoScrollComboBox, spin_box

from ..core import design as ds
from ..core import library
from .icons import put
from .look import HEADING, NO_ARROW, look, subtle
from .signal_view import fmt_time

#: condition colours: GIOVA's two, then quiet tones away from the accent and from red
PALETTE = CONDITIONS + ("#D6B35A", "#C98BB9", "#7FB3A0", "#B0A48A", "#8FA3BC")
STATE_WORD = {ds.OK: "matches", ds.DIFFERS: "differs", ds.INFO: "note"}


def _state_colour(state):
    return {ds.OK: color("good"), ds.DIFFERS: color("warning")}.get(state, color("subtle"))


def read_design_file(path):
    """The design in a file and what the file says about it: (Design, {"source": "", "missing": []}).

    Curator's own reader (Design.from_dict) leaves out a condition without an event code. A paper names its
    conditions and seldom the codes, so they are kept here without one and the editor asks for it.
    """
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise ValueError("{} cannot be read: {}".format(path.name, exc.strerror or exc)) from exc
    except ValueError as exc:
        raise ValueError("{} is not a design file".format(path.name)) from exc
    body = raw.get("design") if isinstance(raw, dict) else None
    if not isinstance(body, dict) or not isinstance(body.get("conditions", []), list):
        raise ValueError("{} holds no design".format(path.name))
    named, blank = [], set()
    for i, condition in enumerate(body.get("conditions") or []):
        if not isinstance(condition, dict):
            continue
        code, name = str(condition.get("code") or "").strip(), str(condition.get("name") or "").strip()
        if code or name:
            if not code:
                code = "\0{}".format(i)
                blank.add(code)
            named.append({**condition, "code": condition["code"] if code not in blank else code, "name": name})
    design = ds.Design.from_dict({**body, "conditions": named})
    times = (design.baseline_s, design.interval_s, design.tolerance_s)
    if len(design.conditions) != len(named) or not all(math.isfinite(t) and t >= 0 for t in times):
        raise ValueError("{}: a count or a time in it is not a number".format(path.name))
    if design.empty and not design.baseline_s and not design.interval_s:
        raise ValueError("{} holds no design".format(path.name))
    for condition in design.conditions:
        if condition.code in blank:
            condition.code = ""
    missing = raw.get("missing")
    return design, {"source": str(raw.get("source") or ""),
                    "missing": [str(m) for m in missing if str(m).strip()] if isinstance(missing, list) else []}


def codes_of(signal, subject=None):
    """The stimulus codes a recording holds, in the order they first come: [(code, meaning, how many)]."""
    counts = {}
    for event in sorted(signal.events, key=lambda e: e.t_s) if signal is not None else ():
        if not event.comment:
            counts[event.label] = counts.get(event.label, 0) + 1
    return [(code, library.event_label(subject, code) if subject else code, n) for code, n in counts.items()]


def code_for(name, codes):
    """The one code in the recording that means `name`, or "" when none or several do."""
    wanted = ds.norm(name)
    found = [code for code, meaning, _n in codes
             if wanted and wanted in (ds.norm(code), ds.norm(meaning), ds.norm(" ".join(meaning.split()[1:])))]
    return found[0] if len(found) == 1 else ""


class DesignStrip(QtWidgets.QWidget):
    """The recording as a line with the baseline and the stimuli on it."""

    clicked = QtCore.Signal(float)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(64)
        self.duration = 0.0
        self.baseline = 0.0
        self.rows = []
        self.colours = {}
        self.setMouseTracking(True)

    def show_check(self, duration, baseline, rows, colours):
        self.duration, self.baseline, self.rows, self.colours = duration, baseline, rows, colours
        self.update()

    def _x(self, t):
        return 8 + (self.width() - 16) * (t / self.duration if self.duration else 0)

    def mousePressEvent(self, event):
        if self.duration:
            t = (event.position().x() - 8) / max(self.width() - 16, 1) * self.duration
            near = min(self.rows, key=lambda r: abs(r.t_s - t), default=None)
            if near is not None:
                self.clicked.emit(near.t_s)

    def mouseMoveEvent(self, event):
        if not self.duration or not self.rows:
            return
        t = (event.position().x() - 8) / max(self.width() - 16, 1) * self.duration
        near = min(self.rows, key=lambda r: abs(r.t_s - t))
        text = "{}  {}  {}".format(fmt_time(near.t_s), near.meaning, near.why).strip()
        QtWidgets.QToolTip.showText(event.globalPosition().toPoint(), text, self)

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        mid = 34
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(color("field")))
        painter.drawRoundedRect(QtCore.QRectF(8, mid - 1.5, self.width() - 16, 3), 1.5, 1.5)
        if self.duration:
            if self.baseline:
                shade = QtGui.QColor(color("good"))
                shade.setAlpha(45)
                painter.setBrush(shade)
                painter.drawRect(QtCore.QRectF(self._x(0), mid - 14, self._x(self.baseline) - self._x(0), 28))
                painter.setPen(QtGui.QColor(color("subtle")))
                painter.drawText(QtCore.QPointF(self._x(0) + 4, 12), "baseline")
            for row in self.rows:
                x = self._x(row.t_s)
                if row.state == ds.DIFFERS:
                    painter.setPen(QtGui.QPen(QtGui.QColor(color("warning")), 2.5))
                    painter.drawLine(QtCore.QPointF(x, mid - 16), QtCore.QPointF(x, mid + 16))
                elif row.condition:
                    painter.setPen(QtGui.QPen(QtGui.QColor(self.colours.get(row.condition, color("subtle"))), 2))
                    painter.drawLine(QtCore.QPointF(x, mid - 10), QtCore.QPointF(x, mid + 10))
                else:
                    painter.setPen(QtGui.QPen(QtGui.QColor(color("dim")), 1))
                    painter.drawLine(QtCore.QPointF(x, mid + 4), QtCore.QPointF(x, mid + 12))
            painter.setPen(QtGui.QColor(color("subtle")))
            painter.drawText(QtCore.QRectF(8, mid + 16, self.width() - 16, 14),
                             QtCore.Qt.AlignmentFlag.AlignRight, fmt_time(self.duration))
            painter.drawText(QtCore.QRectF(8, mid + 16, 80, 14), QtCore.Qt.AlignmentFlag.AlignLeft, "0")
        painter.end()


class DesignDialog(QtWidgets.QDialog):
    """Write the design: the conditions (code as the recording writes it, what it means, how many), the
    baseline, the time between stimuli, how far off is still fine and the order of one round.

    `codes` are those of the recording shown (codes_of): offered in the list of each condition, and chosen
    for a condition that has a name only when one of them means it. `source` and `missing` come from a file.
    """

    def __init__(self, parent, design, codes=(), source="", missing=()):
        super().__init__(parent)
        self.setWindowTitle("Experiment design")
        self.codes = list(codes)
        self._sequence, self._order_text = list(design.sequence), ", ".join(c.strip() for c in design.sequence)
        column = QtWidgets.QVBoxLayout(self)
        if source or missing:
            column.addWidget(subtle("\n".join((["From {}".format(source)] if source else [])
                                              + ["Still open: {}".format(m) for m in list(missing)[:6]])))
        form = QtWidgets.QFormLayout()
        self.name = QtWidgets.QLineEdit(design.name)
        form.addRow("Name", self.name)
        column.addLayout(form)
        column.addWidget(subtle("Conditions: the event code exactly as the recording writes it (spaces and "
                                "letter case do not matter), what it means, and how many the experiment gives. "
                                "Leave the count at 0 when any number is fine."))
        self.table = QtWidgets.QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Code", "Meaning", "Count"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setDefaultAlignment(QtCore.Qt.AlignmentFlag.AlignLeft
                                                          | QtCore.Qt.AlignmentFlag.AlignVCenter)
        self.table.verticalHeader().setVisible(False)
        self.table.setColumnWidth(0, 170)
        self.table.setColumnWidth(1, 200)
        for c in design.conditions:
            self._add_row(c.code or code_for(c.name, self.codes), c.name, c.count)
        column.addWidget(self.table, 1)
        row = QtWidgets.QHBoxLayout()
        add = put(QtWidgets.QPushButton(), "plus", "Add condition")
        add.clicked.connect(lambda: self._add_row("", "", 0))
        remove = put(QtWidgets.QPushButton(), "trash-2", "Remove selected")
        remove.clicked.connect(lambda: self.table.removeRow(self.table.currentRow()))
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        column.addLayout(row)
        timing = QtWidgets.QFormLayout()
        self.baseline = self._seconds(design.baseline_s, "Quiet recording before the first stimulus; 0 skips it")
        self.interval = self._seconds(design.interval_s, "From one stimulus to the next; 0 skips it")
        self.tolerance = self._seconds(design.tolerance_s, "How far a time may be off and still count as right")
        self.order = QtWidgets.QLineEdit(self._order_text)
        self.order.setPlaceholderText("Any order")
        self.order.setToolTip("The codes one round gives, in order, with commas between them; every round is "
                              "checked against it")
        timing.addRow("Baseline", self.baseline)
        timing.addRow("Time between stimuli", self.interval)
        timing.addRow("Allowed difference", self.tolerance)
        timing.addRow("Order of a round", self.order)
        column.addLayout(timing)
        self.problem = look(QtWidgets.QLabel(""), "color: {warning};")
        self.problem.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.problem.setWordWrap(True)
        self.problem.hide()
        column.addWidget(self.problem)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok
                                             | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        column.addWidget(buttons)
        self.resize(560, 580)

    @staticmethod
    def _seconds(value, tip):
        box = spin_box(0, 100000, value, decimals=2, suffix=" s")
        box.setValue(value)              # again, now that it has its decimals
        box.setToolTip(tip)
        return box

    def _add_row(self, code, name, count):
        r = self.table.rowCount()
        self.table.insertRow(r)
        box = NoScrollComboBox()
        box.setEditable(True)
        for found, meaning, n in self.codes:
            box.addItem(found)
            box.setItemData(box.count() - 1, "{} × {}".format(n, meaning), QtCore.Qt.ItemDataRole.ToolTipRole)
        box.setCurrentText(code)
        box.lineEdit().setPlaceholderText("Event code")
        box.lineEdit().installEventFilter(self)
        # a cell's field fills it: no frame of its own and no height the row does not have
        look(box, "QComboBox {{ border: none; border-radius: 0; padding: 0 6px; min-height: 0; }}")
        self.table.setCellWidget(r, 0, box)
        for c, value in ((1, name), (2, str(count))):
            self.table.setItem(r, c, QtWidgets.QTableWidgetItem(value))

    def eventFilter(self, obj, event):
        # typing in a code makes its row the selected one, as in the other cells (Remove selected)
        if event.type() == QtCore.QEvent.Type.FocusIn:
            for r in range(self.table.rowCount()):
                if self.table.cellWidget(r, 0) is not None and self.table.cellWidget(r, 0).lineEdit() is obj:
                    self.table.setCurrentCell(r, 0)
        return super().eventFilter(obj, event)

    def _cells(self):
        """(code, meaning, count) of each row that says anything."""
        out = []
        for r in range(self.table.rowCount()):
            name, count = (self.table.item(r, c).text().strip() if self.table.item(r, c) else "" for c in (1, 2))
            code = self.table.cellWidget(r, 0).currentText()
            try:
                count = max(int(float(count or 0)), 0)
            except (ValueError, OverflowError):
                count = 0
            if code.strip() or name:
                out.append((code if code.strip() else "", name, count))
        return out

    def _order(self):
        """The order as codes. A name stands for its condition's code; text left as it was is not read again."""
        if self.order.text() == self._order_text:
            words = self._sequence
        else:
            words = [w.strip() for w in self.order.text().split(",") if w.strip()]
        cells = self._cells()
        codes = {ds.norm(name): code for code, name, _n in cells if name}
        codes.update({ds.norm(code): code for code, _name, _n in cells if code})
        return [codes.get(ds.norm(w)) or w for w in words], [w for w in words if not codes.get(ds.norm(w))]

    def design(self):
        conditions = [ds.Condition(*cell) for cell in self._cells() if cell[0]]
        return ds.Design(self.name.text().strip(), conditions, self.baseline.value(), self.interval.value(),
                         self.tolerance.value(), self._order()[0])

    def accept(self):
        """Not with a condition the check could never find: a row without its code would be lost unsaid."""
        blank = [name for code, name, _n in self._cells() if not code]
        unknown = self._order()[1]
        if blank:
            self._say("{} has no event code yet. Choose it from the list or type it, or remove the row.".format(
                ", ".join(blank)))
        elif unknown:
            self._say("The order names {}, which is no condition above.".format(", ".join(dict.fromkeys(unknown))))
        else:
            super().accept()

    def _say(self, text):
        self.problem.setText(text)
        self.problem.show()


class DesignView(QtWidgets.QWidget):
    jump = QtCore.Signal(float)
    #: the library's design was changed here
    changed = QtCore.Signal(dict)
    #: something to say in the window's status line
    said = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.design = ds.Design()
        self.signal = None
        self.subject = None
        self.sessions = []
        self.report = ds.Report()
        column = QtWidgets.QVBoxLayout(self)
        column.setContentsMargins(0, 8, 0, 0)
        column.setSpacing(8)
        head = QtWidgets.QHBoxLayout()
        self.verdict = look(QtWidgets.QLabel(""), HEADING)
        head.addWidget(self.verdict, 1)
        self.edit_button = put(QtWidgets.QPushButton(), "pencil", "Edit design")
        self.edit_button.clicked.connect(self._edit)
        self.take_button = put(QtWidgets.QPushButton(), "download", "Take from  ▾")
        look(self.take_button, "QPushButton" + NO_ARROW)
        menu = QtWidgets.QMenu(self.take_button)
        menu.setToolTipsVisible(True)
        self.file_action = menu.addAction("A design file", self._from_file)
        self.file_action.setToolTip("Anitta's design.json, or the curator.json of another library")
        self.session_action = menu.addAction("The device session", self._from_session)
        self.session_action.setToolTip("The conditions, counts, baseline and timing of the device's protocol")
        self.recording_action = menu.addAction("This recording", self._from_recording)
        self.recording_action.setToolTip("This recording, known to be right, as the design every other subject "
                                         "is checked against")
        self.take_button.setMenu(menu)
        for button in (self.edit_button, self.take_button):
            head.addWidget(button)
        column.addLayout(head)
        self.summary = subtle()
        column.addWidget(self.summary)
        self.strip = DesignStrip()
        self.strip.clicked.connect(self.jump.emit)
        column.addWidget(self.strip)
        self.legend = subtle()
        self.legend.setTextFormat(QtCore.Qt.TextFormat.RichText)
        column.addWidget(self.legend)
        split = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        self.lines = QtWidgets.QTreeWidget()
        self.lines.setHeaderLabels(["What was compared", "Expected", "Found", "", "Why"])
        self.lines.setRootIsDecorated(False)
        split.addWidget(self.lines)
        events = QtWidgets.QWidget()
        events_column = QtWidgets.QVBoxLayout(events)
        events_column.setContentsMargins(0, 0, 0, 0)
        self.only = QtWidgets.QCheckBox("Only events that differ")
        self.only.toggled.connect(self._fill_rows)
        events_column.addWidget(self.only)
        self.rows = QtWidgets.QTreeWidget()
        self.rows.setHeaderLabels(["#", "Time", "Code", "Meaning", "Gap", "", "Why"])
        self.rows.setRootIsDecorated(False)
        self.rows.itemDoubleClicked.connect(
            lambda item, _c: self.jump.emit(item.data(1, QtCore.Qt.ItemDataRole.UserRole)))
        events_column.addWidget(self.rows)
        split.addWidget(events)
        split.setSizes([200, 300])
        column.addWidget(split, 1)

    def set_design(self, raw):
        self.design = ds.Design.from_dict(raw)
        self.refresh()

    def show_recording(self, subject, signal, sessions=()):
        self.subject, self.signal, self.sessions = subject, signal, list(sessions)
        self.session_action.setVisible(bool(self.sessions))
        self.refresh()

    def refresh(self):
        self.recording_action.setEnabled(self.signal is not None)
        if self.design.empty:
            self.report = ds.Report()
            self.verdict.setText("No design yet")
            look(self.verdict, HEADING.replace("strong", "subtle"))
            self.summary.setText("Write down what the experiment gives (which event codes, how many, the baseline, "
                                 "the time between stimuli) once for the library, or take it from a file, a device "
                                 "session or a recording you know is right. Every subject is then checked "
                                 "against it.")
        elif self.signal is None:
            self.report = ds.Report()
            self.verdict.setText("Waiting for the recording")
            look(self.verdict, HEADING.replace("strong", "subtle"))
            self.summary.setText(self.design.describe())
        else:
            self.report = ds.check(self.design, self.signal, self.subject)
            differs = self.report.differences
            self.verdict.setText(self.report.verdict())
            look(self.verdict, HEADING.replace("strong", "warning" if differs else "good"))
            self.summary.setText("{}{}".format(self.design.name + ":  " if self.design.name else "",
                                               self.design.describe()))
        colours = {c.code: PALETTE[i % len(PALETTE)] for i, c in enumerate(self.design.conditions)}
        self.legend.setText("&nbsp;&nbsp;&nbsp;".join(
            "<span style='color:{}'>&#9646;</span> {}".format(
                colours[c.code], html.escape(c.code.strip() + (" " + c.name if c.name else "")))
            for c in self.design.conditions) + ("&nbsp;&nbsp;&nbsp;<span style='color:{}'>&#9646;</span> differs"
                                                .format(color("warning")) if self.design.conditions else ""))
        self.strip.show_check(self.signal.duration_s if self.signal else 0.0, self.design.baseline_s,
                              self.report.rows, colours)
        self.lines.clear()
        for line in self.report.lines:
            item = QtWidgets.QTreeWidgetItem([line.check, line.expected, line.found, STATE_WORD[line.state], line.why])
            item.setForeground(3, QtGui.QBrush(QtGui.QColor(_state_colour(line.state))))
            self.lines.addTopLevelItem(item)
        for i in range(5):
            self.lines.resizeColumnToContents(i)
        self._fill_rows()

    def _fill_rows(self, *_):
        self.rows.clear()
        for row in self.report.rows:
            if self.only.isChecked() and row.state != ds.DIFFERS:
                continue
            item = QtWidgets.QTreeWidgetItem([str(row.number), fmt_time(row.t_s), row.code, row.meaning,
                                              "" if row.gap_s is None else "{:.2f} s".format(row.gap_s),
                                              STATE_WORD[row.state], row.why])
            item.setData(1, QtCore.Qt.ItemDataRole.UserRole, float(row.t_s))
            item.setForeground(5, QtGui.QBrush(QtGui.QColor(_state_colour(row.state))))
            self.rows.addTopLevelItem(item)
        for i in range(6):
            self.rows.resizeColumnToContents(i)

    def _store(self, design):
        self.design = design
        self.refresh()                        # first: whoever hears of the change reads the new check
        self.changed.emit(design.to_dict())

    def _edit(self):
        self._show_and_store(self.design)

    def _from_session(self):
        if self.sessions:
            self._show_and_store(ds.from_session(self.sessions[-1]))

    def _from_recording(self):
        if self.signal is not None:
            self._show_and_store(ds.from_recording(self.signal, self.subject))

    def _from_file(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Take the design from a file", "",
                                                        "Designs (*.json);;All files (*)")
        if path:
            self.load_file(path)

    def load_file(self, path):
        """The design in `path`, in the editor first. True when it was taken."""
        try:
            design, facts = read_design_file(path)
        except ValueError as exc:
            self.said.emit(str(exc))
            return False
        return self._show_and_store(design, **facts)

    def _show_and_store(self, design, **facts):
        """Show the design in the editor first, so it is seen and can be corrected before it is used."""
        dialog = DesignDialog(self, design, codes_of(self.signal, self.subject), **facts)
        if not dialog.exec():
            return False
        self._store(dialog.design())
        return True
