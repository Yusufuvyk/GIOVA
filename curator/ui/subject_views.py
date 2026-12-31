"""The tabs beside the signal: Notes, Events, Files, and what a profile adds (the olfactometer's Session)."""
import html
from pathlib import Path

import pyqtgraph as pg
from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from eeg.ui.theme import color, plot_background, plot_foreground
from eeg.ui.widgets import NoScrollComboBox, WrapRow

from ..core import library
from ..core.profiles import olfactometer
from .icons import put
from .look import TEXT_BOX, TITLE, look, repaint_plot, subtle
from .signal_view import fmt_time


def _ask(parent, title, label):
    text, ok = QtWidgets.QInputDialog.getText(parent, title, label)
    return text.strip() if ok else ""


class FieldDialog(QtWidgets.QDialog):
    """A new field for every subject of the library: its name, when it is taken, and a hint for the value."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("New field")
        form = QtWidgets.QFormLayout(self)
        self.name = QtWidgets.QLineEdit()
        self.name.setPlaceholderText("e.g. MMSE score, Smell test total, Sleep last night")
        self.when = NoScrollComboBox()
        for key, title in library.WHEN:
            self.when.addItem(title, key)
        self.hint = QtWidgets.QLineEdit()
        self.hint.setPlaceholderText("Optional, shown in the empty field, e.g. 0 to 30")
        form.addRow("Name", self.name)
        form.addRow("Taken", self.when)
        form.addRow("Hint", self.hint)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok
                                             | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.name.setMinimumWidth(300)

    def entry(self):
        return library.field_entry({"name": self.name.text(), "when": self.when.currentData(),
                                    "hint": self.hint.text()})


class NotesView(QtWidgets.QScrollArea):
    """Everything the reader writes about a subject. `changed` on every edit; `collect` puts it in the notes."""

    changed = QtCore.Signal()
    jump = QtCore.Signal(str, float)          # recording key, time
    config_changed = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.notes = None
        self.subject = None
        self.config = None
        self.root = None
        self._loading = False
        body = QtWidgets.QWidget()
        column = QtWidgets.QVBoxLayout(body)
        column.setContentsMargins(0, 6, 6, 6)
        column.setSpacing(8)

        about = QtWidgets.QGroupBox("Subject")
        form = QtWidgets.QFormLayout(about)
        form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        self.name = QtWidgets.QLineEdit()
        self.status = NoScrollComboBox()
        self.reason = QtWidgets.QLineEdit()
        self.reason.setPlaceholderText("Why the status was set by hand")
        form.addRow("Display name", self.name)
        form.addRow("Status", self.status)
        form.addRow("Reason", self.reason)
        column.addWidget(about)

        tags = QtWidgets.QGroupBox("Tags")
        self.tag_row = WrapRow(spacing=6)
        tags_box = QtWidgets.QVBoxLayout(tags)
        tags_box.addLayout(self.tag_row)
        column.addWidget(tags)

        fields = QtWidgets.QGroupBox("Tests and scores")
        self.fields_form = QtWidgets.QFormLayout()
        self.fields_form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        fields_box = QtWidgets.QVBoxLayout(fields)
        fields_box.addLayout(self.fields_form)
        add_field = put(QtWidgets.QPushButton(), "plus", "Add field")
        add_field.setToolTip("A field every subject of this library gets: a test before the session, "
                                "a question after it, anything your study records")
        add_field.clicked.connect(self._add_field)
        fields_box.addWidget(add_field, 0, QtCore.Qt.AlignmentFlag.AlignLeft)
        column.addWidget(fields)

        note = QtWidgets.QGroupBox("Note")
        self.text = look(QtWidgets.QPlainTextEdit(), TEXT_BOX)
        self.text.setMinimumHeight(90)
        QtWidgets.QVBoxLayout(note).addWidget(self.text)
        column.addWidget(note)

        times = QtWidgets.QGroupBox("Time notes")
        times_box = QtWidgets.QVBoxLayout(times)
        self.time_list = QtWidgets.QTreeWidget()
        self.time_list.setHeaderLabels(["Time", "Tag", "Note", "Recording"])
        self.time_list.setRootIsDecorated(False)
        self.time_list.setMinimumHeight(140)
        self.time_list.itemDoubleClicked.connect(self._time_clicked)
        times_box.addWidget(self.time_list)
        remove = put(QtWidgets.QPushButton(), "trash-2", "Remove selected")
        remove.clicked.connect(self._remove_time_note)
        hint = subtle("Double click a row to see it in the signal. Ctrl+N adds one at the cursor.")
        row = QtWidgets.QHBoxLayout()
        row.addWidget(hint, 1)
        row.addWidget(remove)
        times_box.addLayout(row)
        column.addWidget(times)
        column.addStretch(1)
        self.setWidget(body)

        self.name.textEdited.connect(self._edited)
        self.reason.textEdited.connect(self._edited)
        self.status.currentIndexChanged.connect(self._edited)
        self.text.textChanged.connect(self._edited)
        self._field_edits = {}
        self._tag_buttons = {}

    def _edited(self, *_):
        if not self._loading:
            self.changed.emit()

    def load(self, root, subject, notes, config):
        self._loading = True
        self.root, self.subject, self.notes, self.config = root, subject, notes, config
        self.name.setText(notes.name)
        self.name.setPlaceholderText(subject.name or subject.code)
        self.status.clear()
        self.status.addItem("As the data says ({})".format(subject.status), "")
        for status in config["statuses"]:
            self.status.addItem(status, status)
        if notes.status and self.status.findData(notes.status) < 0:
            self.status.addItem(notes.status, notes.status)
        self.status.setCurrentIndex(max(0, self.status.findData(notes.status)))
        self.reason.setText(notes.reason)
        self.text.setPlainText(notes.text)
        self._fill_tags()
        self._fill_fields()
        self.fill_time_notes()
        self._loading = False

    def _fill_tags(self):
        while self.tag_row.count():
            item = self.tag_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._tag_buttons = {}
        for tag in list(dict.fromkeys(self.config["tags"] + self.notes.tags)):
            button = QtWidgets.QPushButton(tag)
            button.setCheckable(True)
            button.setChecked(tag in self.notes.tags)
            button.toggled.connect(self._edited)
            self._tag_buttons[tag] = button
            self.tag_row.add(button)
        add = put(QtWidgets.QToolButton(), "plus", "")
        add.setToolTip("New tag for this library")
        add.clicked.connect(self._add_tag)
        self.tag_row.add(add)

    def _fill_fields(self):
        while self.fields_form.rowCount():
            self.fields_form.removeRow(0)
        self._field_edits = {}
        defined = {f["name"]: f for f in self.config["fields"]}
        extra = [{"name": k, "when": "other", "hint": ""} for k in self.notes.fields if k not in defined]
        entries = list(defined.values()) + extra
        for when, title in library.WHEN:
            group = [f for f in entries if f["when"] == when]
            if not group:
                continue
            heading = look(QtWidgets.QLabel(title.upper()), TITLE + " padding-top: 4px;")
            self.fields_form.addRow(heading)
            for entry in group:
                edit = QtWidgets.QLineEdit(self.notes.fields.get(entry["name"], ""))
                edit.setPlaceholderText(entry["hint"])
                edit.textEdited.connect(self._edited)
                self._field_edits[entry["name"]] = edit
                self.fields_form.addRow(entry["name"], edit)
        if not self._field_edits:
            self.fields_form.addRow(subtle("No fields yet. Add the tests and scores your study takes before or "
                                           "after the session, e.g. a cognitive test score."))

    def fill_time_notes(self):
        self.time_list.clear()
        for note in self.notes.time_notes if self.notes else ():
            item = QtWidgets.QTreeWidgetItem([fmt_time(note.t_s), note.tag, note.text,
                                              note.recording or "every recording"])
            item.setData(0, QtCore.Qt.ItemDataRole.UserRole, note.id)
            self.time_list.addTopLevelItem(item)
        for i in range(3):
            self.time_list.resizeColumnToContents(i)

    def _add_tag(self):
        tag = _ask(self, "New tag", "Tag")
        if tag and tag not in self.config["tags"]:
            self.collect()                    # the row is built again: what is ticked and not saved yet stays
            self.config["tags"].append(tag)
            library.save_config(self.root, self.config)
            self.config_changed.emit()
            self._fill_tags()

    def _add_field(self):
        dialog = FieldDialog(self)
        if not dialog.exec():
            return
        entry = dialog.entry()
        if entry and entry["name"] not in {f["name"] for f in self.config["fields"]}:
            self.collect()
            self.config["fields"].append(entry)
            library.save_config(self.root, self.config)
            self.config_changed.emit()
            self._fill_fields()

    def _time_clicked(self, item, _column):
        note_id = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
        note = next((n for n in self.notes.time_notes if n.id == note_id), None)
        if note:
            self.jump.emit(note.recording, note.t_s)

    def _remove_time_note(self):
        item = self.time_list.currentItem()
        if item is None:
            return
        self.notes.remove(item.data(0, QtCore.Qt.ItemDataRole.UserRole))
        self.fill_time_notes()
        self.changed.emit()

    def collect(self):
        """The form's values into the notes object."""
        if self.notes is None:
            return None
        self.notes.name = self.name.text().strip()
        self.notes.status = self.status.currentData() or ""
        self.notes.reason = self.reason.text().strip()
        self.notes.text = self.text.toPlainText().rstrip()
        self.notes.tags = [tag for tag, button in self._tag_buttons.items() if button.isChecked()]
        self.notes.fields = {label: edit.text().strip() for label, edit in self._field_edits.items()
                             if edit.text().strip()}
        return self.notes


