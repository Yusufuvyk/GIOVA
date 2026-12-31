"""Export: chosen subjects as EDF+ files for GIOVA, with one summary table."""
from pathlib import Path

from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from eeg.ui.fonts import mono
from eeg.ui.widgets import ElidedLabel, NoScrollComboBox

from ..core import export, readers
from . import jobs
from .icons import only, put
from .look import SUBTLE, TEXT_BOX, look, subtle
from .trace import SignalTrace

#: how the EDF+ files written here sign themselves (core/export.py, the header's recording field)
SIGNED = b"GIOVA_Curator"


def export_folder(root):
    """Where a library is exported to unless another folder is chosen: beside it, not in it."""
    root = Path(root)
    return root.parent / (root.name + "_for_GIOVA")


def foreign_recording(folder):
    """A recording in `folder` that was not written here, or None: a folder of raw data is not exported into."""
    folder = Path(folder)
    for path in sorted(folder.iterdir()) if folder.is_dir() else ():
        if path.is_file() and readers.format_of(path):
            with open(path, "rb") as f:
                if path.suffix.lower() != ".edf" or SIGNED not in f.read(168)[88:]:
                    return path
    return None


class ExportPage(QtWidgets.QWidget):
    status_changed = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.root = None
        self.subjects = []
        self.job = None
        self.placing = False
        self.done_so_far = (0, 0)
        self._own_folder = ""           # the folder set_library wrote, until another one is typed
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 10)
        outer.setSpacing(8)
        row = QtWidgets.QHBoxLayout()
        row.setSpacing(12)
        self.who_box = QtWidgets.QGroupBox("Subjects")
        column = QtWidgets.QVBoxLayout(self.who_box)
        self.list = QtWidgets.QListWidget()
        column.addWidget(self.list)
        buttons = QtWidgets.QHBoxLayout()
        for text, state in (("All", True), ("None", False)):
            button = QtWidgets.QPushButton(text)
            button.clicked.connect(lambda _c=False, s=state: self._check_all(s))
            buttons.addWidget(button)
        buttons.addStretch(1)
        column.addLayout(buttons)
        row.addWidget(self.who_box, 2)

        self.how_box = QtWidgets.QGroupBox("Files")
        form = QtWidgets.QFormLayout(self.how_box)
        form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        folder_row = QtWidgets.QHBoxLayout()
        self.folder = QtWidgets.QLineEdit()
        choose = put(QtWidgets.QPushButton(), "folder", "Choose")
        choose.clicked.connect(self._pick_folder)
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(choose)
        form.addRow("Folder", folder_row)
        self.which = NoScrollComboBox()
        self.which.addItem("The main recording of each subject", export.MAIN)
        self.which.addItem("Every recording", export.EVERY)
        form.addRow("Recordings", self.which)
        self.pseudonymise = QtWidgets.QCheckBox("Leave names out (subject code only)")
        self.pseudonymise.setChecked(True)
        self.time_notes = QtWidgets.QCheckBox("Time notes as annotations")
        self.time_notes.setChecked(True)
        self.summary = QtWidgets.QCheckBox("Summary table (subjects_summary.csv)")
        self.summary.setChecked(True)
        for box in (self.pseudonymise, self.time_notes, self.summary):
            form.addRow("", box)
        form.addRow(subtle("Each recording becomes one EDF+ file with its events and time notes as annotations. "
                           "The library itself is not changed."))
        row.addWidget(self.how_box, 3)
        outer.addLayout(row, 1)

        actions = QtWidgets.QHBoxLayout()
        self.run_button = put(QtWidgets.QPushButton(), "share", "Export", primary=True)
        self.run_button.clicked.connect(self.run)
        self.open_button = put(QtWidgets.QPushButton(), "folder-open", "Open folder")
        self.open_button.clicked.connect(lambda: QtGui.QDesktopServices.openUrl(
            QtCore.QUrl.fromLocalFile(self.folder.text())))
        self.stop_button = only(QtWidgets.QToolButton(), "square", "Stop", more="Ends after the file in hand")
        self.stop_button.clicked.connect(self.stop)
        self.stop_button.hide()
        self.busy = SignalTrace(height=22)
        self.busy.setMinimumWidth(40)
        self.busy.setMaximumWidth(200)
        self.state = look(ElidedLabel(""), SUBTLE)
        actions.addWidget(self.run_button)
        actions.addWidget(self.open_button)
        actions.addWidget(self.stop_button)
        actions.addWidget(self.busy, 1)
        actions.addWidget(self.state, 4)
        outer.addLayout(actions)
        self.log = look(QtWidgets.QPlainTextEdit(), TEXT_BOX)
        self.log.setReadOnly(True)
        self.log.setFont(mono())
        self.log.setMaximumHeight(140)
        self.log.hide()                 # until an export has something to say
        outer.addWidget(self.log)

    @property
    def working(self):
        return self.job is not None

    def set_library(self, root, subjects):
        """The open library's subjects, each chosen unless it was unticked here before."""
        if self.working:
            return
        left_out = {self.subjects[i].code for i in range(self.list.count())
                    if self.list.item(i).checkState() == QtCore.Qt.CheckState.Unchecked} if root == self.root else set()
        self.root, self.subjects = root, list(subjects)
        self.list.clear()
        for subject in self.subjects:
            item = QtWidgets.QListWidgetItem("{}    {} recording{}".format(
                subject.code, len(subject.recordings), "" if len(subject.recordings) == 1 else "s"))
            item.setCheckState(QtCore.Qt.CheckState.Unchecked if subject.code in left_out
                               else QtCore.Qt.CheckState.Checked)
            self.list.addItem(item)
        # the folder follows the library: two libraries in one folder would write over each other's 01.edf
        if root and self.folder.text() in ("", self._own_folder):
            self._own_folder = str(export_folder(root))
            self.folder.setText(self._own_folder)
        self.run_button.setEnabled(bool(self.subjects))
        self.state.setText("" if self.subjects else "Open a library first.")

    def _check_all(self, on):
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(QtCore.Qt.CheckState.Checked if on else QtCore.Qt.CheckState.Unchecked)

    def _pick_folder(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Export into", self.folder.text())
        if folder:
            self.folder.setText(folder)

    def _refused(self, folder):
        """Why nothing is written into `folder`, or ""."""
        if self.root is not None and Path(folder).resolve().is_relative_to(Path(self.root).resolve()):
            return "Choose a folder outside the library."
        foreign = foreign_recording(folder)
        if foreign is not None:
            return "{} in this folder was not written by Curator. Choose another folder.".format(foreign.name)
        return ""

    def run(self):
        chosen = [s for i, s in enumerate(self.subjects)
                  if self.list.item(i).checkState() == QtCore.Qt.CheckState.Checked]
        folder = self.folder.text().strip()
        if not chosen or not folder:
            self.state.setText("Choose subjects and a folder first.")
            return
        refused = self._refused(folder)
        if refused:
            self.state.setText(refused)
            return
        options = export.Options(self.which.currentData(), self.pseudonymise.isChecked(),
                                 self.time_notes.isChecked(), self.summary.isChecked())
        self.log.clear()
        self.log.show()
        self._working(True)
        self.done_so_far = (0, len(chosen))
        self.state.setText("Writing {} subject{}".format(len(chosen), "" if len(chosen) == 1 else "s"))
        self.job = jobs.start(lambda log, progress: export.export(chosen, Path(folder), options, log, progress),
                              self._done, self._failed, message=self.log.appendPlainText, progress=self._progress)

    def _working(self, on):
        if not on:
            self.job = None
        self.placing = on
        self.busy.show_progress(0.0 if on else 1.0, "run" if on else None)
        for widget in (self.run_button, self.who_box, self.how_box):
            widget.setEnabled(not on)
        self.stop_button.setVisible(on)

    def _progress(self, done, total):
        self.done_so_far = (done, total)

    def stop(self):
        if self.job is not None:
            self.job.stop()
            self.state.setText("Stopping")

    def _failed(self, message):
        self._working(False)
        self.state.setText(message)

    def _done(self, report):
        self._working(False)
        self.state.setText(report.text())
        self.status_changed.emit("Export done: " + report.text())
