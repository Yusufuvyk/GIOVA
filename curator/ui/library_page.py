"""The library: subjects down the left, the chosen subject's signal, events, notes and files on the right.

With no library open the page offers to open one, to import, or to try the example, and lists the libraries
used last.
"""
from pathlib import Path

from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from eeg.ui.detach import ResizableSide
from eeg.ui.preferences import user_settings
from eeg.ui.widgets import ElidedLabel, NoScrollComboBox, WrapRow, group

from ..core import export, library, notes as notes_mod
from ..core.profiles import olfactometer
from . import jobs
from .design_view import DesignView
from .export_page import export_folder
from .icons import icon, only, put, set_icon
from .look import CHIP, SUBTLE, TITLE, look, subtle
from .preferences import PREFIX, recent_libraries
from .signal_view import SignalView, fmt_time
from .subject_views import EventsView, FilesView, NotesView, SessionView

GOOD = {"valid", "ready"}
WATCH = {"check again", "incomplete", "sync issue", "stopped as planned"}
BAD = {"exclude"}


def status_role(status):
    """The theme's colour for a status, by role."""
    key = status.lower()
    return "good" if key in GOOD else "warning" if key in WATCH else "bad" if key in BAD else "dim"


class SubjectRow(QtWidgets.QWidget):
    def __init__(self, code, second, status):
        super().__init__()
        row = QtWidgets.QHBoxLayout(self)
        row.setContentsMargins(8, 5, 8, 5)
        row.setSpacing(8)
        dot = QtWidgets.QLabel()
        dot.setFixedSize(8, 8)
        look(dot, "background: {%s}; border-radius: 4px;" % status_role(status))
        dot.setToolTip(status)
        text = QtWidgets.QVBoxLayout()
        text.setSpacing(0)
        text.addWidget(look(ElidedLabel(code), "font-weight: 600; color: {strong};"))
        text.addWidget(look(ElidedLabel(second), SUBTLE))
        row.addWidget(dot, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(text, 1)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents)


def search_text(subject, notes):
    """What the search looks through for one subject."""
    return " ".join([subject.code, subject.name, subject.status, subject.recorded, notes.searchable()]).lower()


