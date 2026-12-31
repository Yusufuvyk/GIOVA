"""Curator as a page of GIOVA: sort, inspect and annotate recordings (the package `curator`).

Three parts under a slim row of tabs, as the Workbench has its sheets: Library, Import and Export. The library
that is open stands at the row's end, with a menu to open another one. Curator was a program of its own; its
rail, Home, start-up screen, theme and settings window are GIOVA's now.

Importing this module costs nothing: Curator's views and readers are loaded when the page is first built.
"""
from pathlib import Path

from pyqtgraph.Qt import QtCore, QtGui, QtWidgets


class CuratorPage(QtWidgets.QWidget):
    #: a recording the user wants to see in GIOVA, by its path
    open_recording = QtCore.Signal(str)
    #: for the window's status line, as the other pages have it
    status_changed = QtCore.Signal(str)

    #: (key, title, shortcut) of the parts, in tab order
    PARTS = (("library", "Library", "Ctrl+L"), ("import", "Import", "Ctrl+I"), ("export", "Export", "Ctrl+E"))

    def __init__(self, parent=None):
        super().__init__(parent)
        from curator.ui.export_page import ExportPage
        from curator.ui.icons import put
        from curator.ui.import_page import ImportPage
        from curator.ui.library_page import LibraryPage
        from curator.ui.look import NO_ARROW, look
        from .theme import window_is_dark
        self._dark = window_is_dark()
        self._example = None
        self.setAcceptDrops(True)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.ClickFocus)       # a click on the page wakes its shortcuts
        self.library = LibraryPage()
        self.importer = ImportPage()
        self.exporter = ExportPage()
        self.parts = {"library": self.library, "import": self.importer, "export": self.exporter}
        self.tabs = QtWidgets.QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.stack = QtWidgets.QStackedWidget()
        for key, title, keys in self.PARTS:
            index = self.tabs.addTab(title)
            self.tabs.setTabToolTip(index, "{} ({})".format(title, keys))
            self.stack.addWidget(self.parts[key])
        self.library_button = put(QtWidgets.QToolButton(), "library", "Open library")
        self.library_button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.InstantPopup)
        look(self.library_button, "QToolButton" + NO_ARROW)
        self.library_menu = QtWidgets.QMenu(self.library_button)
        self.library_menu.setToolTipsVisible(True)
        self.library_menu.aboutToShow.connect(self._fill_menu)
        self.library_button.setMenu(self.library_menu)
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 8, 0)
        row.addWidget(self.tabs)
        row.addStretch(1)
        row.addWidget(self.library_button)
        column = QtWidgets.QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addLayout(row)
        column.addWidget(self.stack, 1)
        self._name_library()

        self.tabs.currentChanged.connect(self._part_shown)
        for part in self.parts.values():
            part.status_changed.connect(self.status_changed.emit)
        self.library.open_recording.connect(self.open_recording.emit)
        self.importer.imported.connect(self.open_library)
        start = self.library.start
        start.open_wanted.connect(self.choose_library)
        start.import_wanted.connect(lambda: self.show_part("import"))
        start.example_wanted.connect(self.open_example)
        start.recent_chosen.connect(self.open_library)
        for keys, action in [(keys, lambda k=key: self.show_part(k)) for key, _title, keys in self.PARTS] + [
                ("Ctrl+O", self.choose_library)]:
            shortcut = QtGui.QShortcut(QtGui.QKeySequence(keys), self)
            shortcut.setContext(QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)

    # ---------------- parts ----------------

    def show_part(self, key):
        self.tabs.setCurrentIndex(list(self.parts).index(key))

    def current_part(self):
        return list(self.parts)[self.tabs.currentIndex()]

    def _part_shown(self, index):
        self.stack.setCurrentIndex(index)
        key = self.current_part()
        if key == "export":
            self.exporter.set_library(self.library.root, self.library.subjects)
        elif key == "import":
            self.importer.set_target(self.library.root)

    # ---------------- the library ----------------

    def choose_library(self):
        from curator.ui.preferences import setting
        recent = setting("library/recent")
        folder = QtWidgets.QFileDialog.getExistingDirectory(self, "Open a library", recent[0] if recent else "")
        if folder:
            self.open_library(folder)

    def open_library(self, folder):
        from curator.ui.preferences import remember_library
        folder = Path(folder)
        count = self.library.open(folder)
        if count is None:
            return False
        if self._example is None or not folder.is_relative_to(self._example.name):
            remember_library(folder)
        self._name_library()
        self.show_part("library")
        self.status_changed.emit("{} subject{} in {}".format(count, "" if count == 1 else "s", folder.name))
        return True

    def open_example(self):
        """The made-up library, in a temporary folder that goes when the program closes."""
        import tempfile
        from curator.core import demo
        if self._example is None:
            self._example = tempfile.TemporaryDirectory(prefix="curator_example_", ignore_cleanup_errors=True)
            demo.make(self._example.name)
        self.open_library(Path(self._example.name) / "Example library")

    def load_design(self, path):
        """A design file (Anitta's design.json) in the design editor, for the open library."""
        if self.library.root is None:
            self.choose_library()
        self.show_part("library")
        return self.library.load_design(path)

    def _name_library(self):
        """The open library at the row's end; with none open, the page itself offers what its menu does."""
        root = self.library.root
        self.library_button.setVisible(root is not None)
        if root is not None:
            name = self.fontMetrics().elidedText(root.name, QtCore.Qt.TextElideMode.ElideMiddle, 260)
            self.library_button.setText(name + "  ▾")
            self.library_button.setAccessibleName("Library {}".format(root.name))
            self.library_button.setToolTip(str(root))

    def _fill_menu(self):
        from curator.ui.preferences import recent_libraries
        menu = self.library_menu
        menu.clear()
        menu.addAction("Open library", self.choose_library)
        menu.addAction("Example", self.open_example)
        others = [p for p in recent_libraries() if self.library.root is None or Path(p) != self.library.root]
        if others:
            menu.addSeparator()
        for path in others:
            action = menu.addAction(Path(path).name, lambda p=path: self.open_library(p))
            action.setToolTip(path)
        menu.addSeparator()
        menu.addAction("Help", self.open_help)

    # ---------------- drops, help, theme ----------------

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self.take_drop(paths)

    def take_drop(self, paths):
        """What is dropped anywhere on the page is imported; a design file goes to the open library's design."""
        if len(paths) == 1 and paths[0].suffix.lower() == ".json" and self.library.root is not None:
            from curator.ui.design_view import read_design_file
            try:
                read_design_file(paths[0])
            except ValueError:
                pass                      # some other file: imported like the rest
            else:
                self.load_design(paths[0])
                return
        self.show_part("import")
        self.importer.add_sources(paths)

    def open_help(self):
        """Curator's topic in GIOVA's Help window, or the same text in a window of its own while it has none."""
        from curator.ui.help import HELP, TOPIC
        from .help_content import TOPICS
        window = self.window()
        if window is not self and TOPIC in dict(TOPICS) and hasattr(window, "open_help"):
            window.open_help(TOPIC)
            return
        from .help_dialog import HelpBrowser, page, style
        dialog = QtWidgets.QDialog(self)
        dialog.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle("Help")
        text = HelpBrowser()
        text.document().setDefaultStyleSheet(style())
        text.setHtml(page(HELP))
        QtWidgets.QVBoxLayout(dialog).addWidget(text)
        dialog.resize(680, 680)
        dialog.show()

    def apply_theme(self):
        """The page in the window's theme as it is now. Called by itself when the application's look changes."""
        from curator.ui.look import repaint
        from .theme import window_is_dark
        self._dark = window_is_dark()
        repaint(self)
        self.library.theme_changed()

    def _follow_theme(self):
        from .theme import window_is_dark
        if hasattr(self, "library") and self._dark != window_is_dark():
            self.apply_theme()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QtCore.QEvent.Type.StyleChange, QtCore.QEvent.Type.PaletteChange):
            self._follow_theme()

    def showEvent(self, event):
        super().showEvent(event)
        self._follow_theme()

    # ---------------- closing ----------------

    def closing(self):
        """The window wants to close: notes saved, files being written finished. False: it has to stay open."""
        self.library.signal.pause()
        if not self.library.save_notes(quiet=True) and not self._ask(
                "The notes for {} could not be saved. Close and lose the changes?".format(
                    self.library.subject.code)):
            return False
        for part, what in ((self.importer, "Import"), (self.exporter, "Export")):
            if not self._finish(part, what):
                return False
        return True

    def _finish(self, part, what):
        """`part` with nothing running any more; files being placed are asked about."""
        from curator.ui import jobs
        job = part.job
        if job is None or not job.running:
            return True
        if part.placing:
            done, total = part.done_so_far
            if not self._ask("{} is still running, {} of {} done. Stop it after the file in hand and close?".format(
                    what, done, total)):
                return False
        if not job.running or jobs.stop_and_wait(job):
            return True
        self.status_changed.emit("{} is still busy with a large file".format(what))
        return False

    def _ask(self, question):
        yes = QtWidgets.QMessageBox.StandardButton.Yes
        no = QtWidgets.QMessageBox.StandardButton.No
        return QtWidgets.QMessageBox.question(self, "Curator", question, yes | no, no) == yes