class EventsView(QtWidgets.QWidget):
    jump = QtCore.Signal(float)

    def __init__(self):
        super().__init__()
        column = QtWidgets.QVBoxLayout(self)
        column.setContentsMargins(0, 6, 0, 0)
        self.table = QtWidgets.QTreeWidget()
        self.table.setHeaderLabels(["#", "Time", "Event", "Code", "Duration"])
        self.table.setRootIsDecorated(False)
        self.table.itemDoubleClicked.connect(
            lambda item, _c: self.jump.emit(item.data(1, QtCore.Qt.ItemDataRole.UserRole)))
        column.addWidget(self.table)
        self.summary = subtle()
        column.addWidget(self.summary)

    def fill(self, subject, signal):
        self.table.clear()
        if signal is None:
            self.summary.setText("")
            return
        counts = {}
        for i, event in enumerate(signal.events, 1):
            name = library.event_label(subject, event.label)
            counts[name] = counts.get(name, 0) + 1
            item = QtWidgets.QTreeWidgetItem([str(i), fmt_time(event.t_s), name, event.label,
                                              "{:g} s".format(event.duration) if event.duration else ""])
            item.setData(1, QtCore.Qt.ItemDataRole.UserRole, float(event.t_s))
            self.table.addTopLevelItem(item)
        for i in range(5):
            self.table.resizeColumnToContents(i)
        self.summary.setText("  ·  ".join("{} × {}".format(n, name) for name, n in sorted(counts.items()))
                             or "No events in this recording")