class StartView(QtWidgets.QWidget):
    """What the page shows while no library is open."""

    open_wanted = QtCore.Signal()
    import_wanted = QtCore.Signal()
    example_wanted = QtCore.Signal()
    recent_chosen = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        outer = QtWidgets.QVBoxLayout(self)
        outer.setSpacing(6)
        outer.addStretch(2)
        buttons = QtWidgets.QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        self.open_button = put(QtWidgets.QPushButton(), "folder-open", "Open library", primary=True)
        self.open_button.clicked.connect(self.open_wanted.emit)
        self.import_button = put(QtWidgets.QPushButton(), "import", "Import data")
        self.import_button.clicked.connect(self.import_wanted.emit)
        self.example_button = put(QtWidgets.QPushButton(), "play", "Try the example")
        self.example_button.setToolTip("A small made up library in a temporary folder")
        self.example_button.clicked.connect(self.example_wanted.emit)
        for button in (self.open_button, self.import_button, self.example_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        outer.addLayout(buttons)
        drop = subtle("Drop folders or ZIP archives anywhere on this page to import them.")
        drop.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(drop)
        outer.addSpacing(14)
        self.recent_title = look(QtWidgets.QLabel("RECENT"), TITLE)
        self.recent_title.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(self.recent_title)
        self.recent = QtWidgets.QVBoxLayout()
        self.recent.setSpacing(2)
        outer.addLayout(self.recent)
        outer.addStretch(3)
        self.refresh()

    def refresh(self):
        while self.recent.count():
            link = self.recent.takeAt(0).widget()
            if link is not None:
                link.setParent(None)
                link.deleteLater()
        paths = recent_libraries()
        self.recent_title.setVisible(bool(paths))
        for path in paths:
            link = QtWidgets.QPushButton(self.fontMetrics().elidedText(path, QtCore.Qt.TextElideMode.ElideMiddle, 520))
            link.setToolTip(path)
            link.setFlat(True)
            link.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            look(link, "QPushButton {{ border: none; color: {link}; background: transparent; }}"
                       "QPushButton:hover {{ color: {strong}; }}")
            link.clicked.connect(lambda _c=False, p=path: self.recent_chosen.emit(p))
            self.recent.addWidget(link, 0, QtCore.Qt.AlignmentFlag.AlignHCenter)


class TimeNoteDialog(QtWidgets.QDialog):
    def __init__(self, parent, t, tags):
        super().__init__(parent)
        self.setWindowTitle("Time note at {}".format(fmt_time(t)))
        form = QtWidgets.QFormLayout(self)
        self.tag = NoScrollComboBox()
        self.tag.setEditable(True)
        self.tag.addItem("")
        self.tag.addItems(tags)
        self.text = QtWidgets.QLineEdit()
        self.text.setMinimumWidth(320)
        self.whole = QtWidgets.QCheckBox("Show on every recording of this subject")
        form.addRow("Tag", self.tag)
        form.addRow("Note", self.text)
        form.addRow("", self.whole)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok
                                             | QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.text.setFocus()


class LibraryPage(QtWidgets.QWidget):
    status_changed = QtCore.Signal(str)
    #: a recording the user wants to see in GIOVA, by its path
    open_recording = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.root = None
        self.config = dict(library.DEFAULT_CONFIG)
        self.subjects = []
        self.subject = None
        self.notes = None
        self.searchable = {}
        self.dirty = False
        self._waiting_design = None         # a design file asked for while the recording is still being read
        self._build()

    def _build(self):
        side = QtWidgets.QWidget()
        side.setObjectName("subjects")
        side.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
        look(side, "#subjects {{ background: {card}; border-right: 1px solid {line}; }}")
        column = QtWidgets.QVBoxLayout(side)
        column.setContentsMargins(8, 8, 8, 8)
        column.setSpacing(6)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search codes, names, notes")
        self.search.setAccessibleName("Search subjects")
        self.search_icon = self.search.addAction(icon("search", role="subtle"),
                                                 QtWidgets.QLineEdit.ActionPosition.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._fill_list)
        column.addWidget(self.search)
        self.filter = NoScrollComboBox()
        self.filter.setAccessibleName("Status")
        self.filter.currentIndexChanged.connect(self._fill_list)
        column.addWidget(self.filter)
        self.list = QtWidgets.QListWidget()
        look(self.list, "QListWidget {{ border: none; background: transparent; }}"
                        "QListWidget::item {{ border-radius: 6px; }}"
                        "QListWidget::item:hover {{ background: {hover}; }}"
                        "QListWidget::item:selected {{ background: {checked}; }}")
        self.list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(self._chosen)
        column.addWidget(self.list, 1)
        self.count = subtle()
        column.addWidget(self.count)

        main = QtWidgets.QWidget()
        body = QtWidgets.QVBoxLayout(main)
        body.setContentsMargins(12, 6, 12, 8)
        body.setSpacing(4)
        # who, and what the recording is; on a narrow page the states and the buttons go on to a second line
        head = WrapRow(spacing=8)
        words = QtWidgets.QWidget()
        titles = QtWidgets.QVBoxLayout(words)
        titles.setContentsMargins(0, 0, 0, 0)
        titles.setSpacing(0)
        line = QtWidgets.QHBoxLayout()
        line.setSpacing(8)
        self.title = look(QtWidgets.QLabel(""), "font-size: 13pt; font-weight: 600; color: {strong};")
        self.title.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.name = look(ElidedLabel(""), "font-size: 13pt; color: {subtle};")
        line.addWidget(self.title)
        line.addWidget(self.name, 1)
        titles.addLayout(line)
        self.meta = look(ElidedLabel(""), SUBTLE)
        titles.addWidget(self.meta)
        head.add(words, stretch=True)
        self.design_chip = QtWidgets.QPushButton("")
        self.design_chip.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.design_chip.setToolTip("How this recording compares with the experiment's design; click for the details")
        self.design_chip.clicked.connect(lambda: self.tabs.setCurrentWidget(self.design))
        self.status = QtWidgets.QToolButton()
        self.status.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        self.status.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.status_menu = QtWidgets.QMenu(self.status)
        self.status.setMenu(self.status_menu)
        self.note_button = only(QtWidgets.QToolButton(), "pencil", "Write a note")
        self.note_button.clicked.connect(self._write_note)
        self.save_button = only(QtWidgets.QToolButton(), "save", "Save notes", "Ctrl+S")
        self.save_button.clicked.connect(lambda: self.save_notes(quiet=False))
        self.folder_button = only(QtWidgets.QToolButton(), "folder-open", "Open the subject's folder")
        self.folder_button.clicked.connect(self._reveal)
        self.giova_button = only(QtWidgets.QToolButton(), "workflow", "Open the recording in the Workbench",
                                 "Ctrl+Return")
        self.giova_button.clicked.connect(self.open_in_giova)
        head.add(group(self.design_chip, self.status, spacing=6))
        head.add(group(self.note_button, self.save_button, self.folder_button, self.giova_button, spacing=2))
        body.addLayout(head)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setDocumentMode(True)
        self.signal = SignalView()
        self.events = EventsView()
        self.notes_view = NotesView()
        self.files = FilesView()
        self.session = SessionView()
        self.design = DesignView()
        self.tabs.addTab(self.signal, "Signal")
        self.tabs.addTab(self.design, "Design")
        self.tabs.addTab(self.events, "Events")
        self.tabs.addTab(self.notes_view, "Notes")
        self.tabs.addTab(self.files, "Files")
        self.session_index = self.tabs.addTab(self.session, "Session")
        body.addWidget(self.tabs, 1)
        self.empty = subtle("Choose a subject on the left.")
        self.empty.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.stack = QtWidgets.QStackedWidget()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(main)
        self.split = ResizableSide(PREFIX + "side", user_settings())
        self.split.add_side(side, "subjects", 230, minimum=170, maximum=460)
        self.split.add_main(self.stack)
        self.start = StartView()
        self.whole = QtWidgets.QStackedWidget()
        self.whole.addWidget(self.start)
        self.whole.addWidget(self.split)
        column = QtWidgets.QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.whole)

        self.signal.note_wanted.connect(self.add_time_note)
        self.signal.loaded.connect(self._recording_loaded)
        self.design.jump.connect(self._jump_to_event)
        self.design.changed.connect(self._design_changed)
        self.design.said.connect(self.status_changed.emit)
        self.notes_view.changed.connect(self._mark_dirty)
        self.notes_view.jump.connect(self._jump_to_note)
        self.events.jump.connect(self._jump_to_event)
        self.files.attach_wanted.connect(self._attach)
        for keys, action in (("Ctrl+S", lambda: self.save_notes(quiet=False)),
                             ("Ctrl+N", lambda: self.add_time_note(self.signal.cursor_t)),
                             ("Alt+Left", lambda: self.signal.step_event(-1)),
                             ("Alt+Right", lambda: self.signal.step_event(1)),
                             ("Ctrl+F", lambda: self.search.setFocus()),
                             ("Ctrl+Return", self.open_in_giova)):
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(keys), self)
            # not while another part of the window (Anitta's message box) has the keyboard
            shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)

    # ------------------------------------------------------------------ library

    def open(self, root):
        """Show the library at `root`: how many subjects it has, or None when the notes before were not saved."""
        if not self.save_notes(quiet=True):
            return None
        self.root = Path(root)
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.CursorShape.WaitCursor)
        try:
            self.config = library.load_config(self.root)
            self.subjects = library.scan_library(self.root)
            self.searchable = {s.code: search_text(s, notes_mod.load(s.folder))
                               for s in self.subjects}
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.whole.setCurrentWidget(self.split)
        statuses = sorted({notes_mod.load(s.folder).status or s.status for s in self.subjects})
        self.filter.blockSignals(True)
        self.filter.clear()
        self.filter.addItem("Every status", "")
        for status in statuses:
            self.filter.addItem(status, status)
        self.filter.blockSignals(False)
        self.subject = None
        self._fill_list()
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.stack.setCurrentIndex(0)
            self.empty.setText("No subjects in this folder yet. Import brings recordings in.")
        return len(self.subjects)

    def _effective_status(self, subject):
        return notes_mod.load(subject.folder).status or subject.status

    def _fill_list(self, *_):
        query = self.search.text().strip().lower()
        wanted = self.filter.currentData() or ""
        current = self.subject.code if self.subject else None
        self.list.blockSignals(True)
        self.list.clear()
        for subject in self.subjects:
            status = self._effective_status(subject)
            if wanted and status != wanted:
                continue
            if query and query not in self.searchable.get(subject.code, ""):
                continue
            name = notes_mod.load(subject.folder).name or subject.name
            second = "  ·  ".join(x for x in (name, subject.recorded[:10]) if x) or "{} recording{}".format(
                len(subject.recordings), "" if len(subject.recordings) == 1 else "s")
            item = QtWidgets.QListWidgetItem()
            item.setData(QtCore.Qt.ItemDataRole.UserRole, subject.code)
            row = SubjectRow(subject.code, second, status)
            item.setSizeHint(QtCore.QSize(200, 46))
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
            if subject.code == current:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        unsorted = library.unsorted_count(self.root) if self.root else 0
        text = "{} subject{}".format(len(self.subjects), "" if len(self.subjects) == 1 else "s")
        if unsorted:
            text += "  ·  {} unsorted".format(unsorted)
        self.count.setText(text)

    def _chosen(self, item, _previous=None):
        if item is None:
            return
        code = item.data(QtCore.Qt.ItemDataRole.UserRole)
        if not self.save_notes(quiet=True) and code != self.subject.code:
            self._fill_list()                # unsaved notes stay on screen: back to their subject
            return
        subject = next((s for s in self.subjects if s.code == code), None)
        if subject is None:
            return
        self.subject = subject
        self.notes = notes_mod.load(subject.folder)
        self.dirty = False
        self.stack.setCurrentIndex(1)
        self._show_header()
        self.notes_view.load(self.root, subject, self.notes, self.config)
        self.files.show_folder(subject.folder)
        sessions = subject.profiles.get(olfactometer.Olfactometer.key) or []
        self.tabs.setTabVisible(self.session_index, bool(sessions))
        if sessions:
            self.session.fill(sessions)
        self.events.fill(subject, None)
        self.design.set_design(self.config.get("design") or {})
        self.design.show_recording(subject, None, sessions)
        self._show_design()
        self.signal.set_subject(subject, self.notes)

    def hideEvent(self, event):
        """Another page in front: nothing plays on unseen, and the notes are on the disk."""
        super().hideEvent(event)
        self.signal.pause()
        self.save_notes(quiet=True)

    def theme_changed(self):
        """What is drawn in the theme's colours without a stylesheet."""
        self.search_icon.setIcon(icon("search", role="subtle"))
        self.signal.theme_changed()
        self.session.theme_changed()
        self.design.refresh()

    def _recording_loaded(self, signal):
        self.events.fill(self.subject, signal)
        sessions = self.subject.profiles.get(olfactometer.Olfactometer.key) or [] if self.subject else []
        self.design.show_recording(self.subject, signal, sessions)
        self._show_design()
        if self._waiting_design is not None:
            path, self._waiting_design = self._waiting_design, None
            QtCore.QTimer.singleShot(0, self, lambda: self.load_design(path))

    def load_design(self, path):
        """The design in the file `path` (Anitta's design.json, another library's curator.json) in the design
        editor, for this library. The editor offers the codes of the recording, so that is read first."""
        if self.root is None:
            self.status_changed.emit("Open the library that this design belongs to first")
            return False
        self.tabs.setCurrentWidget(self.design)
        if self.signal.reading:
            self._waiting_design = path
            return True
        return self.design.load_file(path)

    def _show_design(self):
        """The header's design badge and the warning marks on the signal follow the check."""
        report = self.design.report
        if self.design.design.empty:
            text, tone = "No design", "dim"
        elif self.design.signal is None:
            text, tone = "Design", "dim"
        else:
            n = report.differences
            text = "Design matches" if n == 0 else "Design: {} difference{}".format(n, "" if n == 1 else "s")
            tone = "good" if n == 0 else "warning"
        self.design_chip.setText(text)
        look(self.design_chip, "QPushButton {{ color: {%s}; border: 1px solid {%s}; %s }}" % (tone, tone, CHIP))
        self.signal.set_flagged(report.flagged_times)

    def _design_changed(self, raw):
        self.config["design"] = raw
        library.save_config(self.root, self.config)
        self._show_design()
        self.status_changed.emit("Design saved for the whole library")

    def _set_status(self, status):
        if self.subject is None:
            return
        self.notes_view.collect()
        if status and status != (self.notes.status or ""):
            reason, ok = QtWidgets.QInputDialog.getText(self, "Status {}".format(status),
                                                        "Why (optional, kept with the notes)",
                                                        text=self.notes.reason)
            if not ok:
                return
            self.notes.reason = reason.strip()
        elif not status:
            self.notes.reason = ""
        self.notes.status = status
        # the Notes tab first: saving reads its fields, and would put the status shown there before back
        self.notes_view.load(self.root, self.subject, self.notes, self.config)
        self.dirty = True
        self.save_notes(quiet=True)

    def _write_note(self):
        self.tabs.setCurrentWidget(self.notes_view)
        self.notes_view.text.setFocus()
        self.notes_view.ensureWidgetVisible(self.notes_view.text)

    def _show_header(self):
        s = self.subject
        self.title.setText(s.code)
        self.name.setText(self.notes.name or s.name)
        facts = [s.recorded, fmt_time(s.duration_s) if s.duration_s else "",
                 "{} recording{}".format(len(s.recordings), "" if len(s.recordings) == 1 else "s")]
        facts += ["{} {}".format(k, v) for k, v in s.details]
        self.meta.setText("  ·  ".join(x for x in facts if x))
        status = self.notes.status or s.status
        self.status.setText(status + "  ▾")
        self.status_menu.clear()
        auto = self.status_menu.addAction("As the data says ({})".format(s.status))
        auto.triggered.connect(lambda: self._set_status(""))
        self.status_menu.addSeparator()
        for choice in self.config["statuses"]:
            action = self.status_menu.addAction(choice)
            action.setCheckable(True)
            action.setChecked(choice == self.notes.status)
            action.triggered.connect(lambda _c=False, v=choice: self._set_status(v))
        self.status.setToolTip("Set by hand: {}".format(self.notes.reason) if self.notes.status and self.notes.reason
                               else "Set by hand" if self.notes.status else "As the data says")
        look(self.status, "QToolButton {{ color: {%s}; border: 1px solid {%s}; %s }}"
                          "QToolButton::menu-indicator {{ image: none; }}" % (
                              (status_role(status),) * 2 + (CHIP,)))
        self._dirty_mark()

    # ------------------------------------------------------------------ notes

    def _mark_dirty(self):
        self.dirty = True
        self._dirty_mark()

    def _dirty_mark(self):
        set_icon(self.save_button, "save", role="accent" if self.dirty else "text")
        self.save_button.setToolTip("Save notes (Ctrl+S)" + ("\nUnsaved changes" if self.dirty else ""))

    def save_notes(self, quiet=True):
        """False when there was something to save and it could not be (a drive taken out); it stays unsaved."""
        if self.subject is None or self.notes is None:
            return True
        if not self.dirty and quiet:
            return True
        self.notes_view.collect()
        try:
            notes_mod.save(self.subject.folder, self.notes)
        except OSError as exc:
            self.status_changed.emit("The notes for {} could not be saved: {}".format(
                self.subject.code, exc.strerror or exc))
            return False
        self.searchable[self.subject.code] = search_text(self.subject, self.notes)
        self.dirty = False
        self._show_header()
        self._refresh_row()
        self.status_changed.emit("Notes saved for {}".format(self.subject.code))
        return True

    def _refresh_row(self):
        item = self.list.currentItem()
        if item is None or self.subject is None:
            return
        name = self.notes.name or self.subject.name
        second = "  ·  ".join(x for x in (name, self.subject.recorded[:10]) if x)
        self.list.setItemWidget(item, SubjectRow(self.subject.code, second, self.notes.status or self.subject.status))

    def add_time_note(self, t):
        if self.subject is None or self.signal.signal is None:
            return
        dialog = TimeNoteDialog(self, t, self.config["tags"])
        if not dialog.exec():
            return
        text, tag = dialog.text.text().strip(), dialog.tag.currentText().strip()
        if not (text or tag):
            return
        self.notes_view.collect()
        self.notes.add(t, text, tag, "" if dialog.whole.isChecked() else self.signal.current_key())
        self.dirty = True
        self.save_notes(quiet=True)
        self.notes_view.fill_time_notes()
        self.signal.set_notes(self.notes)

    def _jump_to_note(self, key, t):
        if key and key != self.signal.current_key():
            for i in range(self.signal.recording.count()):
                rec = self.signal.recording.itemData(i)
                if rec.path.relative_to(self.subject.folder).as_posix() == key:
                    self.signal.recording.setCurrentIndex(i)
                    QtCore.QTimer.singleShot(0, lambda: self._jump_when_ready(t))
                    break
        else:
            self._jump_when_ready(t)
        self.tabs.setCurrentWidget(self.signal)

    def _jump_when_ready(self, t, tries=40):
        if self.signal.signal is None and tries:
            QtCore.QTimer.singleShot(100, lambda: self._jump_when_ready(t, tries - 1))
            return
        self.signal.jump(t)

    def _jump_to_event(self, t):
        self.tabs.setCurrentWidget(self.signal)
        self.signal.jump(t)

    def _attach(self):
        if self.subject is None:
            return
        paths, _ = QtWidgets.QFileDialog.getOpenFileNames(self, "Attach files to {}".format(self.subject.code))
        for path in paths:
            notes_mod.attach(self.subject.folder, Path(path))
        if paths:
            self.status_changed.emit("{} file{} attached".format(len(paths), "" if len(paths) == 1 else "s"))

    def _reveal(self):
        if self.subject is not None:
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.subject.folder)))

    # ------------------------------------------------------------------ GIOVA

    def open_in_giova(self):
        """The recording shown, to GIOVA. A format GIOVA does not read goes as EDF+, as Export writes it."""
        rec = self.signal.recording.currentData()
        if rec is None or self.subject is None:
            self.status_changed.emit("Choose a recording first")
            return
        from eeg.core.config import RECORDING_SUFFIXES
        if rec.path.suffix.lower() in RECORDING_SUFFIXES:
            self.open_recording.emit(str(rec.path))
        elif self.signal.signal is None:
            self.status_changed.emit("The recording is still being read")
        else:
            self._open_as_edf(self.subject, rec, self.signal.signal)

    def _open_as_edf(self, subject, rec, signal):
        target = export_folder(self.root) / "{}_{}.edf".format(
            export.ascii_text(subject.code, True) or "subject", export.ascii_text(rec.path.stem, True))
        yes = QtWidgets.QMessageBox.StandardButton.Yes
        no = QtWidgets.QMessageBox.StandardButton.No
        if QtWidgets.QMessageBox.question(
                self, "Open in the Workbench", "GIOVA does not read {} files. Write this recording as EDF+ and open "
                "that?\n{}".format(rec.format, target), yes | no, yes) != yes:
            return
        self.save_notes(quiet=True)
        events = export.annotations_for(subject, signal, self.notes, self.signal.current_key(), export.Options())
        self.status_changed.emit("Writing {}".format(target.name))
        jobs.start(lambda _log, _p: export.write_edf(target, signal, events, subject.code),
                   lambda path: self.open_recording.emit(str(path)), self.status_changed.emit)
