"""Anitta's two places in the window, the panel beside a page and a main page of her own, and the one box that moves
between them: moved, not made again, so a running answer goes on.

`Places` is also what her page may ask of the window (web.Bridge). Nothing here loads the web engine or starts her
process before one of the two places is opened, and no place ever opens by itself.
"""
import json
from pathlib import Path

from pyqtgraph.Qt import QtCore, QtWidgets

from ..theme import color, muted
from . import pipelines, service, setup

MODE = "Anitta"
#: folders opened for her that are remembered
MOST_FOLDERS = 30


class Box(QtWidgets.QStackedWidget):
    """Her page, or one quiet sentence while it is not there."""

    def __init__(self, places, process):
        super().__init__()
        self.places, self.process, self.web = places, process, None
        self.setMinimumSize(0, 0)
        state = QtWidgets.QWidget()
        column = QtWidgets.QVBoxLayout(state)
        column.setContentsMargins(24, 24, 24, 24)
        column.setSpacing(8)
        column.addStretch(1)
        centre = QtCore.Qt.AlignmentFlag.AlignCenter
        self.sentence, self.detail = QtWidgets.QLabel(), QtWidgets.QLabel()
        for label in (self.sentence, self.detail):
            label.setAlignment(centre)
            label.setWordWrap(True)
            label.setTextFormat(QtCore.Qt.TextFormat.PlainText)
            label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
            column.addWidget(label)
        self.detail.setStyleSheet(muted())
        self.again = QtWidgets.QPushButton("Try again")
        self.again.clicked.connect(self.start)
        column.addSpacing(8)
        column.addWidget(self.again, 0, centre)
        column.addStretch(1)
        self.addWidget(state)
        self.clock = QtCore.QTimer(self)
        self.clock.setInterval(1000)
        self.clock.timeout.connect(self._tick)
        self.seconds = 0
        process.changed.connect(self._changed)

    def start(self):
        """Find out where she is now (the file may have been written meanwhile), and start her."""
        if self.process.state not in (service.IDLE, service.FAILED):
            return
        self.process.setup = setup.read_setup()
        if not self.process.setup.problem and not self._make_web():
            return
        self.process.start()

    def _changed(self, state, sentence, detail):
        self.clock.stop()
        if state == service.READY:
            self._show_page()
            return
        self.sentence.setText(sentence)
        self.sentence.setStyleSheet("color: {};".format(color("subtle" if state == service.STARTING else "text")))
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        self.again.setVisible(state == service.FAILED)
        if state == service.STARTING:
            self.seconds = 0
            self.clock.start()
        if self.web is None or self.web.is_warm:
            self._show_sentence()

    def _show_sentence(self):
        if self.process.state != service.READY:
            self.setCurrentIndex(0)

    def _tick(self):
        self.seconds += 1
        self.sentence.setText("Anitta is starting, {} s".format(self.seconds))

    def _make_web(self):
        """The web view with an empty page. Windows draws the window anew, with a blink, when the first web view is
        shown in it, and that belongs to the click, not to a moment later. False when there cannot be one."""
        if self.web is not None:
            return True
        from ..preferences import own_folder
        folder = own_folder() / "anitta"
        folder.mkdir(parents=True, exist_ok=True)
        self.lock = QtCore.QLockFile(str(folder / "lock"))
        self.lock.setStaleLockTime(0)
        if not self.lock.tryLock(0):
            self._changed(service.FAILED, "Anitta is open in another GIOVA window.", "")
            return False
        try:
            from . import web
        except ImportError as exc:
            self._changed(service.FAILED, "This program has no web view.", str(exc))
            return False
        self.web = web.Web(self.process.address, folder, self.places)
        self.web.loaded.connect(self._loaded)
        self.addWidget(self.web.view)
        self.web.warm.connect(self._show_sentence)
        self.setCurrentWidget(self.web.view)
        return True

    def _show_page(self):
        if self.web.is_loaded:               # she was away for a moment: the page keeps what it shows
            self.setCurrentWidget(self.web.view)
        else:
            self.web.open()

    def _loaded(self, ok):
        if ok:
            self.setCurrentWidget(self.web.view)
            self.places.page_is_there()
            if self.isVisible():
                self.web.view.setFocus()
        elif self.process.state == service.READY:
            self._changed(service.FAILED, "Her page did not load.", "")

    def close_all(self):
        self.clock.stop()
        self.process.changed.disconnect(self._changed)
        if self.web is not None:
            self.removeWidget(self.web.view)
            self.web.close()
            self.web = None
            self.lock.unlock()
        self.process.stop()


class Place(QtWidgets.QWidget):
    """One of the two places: the box when it is here, otherwise nothing."""

    status_changed = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("anittaPlace")
        self.setStyleSheet("#anittaPlace {{ background: {}; }}".format(color("canvas")))
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)