class FilesView(QtWidgets.QWidget):
    attach_wanted = QtCore.Signal()

    def __init__(self):
        super().__init__()
        column = QtWidgets.QVBoxLayout(self)
        column.setContentsMargins(0, 6, 0, 0)
        self.model = QtWidgets.QFileSystemModel()
        self.model.setReadOnly(True)
        self.tree = QtWidgets.QTreeView()
        self.tree.setModel(self.model)
        self.tree.setColumnWidth(0, 320)
        self.tree.doubleClicked.connect(self._open)
        column.addWidget(self.tree)
        row = QtWidgets.QHBoxLayout()
        attach = put(QtWidgets.QPushButton(), "plus", "Attach file")
        attach.setToolTip("Copy a file (a form, a test sheet) into this subject's files folder")
        attach.clicked.connect(self.attach_wanted.emit)
        reveal = put(QtWidgets.QPushButton(), "folder-open", "Open folder")
        reveal.clicked.connect(lambda: self.folder and QtGui.QDesktopServices.openUrl(
            QtCore.QUrl.fromLocalFile(str(self.folder))))
        row.addWidget(attach)
        row.addWidget(reveal)
        row.addStretch(1)
        column.addLayout(row)
        self.folder = None

    def show_folder(self, folder):
        self.folder = Path(folder) if folder else None
        if self.folder:
            self.tree.setRootIndex(self.model.setRootPath(str(self.folder)))

    def _open(self, index):
        path = self.model.filePath(index)
        if Path(path).is_file():
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))


