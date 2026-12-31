"""The recording to play, chosen from the projects' folders.

RecordingBox looks like a list box; opened, it shows the tree the Projects pane shows (the same function draws
both), with a search over folders and names. FolderWatch looks every few seconds whether a project folder has
gained or lost a file, and reads the folders again in the background when one has: a recording just made, or copied
in the file manager, is there without a Refresh. It only looks at the folders' own times and holds none of them
open, so they can still be renamed or moved while the program runs.
"""
from pathlib import Path

from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from ..core import projects as pr
from .jobs import Jobs
from .widgets import NoScrollComboBox, filter_tree, fit_to_screen, search_line

#: Seconds between two looks at the project folders.
LOOK_EVERY = 3.0


def recordings_in(nodes):
    """The recordings of a tree (`core.projects.tree`), in the order it shows them."""
    found = []
    for node in nodes:
        if node.kind == pr.RECORDING:
            found.append(str(node.path))
        elif node.kind == pr.FOLDER:
            found += recordings_in(node.children)
    return found


class RecordingBox(NoScrollComboBox):
    """The recordings of every project, the active one's first; a file opened from elsewhere joins them."""

    def __init__(self):
        super().__init__()
        self.projects = []                    # project_panel.read_projects()
        self.popup = None
        self.currentIndexChanged.connect(self._say_where)

    def show_projects(self, projects, keep=True):
        """List what `projects` hold; with `keep` the recording chosen stays chosen while its file is there."""
        chosen = self.currentData() if keep else None
        self.projects = list(projects)
        paths = []
        for project in sorted(self.projects, key=lambda p: not p.active):        # the active one first
            paths += [path for path in recordings_in(project.nodes) if path not in set(paths)]
        self.blockSignals(True)
        self.clear()
        for path in paths:
            self.addItem(Path(path).name, path)
        if chosen and self.findData(chosen) < 0 and Path(chosen).is_file():
            self.addItem(Path(chosen).name, chosen)                              # from outside the projects
        self.setCurrentIndex(max(self.findData(chosen), 0) if self.count() else -1)
        self.blockSignals(False)
        if self.currentData() != chosen or not keep:
            self.currentIndexChanged.emit(self.currentIndex())

    def choose(self, path):
        """Make `path` the recording chosen, whether or not a project holds it."""
        index = self.findData(str(path))
        if index < 0:
            self.addItem(Path(path).name, str(path))
            index = self.count() - 1
        self.setCurrentIndex(index)

    def neighbour(self, step):
        """The recording `step` places on in the same project's tree, or None at its end."""
        here = self.currentData()
        for project in self.projects:
            paths = recordings_in(project.nodes)
            if here in paths:
                place = paths.index(here) + step
                return paths[place] if 0 <= place < len(paths) else None
        return None

    def _say_where(self, _index=None):
        self.setToolTip(str(self.currentData() or ""))

    def showPopup(self):
        self.hidePopup()
        self.popup = RecordingTree(self)
        self.popup.chosen.connect(self._take)
        self.popup.open_below(self)

    def _take(self, path):
        self.hidePopup()
        self.choose(path)

    def hidePopup(self):
        popup, self.popup = self.popup, None
        if popup is not None:
            popup.close()
        super().hidePopup()