class Places(QtCore.QObject):
    """The panel, the main page, and which of them has her. `window` is the main window."""

    #: whether the panel is open: the button on the rail shows it
    panel_opened = QtCore.Signal(bool)

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.main, self.panel = Place(), Place()
        self.panel.hide()
        self.box = None
        #: the panel stays open from page to page, until it is closed; never remembered for the next start
        self.beside = False
        self.last_mode = "Home"
        self._question = ""

    # ---------------- opening and moving ----------------

    def _made(self):
        if self.box is None:
            from ..preferences import own_folder
            process = service.Service(setup.read_setup(), own_folder() / "anitta" / "anitta.log")
            self.box = Box(self, process)
            self.main.layout().addWidget(self.box)
        return self.box

    def _move(self, place):
        box = self._made()
        opened = not box.isVisible()
        if box.parentWidget() is not place:
            place.layout().addWidget(box)
            self.tell({"type": "place", "place": self.place()})
        box.show()
        if opened:                            # a failure is tried again when she is opened, not with every page
            box.start()

    def mode_shown(self, name):
        """The window shows another page: she is on it when it is hers, beside it when the panel is open."""
        here = name == MODE
        if not here:
            self.last_mode = name
        shown = self.beside and not here
        if shown != self.panel.isVisibleTo(self.window):
            self.panel.setVisible(shown)
            shell = self.window.shell
            QtCore.QTimer.singleShot(0, shell, shell.apply_sizes)
        if here or shown:
            self._move(self.main if here else self.panel)
        self.panel_opened.emit(self.beside)

    def toggle(self):
        """The button on the rail and its shortcut: the panel, opened or closed. From her main page: beside the page
        used before."""
        if self.window.current_mode() == MODE:
            return self.set_place("panel")
        self.beside = not self.beside
        self.mode_shown(self.window.current_mode())

    # ---------------- what her page may ask ----------------

    def place(self):
        return "main" if self.box is None or self.box.parentWidget() is self.main else "panel"

    def set_place(self, place):
        if place == "main":
            self.window.open_mode(MODE)
        else:
            self.beside = True
            if self.window.current_mode() == MODE:
                self.window.open_mode(self.last_mode)
            else:
                self.mode_shown(self.window.current_mode())

    def project(self):
        """The active project, or None when it has no folder yet."""
        from ...core.projects import display_name
        from ..preferences import data_dir
        folder = Path(data_dir())
        return {"name": display_name(folder), "folder": str(folder)} if folder.is_dir() else None

    def block(self):
        """The one block selected in the open sheet of the Workbench as {"type", "settings"}, or None: "this block"."""
        from ...pipeline import block
        page = self.window._pages.get("Workbench")
        node_id = page.canvas.selected() if page is not None else None
        if node_id is None:
            return None
        node = page.graph.nodes[node_id]
        return {"type": node.type, "settings": {p.label or p.name: str(node.params.get(p.name, p.default))
                                                for p in block(node.type).params if not p.advanced}}

    def folder_opened(self, path):
        """The user gave her page this folder. Remembered: a chat of last week may still have a figure from it."""
        from ..preferences import set_setting
        path = str(Path(path))
        set_setting("anitta/folders", json.dumps([path] + [f for f in self._opened() if f != path][:MOST_FOLDERS - 1]))

    def files_added(self, paths):
        """The user gave her chat these files. The folder of a recording is remembered as an opened one is."""
        from ...core.config import RECORDING_SUFFIXES
        for folder in {str(Path(path).parent) for path in paths
                       if Path(path).suffix.lower() in RECORDING_SUFFIXES and Path(path).is_file()}:
            self.folder_opened(folder)

    @staticmethod
    def _opened():
        from ..preferences import setting
        try:
            said = json.loads(str(setting("anitta/folders", "[]")))
        except ValueError:
            return []
        return [f for f in said if isinstance(f, str)] if isinstance(said, list) else []

    def folders(self, name=""):
        """Where a recording of her pipelines can lie: the active project and the folders opened for her; only those
        called `name` when her page says which one the chat has."""
        project = self.project()
        known = list(dict.fromkeys(([project["folder"]] if project else []) + self._opened()))
        return [f for f in known if Path(f).name == name] or known if name else known

    def open_pipeline(self, title, text, node, front, folder=""):
        """(whether it opened, what to say): in a tab of the Workbench, never run."""
        try:
            graph = pipelines.read(text, title)
        except ValueError as exc:
            return False, str(exc)
        missing = pipelines.place_recordings(graph, self.folders(folder))
        message = pipelines.message(graph, missing)
        self.window.workbench.open_graph(graph, node, message)
        if front:
            self.window.open_mode("Workbench")
        return True, message

    # ---------------- what the window tells her page ----------------

    def tell(self, detail):
        if self.box is not None and self.box.web is not None and self.box.web.is_loaded:
            self.box.web.page.tell(detail)

    def ask(self, text):
        """`text` into her message box, not sent: beside the page in view unless she is on her own."""
        self._question = text
        if self.window.current_mode() != MODE and not self.beside:
            self.toggle()
        self.page_is_there()

    def page_is_there(self):
        if self._question and self.box is not None and self.box.web is not None and self.box.web.is_loaded:
            self.tell({"type": "ask", "text": self._question})
            self._question = ""

    def project_changed(self):
        self.tell({"type": "project", **(self.project() or {"name": "", "folder": ""})})

    def close(self):
        if self.box is not None:
            self.box.close_all()
