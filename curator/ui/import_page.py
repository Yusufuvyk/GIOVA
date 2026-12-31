"""Import: mixed folders, files and ZIP archives in, one folder per subject out. Preview first, then place.

The sources are raw data: they are read, and nothing is written into them. Only Move, chosen by hand and
asked about, takes files out of them.
"""
import filecmp
from pathlib import Path

from pyqtgraph.Qt import QtCore, QtWidgets

from eeg.ui.widgets import ElidedLabel, WrapRow

from ..core import intake, library
from . import jobs
from .icons import only, put
from .look import SUBTLE, LongComboBox, look, paint_hint, subtle
from .preferences import set_setting, setting
from .trace import SignalTrace

RULES = (("From the file name (first part, e.g. 02 in 02_rest.edf)", intake.BY_NAME),
         ("From the folder holding the file", intake.BY_FOLDER),
         ("From a pattern", intake.BY_PATTERN))
COLUMNS = ("Item", "What it is", "Subject", "Goes to", "State", "Subject found by")


def _many(n, word):
    return "{} {}{}".format(n, word, "" if n == 1 else "s")


def inside_a_source(target, sources):
    """The source that would be written into if `target` became the library, or None. A folder that is a
    library already is no raw data: loose files in it can be sorted where they are."""
    target = Path(target).resolve()
    if (target / library.CONFIG).is_file():
        return None
    for source in sources:
        folder = Path(source).resolve()
        folder = folder if folder.is_dir() else folder.parent
        if target == folder or target.is_relative_to(folder):
            return Path(source)
    return None


def namesakes(plan):
    """Files that share their place in the library, and their size, with a file of other content.

    intake.apply takes the same name and size for the same file: it skips the second one, and with Move it
    deletes it. Recordings of one length do have one size, so they are compared here before anything is placed.
    """
    placed, out = {}, []
    for row in plan.rows:
        dest = plan.destination(row)
        first = row.item.paths[0]
        pairs = ([(p, dest / p.relative_to(first)) for p in sorted(first.rglob("*")) if p.is_file()]
                 if row.item.folder else [(p, dest.parent / p.name) for p in row.item.paths])
        for source, target in pairs:
            rivals = placed.setdefault(str(target).lower(), [target] if target.is_file() else [])
            for rival in rivals:
                if (rival.resolve() != source.resolve() and rival.stat().st_size == source.stat().st_size
                        and not filecmp.cmp(rival, source, shallow=False)):
                    out.append(source)
                    break
            rivals.append(source)
    return out


def place(plan, move, log, progress):
    """intake.apply, and a word about each file it would take for one that is there already."""
    log("Comparing files of the same name")
    left_out = namesakes(plan)
    if move and left_out:
        raise ValueError("Nothing was moved: {} has the name and size of another file but not its content. "
                         "Give it another subject, or copy.".format(left_out[0].name))
    report = intake.apply(plan, move, log, progress)
    report.errors += ["{}: another file with this name and size is there, not placed".format(p.name)
                      for p in left_out]
    return report


class SourceList(QtWidgets.QListWidget):
    """The sources; folders, files and ZIPs can be dropped on it."""

    HINT = "Drop folders, files or ZIP archives here, mixed and in any order."
    dropped = QtCore.Signal(list)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setMinimumHeight(90)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.count():
            paint_hint(self, self.HINT)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    dragMoveEvent = dragEnterEvent

    def dropEvent(self, event):
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.dropped.emit(paths)
            event.acceptProposedAction()


class PlanTable(QtWidgets.QTableWidget):
    HINT = ("Preview shows what was found, whose it is and where each file goes. "
            "Nothing is copied before you press Import.")

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.rowCount():
            paint_hint(self, self.HINT)