class RecordingTree(QtWidgets.QFrame):
    """What a RecordingBox opens: the projects as the Projects pane draws them, and a search."""

    chosen = QtCore.Signal(str)

    def __init__(self, box):
        super().__init__(box, QtCore.Qt.WindowType.Popup)
        from .project_panel import fill_project
        self.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
        tree = self.tree = QtWidgets.QTreeWidget()
        tree.setHeaderHidden(True)
        tree.setIndentation(14)
        tree.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        tree.setTextElideMode(QtCore.Qt.TextElideMode.ElideMiddle)
        self.search = search_line("Search recordings and folders", tree)
        column = QtWidgets.QVBoxLayout(self)
        column.setContentsMargins(6, 6, 6, 6)
        column.setSpacing(4)
        column.addWidget(self.search)
        column.addWidget(tree, 1)
        for project in box.projects:
            item = fill_project(project, analyses=False)
            tree.addTopLevelItem(item)
            item.setExpanded(project.active or len(box.projects) == 1)
        if not box.count():
            empty = QtWidgets.QLabel("No recording in the project folders. Browse opens one from anywhere; "
                                     "Projects adds a folder.")
            empty.setWordWrap(True)
            column.addWidget(empty)
        self.show_chosen(box.currentData())
        self.search.textChanged.connect(self.look)
        self.search.returnPressed.connect(self._take_first)
        tree.itemClicked.connect(self._take)
        tree.itemActivated.connect(self._take)

    def open_below(self, box):
        """Under `box`, inside the screen it is on."""
        fit_to_screen(self, max(box.width(), 380), 460)
        below = box.mapToGlobal(QtCore.QPoint(0, box.height()))
        room = (box.screen() or QtGui.QGuiApplication.primaryScreen()).availableGeometry()
        self.move(max(room.left(), min(below.x(), room.right() - self.width())),
                  max(room.top(), min(below.y(), room.bottom() - self.height())))
        self.show()
        self.search.setFocus()

    def closeEvent(self, event):
        """Closed by a choice, Escape or a click beside it: it is made anew the next time."""
        box = self.parent()
        if box is not None and box.popup is self:
            box.popup = None
        self.deleteLater()
        super().closeEvent(event)

    def _items(self):
        """Every line, from the top."""
        waiting = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while waiting:
            item = waiting.pop(0)
            yield item
            waiting = [item.child(k) for k in range(item.childCount())] + waiting

    @staticmethod
    def _recording(item):
        from .project_panel import KIND_ROLE, PATH_ROLE
        return item.data(0, PATH_ROLE) if item.data(0, KIND_ROLE) == pr.RECORDING else None

    def show_chosen(self, path):
        for item in self._items():
            if path and self._recording(item) == path:
                self.tree.setCurrentItem(item)
                self.tree.scrollToItem(item, QtWidgets.QAbstractItemView.ScrollHint.PositionAtCenter)
                return

    def look(self, text):
        """Only the recordings with every word of `text` in their name or in a folder's above them."""
        words = text.lower().split()

        def fits(item):
            if self._recording(item) is None:
                return None
            names = []
            while item is not None:
                names.append(item.text(0).lower())
                item = item.parent()
            return all(any(w in name for name in names) for w in words)
        filter_tree(self.tree, fits, bool(words))

    def _take(self, item, _column=0):
        path = self._recording(item)
        if path is not None:
            self.chosen.emit(path)

    def _take_first(self):
        item = next((i for i in self._items() if not i.isHidden() and self._recording(i)), None)
        if item is not None:
            self._take(item)


class FolderWatch(QtCore.QObject):
    """Says `changed` with the projects read anew when a file came to or left one of their folders."""

    changed = QtCore.Signal(object)

    def __init__(self, folders, active, parent=None):
        """folders, active: () -> the project folders, () -> the active one."""
        super().__init__(parent)
        self.folders, self.active = folders, active
        self.seen = None                            # {folder: its folders' times} at the last look
        self.looking = Jobs(self)
        self.looking.finished.connect(self._looked)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(int(LOOK_EVERY * 1000))
        self.timer.timeout.connect(self.look)

    def look(self):
        if self.looking.active:
            return                                  # the last look has not come back yet
        folders, active, seen = [str(f) for f in self.folders()], str(self.active()), self.seen

        def work():                                 # off the window's thread: a sleeping disk may take seconds
            from .project_panel import read_projects
            looks = {folder: pr.folder_times(folder) for folder in folders}
            return looks, read_projects(folders, active) if seen is not None and looks != seen else None
        self.looking.start(work)

    def _looked(self, result, _error):
        if result is None:
            return
        looks, fresh = result
        before, self.seen = self.seen, looks
        # a project added or removed by hand is already shown: only a folder seen both times can have changed
        if fresh is not None and any(before.get(folder, look) != look for folder, look in looks.items()):
            self.changed.emit(fresh)