class SessionView(QtWidgets.QWidget):
    """The olfactometer's sessions: protocol, odours, the air flow against its target, the device report."""

    def __init__(self):
        super().__init__()
        column = QtWidgets.QVBoxLayout(self)
        column.setContentsMargins(0, 6, 0, 0)
        top = QtWidgets.QHBoxLayout()
        self.session = NoScrollComboBox()
        self.session.currentIndexChanged.connect(self._show)
        top.addWidget(subtle("Session", wrap=False))
        top.addWidget(self.session, 1)
        column.addLayout(top)
        self.facts = QtWidgets.QLabel()
        self.facts.setWordWrap(True)
        self.facts.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        column.addWidget(self.facts)
        split = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        self.flow = pg.PlotWidget()
        self.flow.setBackground(plot_background())
        self.flow.setLabel("left", "Flow", units="L/min")
        self.flow.setLabel("bottom", "Device time", units="s")
        self.legend = self.flow.addLegend(offset=(10, 10), labelTextColor=plot_foreground())
        self.flow.getPlotItem().hideButtons()
        split.addWidget(self.flow)
        self.report = look(QtWidgets.QPlainTextEdit(), TEXT_BOX)
        self.report.setReadOnly(True)
        split.addWidget(self.report)
        split.setSizes([260, 200])
        column.addWidget(split, 1)
        self.sessions = []

    def theme_changed(self):
        repaint_plot(self.flow)
        self.legend.setLabelTextColor(plot_foreground())
        self._show()

    def fill(self, sessions):
        self.sessions = list(sessions)
        self.session.blockSignals(True)
        self.session.clear()
        for s in self.sessions:
            self.session.addItem("{}  ·  {}".format(s.folder.name, s.started or "time not given"))
        self.session.setCurrentIndex(len(self.sessions) - 1)
        self.session.blockSignals(False)
        self._show()

    def _show(self, *_):
        self.flow.clear()
        index = self.session.currentIndex()
        if not (0 <= index < len(self.sessions)):
            self.facts.setText("")
            self.report.setPlainText("")
            return
        s = self.sessions[index]
        odours = ", ".join("{} {}".format(k, v) for k, v in sorted(s.odours.items(), key=lambda kv: kv[0]))
        steps = s.protocol.get("steps") or []
        lines = [("Protocol", s.protocol_name), ("Started", s.started), ("Odours", odours),
                 ("Steps", str(len(steps)) if steps else ""), ("Loops", str(s.protocol.get("loops", ""))),
                 ("Start delay", "{} s".format(s.protocol["start_delay"]) if "start_delay" in s.protocol else ""),
                 ("Odour time", "{:g} s".format(olfactometer.odour_duration(s)) if steps else ""),
                 ("Device report", s.report_status)]
        self.facts.setText("<br>".join("<span style='color:{}'>{}</span>&nbsp;&nbsp;{}".format(
            color("subtle"), k, html.escape(str(v))) for k, v in lines if v))
        t, flow, target = olfactometer.read_flow(s.flow_csv)
        if t:
            self.flow.plot(t, target, pen=pg.mkPen(color("subtle"), width=1, style=QtCore.Qt.PenStyle.DashLine),
                           name="Target")
            self.flow.plot(t, flow, pen=pg.mkPen(color("accent"), width=1.4), name="Measured")
        self.report.setPlainText(olfactometer.clean_report(s.report) or "No device report in this session.")
