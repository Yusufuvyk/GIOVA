"""Obsidian beside the other ways to keep a report: which vault is connected, and a report sent there as a note.

The vault is asked for once (Settings → Obsidian, or the first Save to Obsidian); a report then goes to a folder of
its own in it, a new note each time.
"""
from datetime import datetime
from pathlib import Path

from pyqtgraph.Qt import QtCore, QtGui, QtWidgets

from ..core import obsidian
from .preferences import set_setting, setting
from .theme import muted
from .widgets import NoScrollComboBox


def vault():
    """The connected vault's folder, or None: none chosen, or it is not there now (a drive taken out)."""
    chosen = str(setting('obsidian/vault') or '')
    return Path(chosen) if obsidian.is_vault(chosen) else None


def folder():
    """The folder notes go to, inside the vault: what was typed, without the parts that lead out of it."""
    parts = str(setting('obsidian/folder') or '').replace("\\", "/").split("/")
    return "/".join(obsidian.note_name(p) for p in parts if p.strip(" ."))


class ObsidianSettings(QtWidgets.QWidget):
    """The vault reports are saved in, the folder in it, and whether the note is opened at once."""

    def __init__(self):
        super().__init__()
        layout = QtWidgets.QFormLayout(self)
        row = QtWidgets.QHBoxLayout()
        self.vault = NoScrollComboBox()
        self.vault.setToolTip("The vaults Obsidian knows on this computer")
        # a long path is cut in the box, not the page beside it
        self.vault.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.vault.setMinimumContentsLength(20)
        self.vault.currentIndexChanged.connect(self._chosen)
        browse = QtWidgets.QPushButton("Browse…")
        browse.setToolTip("A vault that is not in the list: the folder that has .obsidian in it")
        browse.clicked.connect(self._browse)
        row.addWidget(self.vault, 1)
        row.addWidget(browse)
        layout.addRow("Vault", row)
        self.folder = QtWidgets.QLineEdit()
        self.folder.setPlaceholderText("the vault itself")
        self.folder.setToolTip("Made in the vault with the first report; Results/GIOVA is a folder in a folder")
        self.folder.textChanged.connect(self._folder_changed)
        layout.addRow("Folder in it", self.folder)
        self.open = QtWidgets.QCheckBox("Open the note in Obsidian after saving")
        self.open.toggled.connect(lambda on: set_setting('obsidian/open', bool(on)))
        layout.addRow("", self.open)
        self.state = QtWidgets.QLabel()
        self.state.setWordWrap(True)
        self.state.setSizePolicy(QtWidgets.QSizePolicy.Policy.Ignored, QtWidgets.QSizePolicy.Policy.Preferred)
        layout.addRow("", self.state)
        note = QtWidgets.QLabel("Workbench and Compare: the arrow beside Report, then Save to Obsidian. The report "
                                "becomes a Markdown note with its tables, figures and properties (pipeline, "
                                "recordings, accuracy). Every report is a new note; no other note is read or "
                                "changed. A vault that is synced or shared takes the report along.")
        note.setWordWrap(True)
        note.setStyleSheet(muted())
        layout.addRow(note)
        self.reload()

    def reload(self):
        """Show the stored values (after Restore defaults, or when they were changed from the Report button)."""
        chosen = str(setting('obsidian/vault') or '')
        known = obsidian.vaults()
        if chosen and Path(chosen) not in [Path(v) for v in known]:
            known.append(chosen)
        self.vault.blockSignals(True)
        self.vault.clear()
        self.vault.addItem("Not connected", "")
        for path in known:
            self.vault.addItem("{}  ·  {}".format(Path(path).name, path), path)
        rows = [k for k in range(1, self.vault.count()) if Path(self.vault.itemData(k)) == Path(chosen)]
        self.vault.setCurrentIndex(rows[0] if chosen and rows else 0)
        self.vault.blockSignals(False)
        self.folder.setText(str(setting('obsidian/folder') or ''))
        self.open.setChecked(setting('obsidian/open'))
        self._show_state()

    def _chosen(self, _index=None):
        set_setting('obsidian/vault', self.vault.currentData() or '')
        self._show_state()

    def _folder_changed(self, words):
        set_setting('obsidian/folder', words)
        self._show_state()

    def _browse(self):
        chosen = QtWidgets.QFileDialog.getExistingDirectory(self, "Obsidian vault", str(vault() or Path.home()))
        if not chosen:
            return
        if not obsidian.is_vault(chosen):
            QtWidgets.QMessageBox.warning(self, "Obsidian", "This folder is not a vault: it has no .obsidian in it.\n"
                                          "Open it once in Obsidian (Open folder as vault), then choose it here.")
            return
        set_setting('obsidian/vault', chosen)
        self.reload()

    def _show_state(self):
        place = vault()
        if place is not None:
            self.state.setText("Connected. Reports go to {}".format(place / folder()))
        elif setting('obsidian/vault'):
            self.state.setText("The vault is not there now: {}".format(setting('obsidian/vault')))
        elif self.vault.count() > 1:
            self.state.setText("Choose a vault to connect it.")
        else:
            self.state.setText("Obsidian has no vault on this computer. Make one in Obsidian, or choose its folder.")


def connect(parent=None):
    """Ask for the vault; its folder, or None when none was connected."""
    dialog = QtWidgets.QDialog(parent)
    dialog.setWindowTitle("Connect Obsidian")
    dialog.setMinimumWidth(560)
    column = QtWidgets.QVBoxLayout(dialog)
    column.addWidget(ObsidianSettings())
    buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close)
    buttons.rejected.connect(dialog.accept)
    column.addWidget(buttons)
    dialog.exec()
    dialog.deleteLater()
    return vault()


def show_note(path):
    """Open a note in Obsidian; False when the system knows no program for its links."""
    return QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromEncoded(obsidian.open_link(path).encode("ascii")))


def send(build, parent=None):
    """The report `build()` gives, as a new note in the connected vault (asked for when there is none): (path, what a
    status line says of it), path None when nothing was saved."""
    place = vault() or connect(parent)
    if place is None:
        return None, "Not saved: no Obsidian vault is connected"
    report = build()
    try:
        target = place / folder()
        target.mkdir(parents=True, exist_ok=True)
        path = Path(report.save_markdown(obsidian.new_note(target, report.title, datetime.now()), properties=True))
    except OSError as exc:
        QtWidgets.QMessageBox.warning(parent, "Obsidian", "Cannot write in the vault:\n{}".format(exc))
        return None, "Not saved: the vault cannot be written"
    opened = not setting('obsidian/open') or show_note(path)
    return path, "Saved to Obsidian: {}{}".format(
        path.relative_to(place).as_posix(), "" if opened else " (Obsidian did not open: is it installed?)")


def report_menu(button, save, save_to_obsidian):
    """The arrow beside a Report button: a click on the button itself saves a file, as ever."""
    menu = QtWidgets.QMenu(button)
    menu.addAction("Save as PDF, Word, web page, Markdown…", lambda: save())
    to_vault = menu.addAction("Save to Obsidian", lambda: save_to_obsidian())
    menu.addSeparator()
    menu.addAction("Connect Obsidian…", lambda: connect(button.window()))

    def name_vault():
        place = vault()
        to_vault.setText("Save to Obsidian · {}".format(place.name.replace("&", "&&")) if place else
                         "Save to Obsidian…")
    menu.aboutToShow.connect(name_vault)
    button.setMenu(menu)
    button.setPopupMode(QtWidgets.QToolButton.ToolButtonPopupMode.MenuButtonPopup)
    return menu