class ImportPage(QtWidgets.QWidget):
    #: the library has been filled; open it
    imported = QtCore.Signal(Path)
    status_changed = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.sources = []
        self.plan = None
        self.job = None
        self.placing = False            # True while files are being copied or moved
        self.done_so_far = (0, 0)
        self._own_target = ""           # the folder set_target wrote, until another one is typed
        self._build()

    def _build(self):
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 10)
        outer.setSpacing(8)

        top = QtWidgets.QHBoxLayout()
        top.setSpacing(12)
        self.sources_box = QtWidgets.QGroupBox("Sources")
        column = QtWidgets.QVBoxLayout(self.sources_box)
        self.list = SourceList()
        self.list.dropped.connect(self.add_sources)
        column.addWidget(self.list)
        row = WrapRow(spacing=6)
        add_folder = put(QtWidgets.QPushButton(), "folder-open", "Add folder")
        add_folder.clicked.connect(self._pick_folder)
        add_files = put(QtWidgets.QPushButton(), "archive", "Add files or ZIP")
        add_files.clicked.connect(self._pick_files)
        self.clear_button = put(QtWidgets.QPushButton(), "x", "Clear")
        self.clear_button.clicked.connect(self._clear)
        for button in (add_folder, add_files, self.clear_button):
            row.add(button)
        column.addLayout(row)
        top.addWidget(self.sources_box, 3)

        self.where_box = QtWidgets.QGroupBox("Library")
        form = QtWidgets.QFormLayout(self.where_box)
        form.setRowWrapPolicy(QtWidgets.QFormLayout.RowWrapPolicy.WrapLongRows)
        target_row = QtWidgets.QHBoxLayout()
        self.target = QtWidgets.QLineEdit()
        self.target.setPlaceholderText("The folder that holds one folder per subject")
        self.target.textEdited.connect(self._stale)
        choose = put(QtWidgets.QPushButton(), "folder", "Choose")
        choose.clicked.connect(self._pick_target)
        target_row.addWidget(self.target, 1)
        target_row.addWidget(choose)
        form.addRow("Folder", target_row)
        self.copy = QtWidgets.QRadioButton("Copy, keep the originals")
        self.move = QtWidgets.QRadioButton("Move")
        self.move.setToolTip("Files inside ZIP archives are always copied; the archives are never changed")
        (self.copy if setting("import/copy") else self.move).setChecked(True)
        mode = QtWidgets.QHBoxLayout()
        mode.addWidget(self.copy)
        mode.addWidget(self.move)
        mode.addStretch(1)
        form.addRow("Files", mode)
        self.rule = LongComboBox()
        for text, value in RULES:
            self.rule.addItem(text, value)
        self.rule.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.rule.setMinimumContentsLength(12)
        self.rule.setCurrentIndex(max(0, self.rule.findData(setting("import/rule"))))
        self.rule.currentIndexChanged.connect(self._rule_changed)
        form.addRow("Subject", self.rule)
        self.pattern = QtWidgets.QLineEdit(setting("import/pattern"))
        self.pattern.setPlaceholderText(r"e.g. ^(S\d+) for S001R01.edf, or sub-(\w+)")
        self.pattern.setToolTip("A regular expression matched on the file name; its first group is the code")
        self.pattern.textEdited.connect(self._stale)
        form.addRow("Pattern", self.pattern)
        form.addRow(subtle("BIDS names (sub-01_...) and a device's own session files are always read first."))
        top.addWidget(self.where_box, 4)
        outer.addLayout(top)

        actions = QtWidgets.QHBoxLayout()
        self.preview_button = put(QtWidgets.QPushButton(), "search", "Preview", primary=True)
        self.preview_button.clicked.connect(self.preview)
        self.import_button = put(QtWidgets.QPushButton(), "import", "Import")
        self.import_button.setEnabled(False)
        self.import_button.clicked.connect(self.run)
        self.stop_button = only(QtWidgets.QToolButton(), "square", "Stop", more="Ends after the file in hand")
        self.stop_button.clicked.connect(self.stop)
        self.stop_button.hide()
        self.busy = SignalTrace(height=22)
        self.busy.setMinimumWidth(40)
        self.busy.setMaximumWidth(200)
        self.summary = look(ElidedLabel(""), SUBTLE)
        actions.addWidget(self.preview_button)
        actions.addWidget(self.import_button)
        actions.addWidget(self.stop_button)
        actions.addWidget(self.busy, 1)
        actions.addWidget(self.summary, 4)
        outer.addLayout(actions)

        self.table = PlanTable(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.horizontalHeader().setDefaultAlignment(QtCore.Qt.AlignmentFlag.AlignLeft
                                                          | QtCore.Qt.AlignmentFlag.AlignVCenter)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.DoubleClicked
                                   | QtWidgets.QAbstractItemView.EditTrigger.EditKeyPressed)
        self.table.itemChanged.connect(self._subject_edited)
        outer.addWidget(self.table, 1)
        self.edit_hint = subtle("Double click a subject to change it; clear it to leave the item unsorted.")
        self.edit_hint.hide()
        outer.addWidget(self.edit_hint)
        self._rule_changed()

    # ------------------------------------------------------------------ sources

    @property
    def working(self):
        return self.job is not None

    def add_sources(self, paths):
        """More sources; not while the ones there are being read or placed."""
        if self.working:
            self.status_changed.emit("Curator is still working on the sources before")
            return False
        for path in paths:
            path = Path(path)
            if path not in self.sources:
                self.sources.append(path)
                kind = "folder" if path.is_dir() else "ZIP" if path.suffix.lower() == ".zip" else "file"
                self.list.addItem("{}    {}".format(path, kind))
        self._stale()
        return True

    def _pick_folder(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Add a folder")
        if folder:
            self.add_sources([folder])

    def _pick_files(self):
        files, _ = QtWidgets.QFileDialog.getOpenFileNames(self, "Add files or ZIP archives")
        if files:
            self.add_sources(files)

    def _clear(self):
        self.sources = []
        self.list.clear()
        self._stale()

    def _pick_target(self):
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Choose the library folder", self.target.text())
        if folder:
            self.target.setText(folder)
            self._stale()

    def set_target(self, folder):
        """The open library as the place to import into, unless another folder was chosen here."""
        if folder and not self.working and self.target.text() in ("", self._own_target):
            if str(folder) != self.target.text():
                self.target.setText(str(folder))
                self._stale()
            self._own_target = str(folder)

    def _rule_changed(self, *_):
        self.pattern.setEnabled(self.rule.currentData() == intake.BY_PATTERN)
        self._stale()

    def _stale(self, *_):
        self._drop_plan()
        self.summary.setText("")

    def _drop_plan(self):
        if self.plan is not None:
            self.plan.close()
            self.plan = None
        self.table.setRowCount(0)
        self.edit_hint.hide()
        self.import_button.setEnabled(False)

    # ------------------------------------------------------------------ preview and import

    def _rule(self):
        return intake.Rule(self.rule.currentData(), self.pattern.text().strip())

    def preview(self):
        target = self.target.text().strip()
        if not self.sources:
            self.summary.setText("Add at least one source first.")
            return
        if not target:
            self.summary.setText("Choose the library folder first.")
            return
        if inside_a_source(target, self.sources) is not None:
            self.summary.setText("The library folder lies inside a source. Choose one outside it, so the raw data "
                                 "stays as it is.")
            return
        rule = self._rule()
        if rule.mode == intake.BY_PATTERN:
            try:
                rule.compiled()
            except Exception as exc:
                self.summary.setText("The pattern is not a valid regular expression: {}".format(exc))
                return
        set_setting("import/rule", rule.mode)
        set_setting("import/pattern", rule.pattern)
        self._stale()
        sources = list(self.sources)
        self._working(True, "Looking through the sources")
        self.job = jobs.start(lambda log, _p: intake.scan(sources, Path(target), rule, log), self._previewed,
                              self._failed, message=self.summary.setText)

    def _working(self, on, text=""):
        """While something runs, nothing here changes what it runs on."""
        if not on:
            self.job, self.placing = None, False
        self.busy.show_progress(0.0, "run" if on else None)
        for widget in (self.preview_button, self.sources_box, self.where_box, self.table):
            widget.setEnabled(not on)
        self.import_button.setEnabled(False)
        self.stop_button.setVisible(on)
        if text:
            self.summary.setText(text)

    def _failed(self, message):
        """A stopped or failed import may have placed some files: the plan shown no longer holds."""
        done, total = self.done_so_far
        if self.placing and total:
            message += " after {} of {}. Preview again to go on.".format(done, _many(total, "item"))
        self._working(False)
        self._drop_plan()
        self.summary.setText(message)

    def _previewed(self, plan):
        self._working(False)
        self.plan = plan
        self._fill_table()
        self.import_button.setEnabled(bool(plan.rows))

    def _fill_table(self):
        plan = self.plan
        self.table.blockSignals(True)
        self.table.setRowCount(len(plan.rows))
        for i, row in enumerate(plan.rows):
            dest = plan.destination(row).relative_to(plan.library)
            values = (row.item.name + (" (+{})".format(len(row.item.paths) - 1) if len(row.item.paths) > 1 else ""),
                      row.item.source, row.item.subject, dest.parent.as_posix() + "/", row.state, row.item.how)
            for c, value in enumerate(values):
                cell = QtWidgets.QTableWidgetItem(value)
                if c != 2:
                    cell.setFlags(cell.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                if c == 2 and not value:
                    cell.setForeground(QtWidgets.QApplication.palette().placeholderText())
                    cell.setToolTip("No subject: goes to _unsorted")
                self.table.setItem(i, c, cell)
        self.table.blockSignals(False)
        self.table.resizeColumnsToContents()
        for c in range(len(COLUMNS) - 1):
            self.table.setColumnWidth(c, min(self.table.columnWidth(c) + 12, 340))
        self.table.horizontalHeader().setStretchLastSection(True)       # sizing the columns ends it
        self.edit_hint.setVisible(bool(plan.rows))
        parts = [_many(len(plan.rows), "item"), _many(len(plan.subjects()), "subject")]
        if plan.unsorted():
            parts.append("{} unsorted".format(plan.unsorted()))
        if plan.zips:
            parts.append("{} opened".format(_many(plan.zips, "ZIP archive")))
        if plan.errors:
            parts.append("{}: {}".format(_many(len(plan.errors), "problem"), "; ".join(plan.errors[:3])))
        self.summary.setText("  ·  ".join(parts) if plan.rows else "Nothing to import was found.")

    def _subject_edited(self, cell):
        if self.plan is None or cell.column() != 2:
            return
        self.plan.rows[cell.row()].item.subject = cell.text().strip()
        self.plan.rows[cell.row()].item.how = "set by hand"
        intake.preview(self.plan)
        self._fill_table()

    def run(self):
        if self.plan is None or self.working:
            return
        move = self.move.isChecked()
        leaving = sum(1 for row in self.plan.rows if not row.temporary)
        if move and leaving and not self._may_move(leaving):
            return
        set_setting("import/copy", not move)
        plan = self.plan
        self._working(True, "Placing files")
        self.placing, self.done_so_far = True, (0, len(plan.rows))
        self.job = jobs.start(lambda log, progress: place(plan, move, log, progress), self._done,
                              self._failed, message=self.summary.setText, progress=self._progress)

    def _may_move(self, count):
        """Moving takes raw data out of its folder: asked each time."""
        yes = QtWidgets.QMessageBox.StandardButton.Yes
        no = QtWidgets.QMessageBox.StandardButton.No
        return QtWidgets.QMessageBox.question(
            self, "Move", "{} will leave the source folders. Move them?".format(_many(count, "item")),
            yes | no, no) == yes

    def _progress(self, done, total):
        self.done_so_far = (done, total)

    def stop(self):
        if self.job is not None:
            self.job.stop()
            self.summary.setText("Stopping")

    def _done(self, report):
        self._working(False, report.summary() + ("  ·  " + "; ".join(report.errors[:3]) if report.errors else ""))
        filled = self.plan.library
        self._drop_plan()
        self.sources = []
        self.list.clear()
        self.imported.emit(filled)
        self.status_changed.emit("Import done: " + report.summary())
