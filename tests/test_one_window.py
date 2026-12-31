"""One window for everything: Curator and Anitta beside the other modes, and settings of its own.

Anitta's process and her web page are stand-ins here; tests/test_anitta_window.py has the process.

Run: .venv/Scripts/python -m unittest discover -s tests -p "test_*.py"
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("_MNE_FAKE_HOME_DIR", str(ROOT / "tests" / ".tmp"))
sys.path.insert(0, str(ROOT))

from pyqtgraph.Qt import QtCore, QtWidgets  # noqa: E402

from test_settings import release  # noqa: E402
from eeg.pipeline import templates  # noqa: E402
from eeg.ui import preferences as prefs  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class FakeCurator(QtWidgets.QWidget):
    open_recording = QtCore.Signal(str)
    status_changed = QtCore.Signal(str)
    agrees = True

    def __init__(self, parent=None):
        super().__init__(parent)

    def closing(self):
        return self.agrees


class WindowTests(unittest.TestCase):
    KEYS = ("ui/last_mode", "ui/start_last", "ui/show_games", "recording/folder", "anitta/folders",
            "workbench/sheet", "workbench/file", "workbench/modified", "workbench/sheets", "workbench/current")

    def setUp(self):
        store = prefs.user_settings()
        saved = {key: store.value(key) for key in self.KEYS}

        def put_back():
            for key, value in saved.items():
                store.remove(key) if value is None else store.setValue(key, value)
        self.addCleanup(put_back)
        for key in self.KEYS:
            store.remove(key)
        self.folder = Path(tempfile.mkdtemp(prefix="giova-window-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        prefs.set_setting("recording/folder", str(self.folder))
        # Curator's own page has tests of its own (tests/curator)
        module = types.ModuleType("eeg.ui.curator_page")
        module.CuratorPage = type("Curator", (FakeCurator,), {})
        module.__spec__ = mock.Mock()
        patch = mock.patch.dict(sys.modules, {"eeg.ui.curator_page": module})
        patch.start()
        self.addCleanup(patch.stop)

    def window(self):
        from eeg.ui.app import MainWindow
        window = MainWindow()

        def close():
            FakeCurator.agrees = True
            window.close()
            QtCore.QThreadPool.globalInstance().waitForDone(5000)
            release(window)
        self.addCleanup(close)
        window.show()
        return window

    # ---------------- Anitta's two places ----------------

    def test_nothing_of_her_opens_or_loads_by_itself(self):
        window = self.window()
        for name in ("Monitor", "Workbench", "Curator", "Home"):
            window.open_mode(name)
            self.assertTrue(window.anitta.panel.isHidden())
        self.assertIsNone(window.anitta.box)
        self.assertFalse(window.rail.beside_button.isChecked())

    def test_she_hears_which_block_is_selected(self):
        window = self.window()
        self.assertIsNone(window.anitta.block())                      # the Workbench is not built for this
        window.open_mode("Workbench")
        self.assertIsNone(window.anitta.block())
        canvas = window.workbench.canvas
        canvas.add_block("ica")
        canvas.select(next(n for n, node in canvas.graph.nodes.items() if node.type == "ica"))
        said = window.anitta.block()
        self.assertEqual(said["type"], "ica")
        self.assertIn("EOG reference", said["settings"])

    def test_one_box_moves_between_the_panel_and_the_page(self):
        window = self.window()
        window.open_mode("Workbench")
        window.rail.beside_button.click()
        box, places = window.anitta.box, window.anitta
        self.assertIs(box.parentWidget(), places.panel)
        self.assertTrue(places.panel.isVisible() and window.rail.beside_button.isChecked())
        window.open_mode("Monitor")                                   # stays open from page to page
        self.assertTrue(places.panel.isVisible())
        places.set_place("main")
        self.assertEqual((window.current_mode(), places.place()), ("Anitta", "main"))
        self.assertIs(box.parentWidget(), places.main)
        self.assertTrue(places.panel.isHidden() and window.rail.beside_button.isHidden())
        places.set_place("panel")                                     # beside the page used before
        self.assertEqual((window.current_mode(), places.place()), ("Monitor", "panel"))
        self.assertIs(window.anitta.box, box)
        window.rail.beside_button.click()
        self.assertTrue(places.panel.isHidden())
        self.assertFalse(window.rail.beside_button.isChecked())

    def test_the_place_says_what_is_missing(self):
        window = self.window()
        window.open_mode("Anitta")
        box = window.anitta.box
        self.assertIn("not started in a test", box.sentence.text())
        self.assertTrue(box.again.isVisible())
        self.assertIsNone(box.web)

    def test_the_next_start_does_not_open_her(self):
        window = self.window()
        window.open_mode("Workbench")
        window.open_mode("Anitta")
        window.close()
        again = self.window()
        self.assertEqual(again.current_mode(), "Workbench")
        self.assertIsNone(again.anitta.box)

    def test_her_page_hears_of_a_move_a_project_and_a_question(self):
        window = self.window()
        window.open_mode("Workbench")
        window.anitta.toggle()
        said = []
        window.anitta.box.web = types.SimpleNamespace(
            is_loaded=True, is_warm=True, page=types.SimpleNamespace(tell=said.append),
            view=QtWidgets.QWidget(), close=lambda: None)
        window.anitta.box.lock = mock.Mock()
        window.anitta.set_place("main")
        window._show_active_project()
        window.anitta.ask("Show the spectrum of C3")
        self.assertEqual([s["type"] for s in said], ["place", "project", "ask"])
        self.assertEqual(said[1]["folder"], str(self.folder))
        self.assertEqual(said[2]["text"], "Show the spectrum of C3")

    # ---------------- a pipeline from her page ----------------

    def pipeline(self, recording="sub-01/rest.edf"):
        graph = templates.TEMPLATES["Band power per condition"]()
        graph.set(graph.sources("load")[0], path=recording)
        return json.dumps(graph.to_dict()), graph.ends()[0]

    def test_a_pipeline_opens_in_a_tab_with_its_block_and_does_not_run(self):
        file = self.folder / "sub-01" / "rest.edf"
        file.parent.mkdir()
        file.write_bytes(b"")
        window = self.window()
        text, node = self.pipeline()
        with mock.patch("eeg.ui.workbench.page.WorkbenchPage.run") as run:
            ok, message = window.anitta.open_pipeline("Spectrum", text, node, True)
        self.assertEqual((ok, message, window.current_mode()), (True, "Opened in the Workbench.", "Workbench"))
        bench = window.workbench
        self.assertEqual(bench.canvas.selected(), node)
        self.assertEqual(Path(bench.graph.params(bench.graph.sources("load")[0])["path"]), file.resolve())
        self.assertFalse(run.called or bench.sheet.busy)
        self.assertTrue(bench.sheet.modified)
        count = len(bench.sheets)
        window.anitta.open_pipeline("Spectrum", text, node, True)          # the same figure clicked twice
        self.assertEqual(len(bench.sheets), count)

    def test_in_the_background_the_page_in_view_stays(self):
        window = self.window()
        window.open_mode("Monitor")
        text, node = self.pipeline()
        ok, message = window.anitta.open_pipeline("Spectrum", text, node, False)
        self.assertTrue(ok)
        self.assertIn("Choose the recording sub-01/rest.edf", message)
        self.assertEqual(window.current_mode(), "Monitor")

    def test_a_recording_of_the_chats_folder_is_found_too(self):
        chat = self.folder / "elsewhere"
        project = self.folder / "project"
        for folder in (chat, project):
            folder.mkdir()
            (folder / "imagery.edf").write_bytes(folder.name.encode())       # two recordings of one name
        prefs.set_setting("recording/folder", str(project))
        window = self.window()
        places = window.anitta
        places.folder_opened(chat)
        places.folder_opened(chat)
        self.assertEqual(places.folders(), [str(project), str(chat)])
        text, node = self.pipeline("imagery.edf")
        self.assertIn("Choose the recording imagery.edf", places.open_pipeline("a", text, node, True)[1])
        ok, message = places.open_pipeline("a", text, node, True, "elsewhere")
        self.assertEqual((ok, message), (True, "Opened in the Workbench."))
        graph = window.workbench.graph
        self.assertEqual(Path(graph.params(graph.sources("load")[0])["path"]), (chat / "imagery.edf").resolve())

    def test_what_is_no_pipeline_opens_nothing(self):
        window = self.window()
        ok, message = window.anitta.open_pipeline("x", "{}", "", True)
        self.assertFalse(ok)
        self.assertTrue(message)
        self.assertEqual(window.current_mode(), "Home")

    # ---------------- Curator ----------------

    def test_curator_is_a_page_and_its_recording_opens_here(self):
        window = self.window()
        with mock.patch.object(window, "open_recording") as opened:
            window.rail.modes["Curator"].click()
            self.assertEqual(window.current_mode(), "Curator")
            window.built("Curator").open_recording.emit("E:/x.edf")
        opened.assert_called_once_with("E:/x.edf")

    def test_curator_can_keep_the_window_open(self):
        window = self.window()
        window.open_mode("Curator")
        FakeCurator.agrees = False
        self.assertFalse(window.close())
        self.assertTrue(window.isVisible())
        FakeCurator.agrees = True
        self.assertTrue(window.close())

    def test_a_curator_that_cannot_be_loaded_is_left_out(self):
        del sys.modules["eeg.ui.curator_page"].CuratorPage
        window = self.window()
        window.open_mode("Curator")
        self.assertEqual(window.current_mode(), "Home")
        self.assertTrue(window.rail.modes["Curator"].isHidden() and window.home.cards["Curator"].isHidden())


class OwnSettingsTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="giova-settings-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def store(self, name):
        return QtCore.QSettings(str(self.folder / name), QtCore.QSettings.Format.IniFormat)

    def test_the_old_values_are_taken_once_and_only_read(self):
        old, new = self.store("old.ini"), self.store("new.ini")
        old.setValue("ui/theme", "light")
        old.setValue("recent/files", ["a", "b"])
        old.sync()
        before = (self.folder / "old.ini").read_bytes()
        self.assertTrue(prefs.take_over(new, old))
        self.assertEqual((new.value("ui/theme"), new.value("recent/files")), ("light", ["a", "b"]))
        new.setValue("ui/theme", "dark")
        old.setValue("graphs/psd_unit", "later")
        self.assertFalse(prefs.take_over(new, old))
        self.assertEqual((new.value("ui/theme"), new.value("graphs/psd_unit")), ("dark", None))
        old.remove("graphs/psd_unit")
        old.sync()
        self.assertEqual((self.folder / "old.ini").read_bytes(), before)

    def test_a_folder_can_stand_in_for_the_computer(self):
        from eeg.ui.profile_box import page_settings
        with mock.patch.dict(os.environ, {prefs.ELSEWHERE: str(self.folder), "QT_QPA_PLATFORM": "windows"}):
            store = page_settings("Curator")
            store.setValue("a", 1)
            store.sync()
            self.assertEqual(prefs.own_folder(), self.folder)
        self.assertTrue((self.folder / "Curator.ini").is_file())


class ImportTests(unittest.TestCase):
    def test_the_window_starts_without_the_web_engine(self):
        """It is heavy, and GIOVA must work where it is missing."""
        code = ("import sys; sys.path.insert(0, {!r})\n"
                "from pyqtgraph.Qt import QtWidgets; app = QtWidgets.QApplication([])\n"
                "from eeg.ui.app import MainWindow; w = MainWindow(); w.show()\n"
                "print([m for m in sys.modules if 'WebEngine' in m or m.startswith('curator')])\n").format(str(ROOT))
        done = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.stdout.strip().splitlines()[-1:], ["[]"], done.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
