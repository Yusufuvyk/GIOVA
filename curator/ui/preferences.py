"""Curator's settings, kept in GIOVA's store under curator/.

Curator had a store of its own (QSettings GIOVA/Curator), and an installed Curator still uses it. Its values
are read once, the first time this page needs a setting, and never written. The theme and the hover tips are
GIOVA's (Settings, Interface), so they are not taken over.
"""
import os
import sys
from pathlib import Path

from pyqtgraph.Qt import QtCore

from eeg.ui.preferences import user_settings

PREFIX = "curator/"
TAKEN = "taken_over"
DEFAULTS = {
    "library/recent": ([], list),
    "import/copy": (True, bool),
    "import/rule": ("name", str),
    "import/pattern": ("", str),
}


def _old_store():
    """The store of the separate Curator, or None. A test run, or one with settings of its own (the exe's
    self-test), never looks at the user's."""
    if os.environ.get("QT_QPA_PLATFORM") == "offscreen" or os.environ.get("GIOVA_SETTINGS"):
        return None
    if sys.platform == "win32":
        import winreg
        try:                     # opening a QSettings that is not there would create its key
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\GIOVA\Curator", 0, winreg.KEY_READ))
        except OSError:
            return None
    return QtCore.QSettings("GIOVA", "Curator")


def take_over(old=None):
    """Copy the separate Curator's settings once. `old` is read only; what is already set here stays."""
    store = user_settings()
    if str(store.value(PREFIX + TAKEN, "false")).lower() == "true":
        return False
    store.setValue(PREFIX + TAKEN, True)
    old = old if old is not None else _old_store()
    if old is None:
        return False
    for key in DEFAULTS:
        if old.contains(key) and not store.contains(PREFIX + key):
            store.setValue(PREFIX + key, old.value(key))
    return True


def setting(key):
    take_over()
    fallback, kind = DEFAULTS[key]
    value = user_settings().value(PREFIX + key, fallback)
    if kind is bool:
        return value if isinstance(value, bool) else str(value).lower() in ("true", "1")
    if kind is list:
        if value in (None, ""):
            return []
        return [str(v) for v in value] if isinstance(value, (list, tuple)) else [str(value)]
    return str(value)


def set_setting(key, value):
    take_over()                  # first, or the old value would be copied over nothing
    user_settings().setValue(PREFIX + key, value)


def remember_library(path):
    recent = [p for p in setting("library/recent") if Path(p) != Path(path)]
    set_setting("library/recent", [str(path)] + recent[:7])


def recent_libraries(count=5):
    """The libraries opened last that are still there."""
    return [p for p in setting("library/recent") if Path(p).is_dir()][:count]
