"""Curator as a page of GIOVA, on its own made-up data: nothing lost, raw data untouched, one theme.

Run: .venv/Scripts/python -m unittest discover -s tests/curator -p "test_*.py"
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("_MNE_FAKE_HOME_DIR", str(ROOT / "tests" / ".tmp"))
sys.path.insert(0, str(ROOT))

from pyqtgraph.Qt import QtCore, QtWidgets  # noqa: E402

from curator.core import demo, design as ds, library, notes, readers  # noqa: E402
from eeg.ui import preferences as prefs, theme  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

YES = QtWidgets.QMessageBox.StandardButton.Yes
NO = QtWidgets.QMessageBox.StandardButton.No


def wait(until, seconds=20.0):
    """The event loop, until `until()` holds."""
    end = time.monotonic() + seconds
    while not until():
        if time.monotonic() > end:
            raise AssertionError("waited too long")
        app.processEvents()
        time.sleep(0.005)
    app.processEvents()


def answer(button):
    return mock.patch.object(QtWidgets.QMessageBox, "question", return_value=button)


def fingerprint(folder):
    """Every file under `folder` with its content and its time: equal means nothing was written there."""
    return {p.relative_to(folder).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in sorted(Path(folder).rglob("*")) if p.is_file()}


class PageCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._made = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.made = demo.make(Path(cls._made.name))

    @classmethod
    def tearDownClass(cls):
        cls._made.cleanup()

    def setUp(self):
        self.store = prefs.user_settings()
        before = {k: self.store.value(k) for k in self.store.allKeys() if k.startswith("curator/")}
        self.addCleanup(self._restore, before)
        self.store.remove("curator")
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        from eeg.ui.curator_page import CuratorPage
        self.page = CuratorPage()
        # deleteLater alone waits for an event loop that a test never enters: the pages of all tests would pile up
        self.addCleanup(lambda: app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete.value))
        self.addCleanup(self.page.deleteLater)
        self.said = []
        self.page.status_changed.connect(self.said.append)
        self.page.resize(1200, 760)
        self.page.show()

    def _restore(self, before):
        self.store.remove("curator")
        for key, value in before.items():
            self.store.setValue(key, value)

    def example(self):
        """A copy of the example library, open, its first recording read."""
        root = self.tmp / "Example library"
        shutil.copytree(self.made, root)
        self.page.open_library(root)
        wait(lambda: self.page.library.signal.signal is not None)
        return root


class PartsAndLibrary(PageCase):
    def test_importing_the_module_loads_nothing_of_curator(self):
        code = ("import sys, eeg.ui.curator_page; "
                "print([m for m in sys.modules if m.split('.')[0] in ('curator', 'mne', 'scipy')])")
        done = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.stdout.strip(), "[]", done.stderr)

    def test_the_page_starts_empty_and_opens_the_example(self):
        page = self.page
        self.assertIs(page.library.whole.currentWidget(), page.library.start)
        self.assertTrue(page.library_button.isHidden())
        page.library.start.example_button.click()
        wait(lambda: page.library.signal.signal is not None)
        self.assertEqual([page.library.list.item(i).data(QtCore.Qt.ItemDataRole.UserRole)
                          for i in range(page.library.list.count())], ["01", "02"])
        self.assertIn("Example library", page.library_button.text())
        self.assertEqual(self.said[-1], "2 subjects in Example library")
        # the example is no library of the user's: it is not remembered
        from curator.ui.preferences import setting
        self.assertEqual(setting("library/recent"), [])

    def test_a_library_is_remembered_and_offered(self):
        root = self.example()
        self.page._fill_menu()
        self.assertNotIn(root.name, [a.text() for a in self.page.library_menu.actions()])      # it is the open one
        from curator.ui.library_page import StartView
        start = StartView()
        chosen = []
        start.recent_chosen.connect(chosen.append)
        start.recent.itemAt(0).widget().click()
        self.assertEqual(chosen, [str(root)])

    def test_opening_and_looking_writes_nothing(self):
        root = self.tmp / "Example library"
        shutil.copytree(self.made, root)
        before = fingerprint(root)
        self.page.open_library(root)
        for row in (0, 1):
            self.page.library.list.setCurrentRow(row)
            wait(lambda: self.page.library.signal.signal is not None)
            for i in range(self.page.library.tabs.count()):
                self.page.library.tabs.setCurrentIndex(i)
                app.processEvents()
        for key in ("import", "export", "library"):
            self.page.show_part(key)
        self.assertTrue(self.page.closing())
        self.assertEqual(fingerprint(root), before)

    def test_search_and_status_narrow_the_list(self):
        self.example()
        lib = self.page.library
        for text, found in (("nobody", 0), ("2026-12-14", 1), ("odour markers", 1), ("", 2)):
            lib.search.setText(text)
            self.assertEqual(lib.list.count(), found, text)
        lib.notes_view.text.setPlainText("blinks a lot")
        lib.save_notes()
        for text in ("blinks", "2026-12-14"):                      # a saved note does not hide the date
            lib.search.setText(text)
            self.assertEqual(lib.list.count(), 1, text)
        lib.search.clear()
        lib.filter.setCurrentIndex(lib.filter.findData("Ready"))
        self.assertEqual([lib.list.item(i).data(QtCore.Qt.ItemDataRole.UserRole) for i in range(lib.list.count())],
                         ["02"])

    def test_a_status_chosen_in_the_header_is_kept(self):
        root = self.example()
        with mock.patch.object(QtWidgets.QInputDialog, "getText", return_value=("too noisy", True)):
            self.page.library._set_status("Exclude")
        kept = notes.load(root / "01")
        self.assertEqual((kept.status, kept.reason), ("Exclude", "too noisy"))
        self.assertTrue(self.page.library.status.text().startswith("Exclude"))
        self.page.library._set_status("")
        self.assertEqual(notes.load(root / "01").status, "")

    def test_notes_are_saved_when_the_page_is_left(self):
        root = self.example()
        self.page.library.tabs.setCurrentWidget(self.page.library.notes_view)
        self.page.library.notes_view.text.setPlainText("Seen")
        self.assertTrue(self.page.library.dirty)
        self.page.show_part("import")
        self.assertEqual(notes.load(root / "01").text, "Seen")

    def test_notes_that_cannot_be_saved_stay_on_screen(self):
        self.example()
        lib = self.page.library
        lib.notes_view.text.setPlainText("Seen")
        with mock.patch("curator.core.notes.save", side_effect=PermissionError(13, "Access is denied")):
            lib.list.setCurrentRow(1)
            self.assertEqual(lib.subject.code, "01")
            self.assertEqual(lib.list.currentRow(), 0)
            self.assertIn("could not be saved", self.said[-1])
            with answer(NO):
                self.assertFalse(self.page.closing())
        self.assertTrue(self.page.closing())

    def test_time_notes_and_events_move_the_cursor(self):
        self.example()
        lib = self.page.library
        lib._jump_to_event(40.0)
        self.assertEqual(lib.signal.cursor_t, 40.0)
        lib.signal.step_event(1)
        self.assertEqual(lib.signal.cursor_t, 50.0)
        from curator.ui.library_page import TimeNoteDialog

        def fill(dialog):
            dialog.text.setText("blink")
            return True
        with mock.patch.object(TimeNoteDialog, "exec", fill):
            lib.add_time_note(lib.signal.cursor_t)
        self.assertIn((50.0, "blink"), [(n.t_s, n.text) for n in notes.load(lib.subject.folder).time_notes])

    def test_play_moves_on_and_stops_when_the_page_is_hidden(self):
        self.example()
        signal = self.page.library.signal
        signal.toggle_play()
        wait(lambda: signal.cursor_t > 0.05)
        self.page.hide()
        self.assertFalse(signal.timer.isActive())

    def test_a_recording_that_failed_late_does_not_speak_for_the_next(self):
        self.example()
        signal = self.page.library.signal
        text = signal.status.text()
        signal._failed(Path("another.edf"), "broken")
        self.assertEqual(signal.status.text(), text)
        self.assertIsNotNone(signal.signal)


class ToGiova(PageCase):
    def test_the_recording_goes_to_giova_which_reads_it(self):
        root = self.example()
        asked = []
        self.page.open_recording.connect(asked.append)
        self.page.library.giova_button.click()
        self.assertEqual(asked, [str(root / "01" / "eeg" / "01_olfakto.vhdr")])
        from eeg.formats.recordings import load_recording
        recording = load_recording(asked[0])
        self.assertEqual(recording.n_channels, 10)

    def test_a_format_giova_does_not_read_goes_as_edf_and_asks_first(self):
        root = self.example()
        lib = self.page.library
        rec = lib.signal.recording.currentData()
        asked = []
        self.page.open_recording.connect(asked.append)
        with mock.patch.object(rec, "path", rec.path.with_suffix(".cnt")):
            with answer(NO):
                lib.open_in_giova()
            self.assertFalse((self.tmp / "Example library_for_GIOVA").exists())
            with answer(YES):
                lib.open_in_giova()
            wait(lambda: asked)
        written = Path(asked[0])
        self.assertEqual(written.parent, self.tmp / "Example library_for_GIOVA")
        self.assertFalse(written.is_relative_to(root))
        self.assertEqual(len(readers.read_signal(written).channels), 10)


class Designs(PageCase):
    PAPER = {"source": "paper.pdf",
             "design": {"name": "Odours", "conditions": [{"code": "", "name": "Rose", "count": 4},
                                                         {"code": "", "name": "Coffee", "count": 4},
                                                         {"code": "S3", "name": "Lemon", "count": 4}],
                        "baseline_s": 30, "interval_s": 10, "tolerance_s": 1,
                        "sequence": ["Rose", "Coffee", "S3"]},
             "values": [], "missing": ["How long was each odour?"]}

    def write(self, content, name="design.json"):
        path = self.tmp / name
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return path

    def test_a_paper_s_conditions_are_not_lost_for_want_of_a_code(self):
        from curator.ui.design_view import read_design_file
        design, facts = read_design_file(self.write(self.PAPER))
        self.assertEqual([(c.code, c.name, c.count) for c in design.conditions],
                         [("", "Rose", 4), ("", "Coffee", 4), ("S3", "Lemon", 4)])
        self.assertEqual(facts, {"source": "paper.pdf", "missing": ["How long was each odour?"]})

    def test_what_is_no_design_is_said(self):
        from curator.ui.design_view import read_design_file
        bad = json.loads(json.dumps(self.PAPER))
        bad["design"]["conditions"][0]["count"] = "about thirty"
        endless = json.loads(json.dumps(self.PAPER))
        endless["design"]["interval_s"] = float("inf")
        for content in ("{", "[]", {"name": "x"}, {"design": []}, {"design": {}}, bad, endless):
            with self.assertRaises(ValueError):
                read_design_file(self.write(content))
        with self.assertRaises(ValueError):
            read_design_file(self.tmp / "not there.json")

    def test_the_file_goes_through_the_editor_and_the_check_runs_against_it(self):
        from curator.ui.design_view import DesignDialog
        root = self.example()
        seen = []

        def accept(dialog):
            seen.append([dialog.table.cellWidget(r, 0).currentText() for r in range(dialog.table.rowCount())])
            dialog.accept()
            return dialog.result()
        with mock.patch.object(DesignDialog, "exec", accept):
            self.assertTrue(self.page.load_design(self.write(self.PAPER)))
        self.assertEqual(seen, [["S  1", "S  2", "S3"]])           # the recording says which code is Rose
        stored = library.load_config(root)["design"]
        self.assertEqual([c["code"] for c in stored["conditions"]], ["S  1", "S  2", "S3"])
        self.assertEqual(stored["sequence"], ["S  1", "S  2", "S3"])
        view = self.page.library.design
        expected = ds.check(ds.Design.from_dict(stored), view.signal, view.subject)
        self.assertEqual(view.report, expected)
        self.assertEqual(expected.differences, 3)                  # the example's wrong code in trial 5
        self.assertEqual(self.page.library.design_chip.text(), "Design: 3 differences")
        self.assertIs(self.page.library.tabs.currentWidget(), view)

    def test_the_editor_does_not_drop_a_condition_without_its_code(self):
        from curator.ui.design_view import DesignDialog
        dialog = DesignDialog(self.page, ds.Design("", [ds.Condition("", "Vanilla", 3)], sequence=["Vanilla"]))
        dialog.accept()
        self.assertEqual(dialog.result(), 0)
        self.assertIn("Vanilla", dialog.problem.text())
        dialog.table.cellWidget(0, 0).setCurrentText("S 7")
        dialog.accept()
        self.assertEqual(dialog.result(), 1)
        design = dialog.design()
        self.assertEqual((design.conditions, design.sequence), ([ds.Condition("S 7", "Vanilla", 3)], ["S 7"]))
        dialog.order.setText("S7, S9")
        dialog.accept()
        self.assertIn("S9", dialog.problem.text())

    def test_editing_a_design_keeps_the_order_of_its_round(self):
        from curator.ui.design_view import DesignDialog
        self.example()
        view = self.page.library.design
        self.assertEqual(view.design.sequence, ["S1", "S2", "S3"])
        with mock.patch.object(DesignDialog, "exec", return_value=True):
            view.edit_button.click()
        self.assertEqual(view.design.sequence, ["S1", "S2", "S3"])

    def test_the_header_follows_a_new_design_at_once(self):
        self.example()
        view = self.page.library.design
        view._store(ds.Design("x", [ds.Condition("S  1", "", 4)]))
        self.assertEqual(self.page.library.design_chip.text(), "Design matches")
        self.assertEqual(self.page.library.signal.flagged, [])

    def test_a_design_waits_for_the_recording_and_another_library_s_design_can_be_taken(self):
        root = self.tmp / "Example library"
        shutil.copytree(self.made, root)
        self.page.open_library(root)
        from curator.ui.design_view import DesignView
        with mock.patch.object(DesignView, "load_file", return_value=True) as loaded:
            self.page.load_design(self.made / library.CONFIG)
            self.assertFalse(loaded.called)
            wait(lambda: loaded.called)
        self.assertIsNotNone(self.page.library.design.signal)
        from curator.ui.design_view import read_design_file
        self.assertEqual(len(read_design_file(self.made / library.CONFIG)[0].conditions), 3)

    def test_a_dropped_design_is_loaded_and_everything_else_imported(self):
        self.example()
        with mock.patch.object(self.page, "load_design") as loaded:
            self.page.take_drop([self.write(self.PAPER)])
            self.assertEqual(loaded.call_count, 1)
            other = self.write({"kod": "01"}, "oturum.json")
            self.page.take_drop([other])
            self.assertEqual(loaded.call_count, 1)
        self.assertEqual(self.page.current_part(), "import")
        self.assertEqual(self.page.importer.sources, [other])


class RawData(PageCase):
    def raw(self):
        """Mixed raw data: loose files, a device folder and a ZIP."""
        raw = self.tmp / "raw"
        raw.mkdir()
        for path in (self.made / "01" / "eeg").iterdir():
            shutil.copy(path, raw / path.name)
        shutil.copytree(self.made / "01" / "olfactometer", raw / "device")
        with zipfile.ZipFile(raw / "second.zip", "w") as z:
            z.write(self.made / "02" / "eeg" / "02_rest.edf", "02_rest.edf")
        return raw

    def preview(self, sources, target):
        importer = self.page.importer
        self.page.show_part("import")
        importer.add_sources(sources)
        importer.target.setText(str(target))
        importer.preview_button.click()
        wait(lambda: not importer.working)
        return importer

    def test_import_never_writes_into_the_sources(self):
        raw = self.raw()
        before = fingerprint(raw)
        target = self.tmp / "lib"
        importer = self.preview([raw], target)
        self.assertEqual(fingerprint(raw), before)
        self.assertFalse(target.exists())                         # a preview writes nothing at all
        self.assertEqual(importer.table.rowCount(), 3)
        importer.import_button.click()
        # the library is opened by its full path, and TEMP can be a short one (C:\Users\RUNNER~1 on GitHub)
        wait(lambda: self.page.library.root == target.resolve())
        self.assertEqual(fingerprint(raw), before)
        self.assertEqual([s.code for s in self.page.library.subjects], ["01", "02"])
        self.assertEqual(self.page.current_part(), "library")
        self.assertTrue(self.said[-1].startswith("Import done"))
        self.assertEqual((importer.sources, importer.table.rowCount()), ([], 0))

    def test_a_subject_changed_in_the_table_changes_the_place(self):
        importer = self.preview([self.raw()], self.tmp / "lib")
        row = next(r for r in range(3) if importer.table.item(r, 0).text() == "02_rest.edf")
        importer.table.item(row, 2).setText("07")
        self.assertEqual(importer.table.item(row, 3).text(), "07/eeg/")

    def test_a_library_inside_the_raw_data_is_refused_unless_it_is_one_already(self):
        raw = self.raw()
        before = fingerprint(raw)
        for target in (raw, raw / "lib"):
            importer = self.preview([raw], target)
            self.assertIsNone(importer.plan)
            self.assertIn("inside a source", importer.summary.text())
        self.assertEqual(fingerprint(raw), before)
        from curator.ui.import_page import inside_a_source
        self.assertIsNotNone(inside_a_source(raw, [raw / "01_olfakto.vhdr"]))       # a single file's folder too
        root = self.example()
        self.assertIsNone(inside_a_source(root, [root]))            # loose files of a library sorted in place

    def test_move_asks_and_no_means_nothing_happens(self):
        raw = self.raw()
        before = fingerprint(raw)
        importer = self.preview([raw], self.tmp / "lib")
        importer.move.setChecked(True)
        with answer(NO):
            importer.import_button.click()
        self.assertFalse(importer.working)
        self.assertEqual(fingerprint(raw), before)
        with answer(YES):
            importer.import_button.click()
            wait(lambda: self.page.library.root is not None)
        self.assertEqual(sorted(fingerprint(raw)), ["second.zip"])                  # an archive always stays

    def test_two_recordings_of_one_name_and_size_are_told_apart(self):
        # intake takes the same name and size for the same file, and Move would delete the second one
        for folder, byte in (("monday", b"a"), ("tuesday", b"b")):
            (self.tmp / "raw2" / folder).mkdir(parents=True)
            (self.tmp / "raw2" / folder / "05.edf").write_bytes(byte * 400)
        before = fingerprint(self.tmp / "raw2")
        importer = self.preview([self.tmp / "raw2"], self.tmp / "lib2")
        importer.move.setChecked(True)
        with answer(YES):
            importer.import_button.click()
            wait(lambda: not importer.working)
        self.assertIn("Nothing was moved", importer.summary.text())
        self.assertEqual(fingerprint(self.tmp / "raw2"), before)
        importer = self.preview([], self.tmp / "lib2")
        importer.copy.setChecked(True)
        importer.import_button.click()
        wait(lambda: not importer.working)
        self.assertIn("1 not placed", importer.summary.text())
        self.assertEqual(fingerprint(self.tmp / "raw2"), before)

    def test_export_goes_beside_the_library_and_not_over_other_recordings(self):
        root = self.example()
        before = fingerprint(root)
        exporter = self.page.exporter
        self.page.show_part("export")
        out = self.tmp / "Example library_for_GIOVA"
        self.assertEqual(exporter.folder.text(), str(out))
        for refused in (root, root / "01"):
            exporter.folder.setText(str(refused))
            exporter.run_button.click()
            self.assertIsNone(exporter.job)
            self.assertIn("outside the library", exporter.state.text())
        raw = self.tmp / "someones"
        raw.mkdir()
        (raw / "01.edf").write_bytes(b"0       someone else's recording".ljust(300))
        kept = fingerprint(raw)
        exporter.folder.setText(str(raw))
        exporter.run_button.click()
        self.assertIn("not written by Curator", exporter.state.text())
        self.assertEqual(fingerprint(raw), kept)
        exporter.folder.setText(str(out))
        for _twice in range(2):                                    # its own files may be written again
            exporter.run_button.click()
            wait(lambda: not exporter.working)
            self.assertIn("2 of 2 recordings written", exporter.state.text())
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["01.edf", "02.edf", "subjects_summary.csv"])
        self.assertEqual(fingerprint(root), before)

    def test_the_folders_follow_the_library_until_one_is_chosen(self):
        # both libraries have a subject 01: exported into one folder, one would replace the other
        self.example()
        self.page.show_part("export")
        self.page.show_part("import")
        second = self.tmp / "Second"
        shutil.copytree(self.made, second)
        self.page.open_library(second)
        self.page.show_part("export")
        self.page.show_part("import")
        self.assertEqual(self.page.exporter.folder.text(), str(self.tmp / "Second_for_GIOVA"))
        self.assertEqual(self.page.importer.target.text(), str(second))
        self.page.exporter.folder.setText(str(self.tmp / "mine"))
        self.page.open_library(self.tmp / "Example library")
        self.page.show_part("export")
        self.assertEqual(self.page.exporter.folder.text(), str(self.tmp / "mine"))


class EveryControl(PageCase):
    """What the separate Curator could do, operated once each on the page."""

    def test_the_view_of_the_signal(self):
        self.example()
        signal = self.page.library.signal
        view = signal.viewbox

        def span():
            left, right = view.viewRange()[0]
            return left, right - left
        signal.show_window(0.0, glide=False)
        self.assertAlmostEqual(span()[1], 10.0, places=3)
        signal.window.setCurrentIndex(signal.window.findData(30.0))
        wait(lambda: abs(span()[1] - 30.0) < 1e-3)
        signal.window.setCurrentIndex(1)
        wait(lambda: abs(span()[1] - 10.0) < 1e-3)

        class Wheel:
            def __init__(self, delta, keys):
                self._delta, self._keys = delta, keys

            def delta(self):
                return self._delta

            def modifiers(self):
                return self._keys

            def scenePos(self):
                return view.sceneBoundingRect().center()

            def accept(self):
                pass
        keys = QtCore.Qt.KeyboardModifier
        before = span()
        view.wheelEvent(Wheel(-120, keys.NoModifier))
        self.assertAlmostEqual(span()[0], before[0] + 1.5, places=3)
        view.wheelEvent(Wheel(120, keys.ControlModifier))
        self.assertAlmostEqual(span()[1], 8.0, places=3)

        raw = signal.filtered.copy()
        for box in (signal.high, signal.low, signal.notch):
            box.setCurrentIndex(0)
        import numpy as np
        self.assertFalse(np.allclose(raw, signal.filtered))
        top = view.viewRange()[1][1]
        signal.scale.setCurrentIndex(signal.scale.currentIndex() + 1)
        self.assertGreater(view.viewRange()[1][1], top)
        from eeg.ui.headmap import ChannelSelectorDialog
        with mock.patch.object(ChannelSelectorDialog, "ask", return_value=[0, 3]):
            signal.channels_button.click()
        self.assertEqual((signal.shown, len(signal.filtered)), ([0, 3], 2))

    def test_the_player(self):
        self.example()
        signal = self.page.library.signal
        signal.viewbox.clicked.emit(20.0)
        self.assertEqual(signal.cursor_t, 20.0)
        signal.forward_button.click()
        self.assertEqual(signal.cursor_t, 30.0)
        signal.back_button.click()
        signal.next.click()
        self.assertEqual(signal.cursor_t, 30.0)
        signal.next.click()
        signal.previous.click()
        self.assertEqual(signal.cursor_t, 30.0)
        signal.cursor.setValue(33.0)                    # dragged
        self.assertEqual(signal.cursor_t, 33.0)
        from pyqtgraph.Qt import QtTest
        bar = signal.timebar
        QtTest.QTest.mouseClick(bar, QtCore.Qt.MouseButton.LeftButton,
                                pos=QtCore.QPoint(int(bar._x(100.0)), bar.height() // 2))
        self.assertAlmostEqual(signal.cursor_t, 100.0, delta=0.3)
        signal.speed.setCurrentIndex(signal.speed.count() - 1)
        start = signal.cursor_t
        began = time.monotonic()
        signal.play_button.click()
        wait(lambda: time.monotonic() - began > 0.4)
        signal.play_button.click()
        self.assertGreater(signal.cursor_t - start, 0.4)       # faster than the clock
        self.assertFalse(signal.timer.isActive())

    def test_notes_with_tags_fields_and_time_notes(self):
        root = self.example()
        lib, form = self.page.library, self.page.library.notes_view
        form.name.setText("Changed")
        form.name.textEdited.emit("Changed")
        self.assertTrue(lib.dirty)
        form._tag_buttons["Artifact"].click()
        with mock.patch.object(QtWidgets.QInputDialog, "getText", return_value=("Drowsy", True)):
            form._add_tag()
        self.assertTrue(form._tag_buttons["Artifact"].isChecked())       # ticked, not saved yet
        form._tag_buttons["Drowsy"].click()
        from curator.ui.subject_views import FieldDialog
        form._field_edits["MMSE score"].setText("28")
        with mock.patch.object(FieldDialog, "exec", return_value=True), \
                mock.patch.object(FieldDialog, "entry", return_value={"name": "Sleep", "when": "before", "hint": "h"}):
            form._add_field()
        form._field_edits["Sleep"].setText("7")
        self.assertEqual(form.time_list.topLevelItemCount(), 1)
        form.time_list.itemDoubleClicked.emit(form.time_list.topLevelItem(0), 0)
        self.assertIs(lib.tabs.currentWidget(), lib.signal)
        self.assertAlmostEqual(lib.signal.cursor_t, notes.load(root / "01").time_notes[0].t_s)
        form.time_list.setCurrentItem(form.time_list.topLevelItem(0))
        form._remove_time_note()
        lib.save_button.click()
        kept = notes.load(root / "01")
        self.assertEqual((kept.name, sorted(kept.tags), kept.time_notes), ("Changed", ["Artifact", "Drowsy"], []))
        self.assertEqual((kept.fields["MMSE score"], kept.fields["Sleep"]), ("28", "7"))
        config = library.load_config(root)
        self.assertIn("Drowsy", config["tags"])
        self.assertIn("Sleep", [f["name"] for f in config["fields"]])

    def test_events_and_design_rows_lead_to_the_signal(self):
        self.example()
        lib = self.page.library
        table = lib.events.table
        self.assertEqual(table.topLevelItemCount(), 12)
        table.itemDoubleClicked.emit(table.topLevelItem(2), 0)
        self.assertEqual((lib.signal.cursor_t, lib.tabs.currentWidget()), (50.0, lib.signal))
        rows = lib.design.rows
        lib.design.only.setChecked(True)
        self.assertEqual([rows.topLevelItem(i).text(0) for i in range(rows.topLevelItemCount())], ["5"])
        rows.itemDoubleClicked.emit(rows.topLevelItem(0), 0)
        self.assertEqual(lib.signal.cursor_t, 70.0)
        lib.design.strip.clicked.emit(90.0)
        self.assertEqual(lib.signal.cursor_t, 90.0)
        lib.design_chip.click()
        self.assertIs(lib.tabs.currentWidget(), lib.design)

    def test_a_design_from_the_session_and_from_a_recording(self):
        from curator.ui.design_view import DesignDialog
        self.example()
        view = self.page.library.design
        with mock.patch.object(DesignDialog, "exec", return_value=True):
            view.recording_action.trigger()
            self.assertEqual(view.report.differences, 0)               # the recording against itself
            view.session_action.trigger()
        self.assertEqual([c.count for c in view.design.conditions], [4, 4, 4])
        self.assertEqual(view.report.differences, 3)

    def test_files_and_folders(self):
        root = self.example()
        lib = self.page.library
        extra = self.tmp / "form.pdf"
        extra.write_bytes(b"scan")
        with mock.patch.object(QtWidgets.QFileDialog, "getOpenFileNames", return_value=([str(extra)], "")):
            lib.files.attach_wanted.emit()
        self.assertEqual([p.read_bytes() for p in (root / "01").rglob("form.pdf")], [b"scan"])
        self.assertTrue(extra.is_file())
        opened = []
        from pyqtgraph.Qt import QtGui
        with mock.patch.object(QtGui.QDesktopServices, "openUrl", lambda url: opened.append(Path(url.toLocalFile()))):
            lib.folder_button.click()
            self.page.show_part("export")
            self.page.exporter.folder.setText(str(self.tmp))
            self.page.exporter.open_button.click()
        self.assertEqual(opened, [root / "01", self.tmp])

    def test_the_session_of_the_device(self):
        self.example()
        view = self.page.library.session
        self.assertEqual(len(view.flow.getPlotItem().listDataItems()), 2)
        self.assertIn("EXAMPLE REPORT", view.report.toPlainText())

    def test_a_real_drop_on_the_page(self):
        from pyqtgraph.Qt import QtGui
        data = QtCore.QMimeData()
        data.setUrls([QtCore.QUrl.fromLocalFile(str(self.tmp))])
        where, keys = QtCore.QPointF(50, 50), QtCore.Qt.KeyboardModifier.NoModifier
        copy, left = QtCore.Qt.DropAction.CopyAction, QtCore.Qt.MouseButton.LeftButton
        enter = QtGui.QDragEnterEvent(where.toPoint(), copy, data, left, keys)
        app.sendEvent(self.page, enter)
        self.assertTrue(enter.isAccepted())
        app.sendEvent(self.page, QtGui.QDropEvent(where, copy, data, left, keys))
        self.assertEqual((self.page.current_part(), self.page.importer.sources), ("import", [self.tmp]))
        self.page.importer.clear_button.click()
        self.assertEqual(self.page.importer.sources, [])

    def test_the_rules_of_the_import(self):
        raw = self.tmp / "raw"
        (raw / "S7").mkdir(parents=True)
        (raw / "S7" / "x12run.edf").write_bytes(b"1" * 300)
        importer = self.page.importer
        importer.add_sources([raw])
        importer.target.setText(str(self.tmp / "lib"))
        found = []
        for rule, pattern in (("folder", ""), ("pattern", r"^x(\d+)")):
            importer.rule.setCurrentIndex(importer.rule.findData(rule))
            importer.pattern.setText(pattern)
            importer.preview()
            wait(lambda: not importer.working)
            found.append(importer.table.item(0, 2).text())
        self.assertEqual(found, ["S7", "12"])

    def test_the_choices_of_the_export(self):
        root = self.example()
        shutil.copy(root / "02" / "eeg" / "02_rest.edf", root / "02" / "eeg" / "02_second.edf")
        self.page.open_library(root)
        self.page.show_part("export")
        exporter = self.page.exporter
        exporter._check_all(False)
        exporter.run_button.click()
        self.assertFalse(exporter.working)
        exporter.list.item(1).setCheckState(QtCore.Qt.CheckState.Checked)
        exporter.which.setCurrentIndex(1)                               # every recording
        exporter.summary.setChecked(False)
        exporter.run_button.click()
        wait(lambda: not exporter.working)
        out = Path(exporter.folder.text())
        self.assertEqual(len(list(out.glob("02*.edf"))), 2)
        self.assertEqual(list(out.glob("01*")) + list(out.glob("*.csv")), [])
        self.assertFalse(exporter.log.isHidden())


class Closing(PageCase):
    def test_a_running_import_is_asked_about_and_ends_between_two_files(self):
        raw = self.tmp / "raw"
        raw.mkdir()
        for i in range(1, 31):
            (raw / "{:02d}.edf".format(i)).write_bytes(bytes([i]) * 1000)
        before = fingerprint(raw)
        importer = self.page.importer
        importer.add_sources([raw])
        importer.target.setText(str(self.tmp / "lib"))
        importer.preview()
        wait(lambda: not importer.working)
        from curator.core import intake
        slow = intake._place_file

        def place(*args):
            time.sleep(0.05)
            return slow(*args)
        with mock.patch.object(intake, "_place_file", place):
            importer.run()
            wait(lambda: importer.done_so_far[0] >= 2)
            self.assertFalse(importer.add_sources([self.tmp]))      # the plan it works on is left alone
            self.assertFalse(importer.sources_box.isEnabled())
            with answer(NO):
                self.assertFalse(self.page.closing())
            self.assertTrue(importer.job.running)
            with answer(YES) as asked:
                self.assertTrue(self.page.closing())
            self.assertIn("of 30 done", asked.call_args[0][2])
        placed = [p for p in (self.tmp / "lib").rglob("*.edf")]
        self.assertTrue(0 < len(placed) < 30)
        self.assertTrue(all(p.read_bytes() == (raw / p.name).read_bytes() for p in placed))
        self.assertEqual(fingerprint(raw), before)
        wait(lambda: not importer.working)
        self.assertIn("Stopped after", importer.summary.text())
        self.assertIsNone(importer.plan)

    def test_with_nothing_running_it_closes_without_a_question(self):
        self.example()
        with answer(NO) as asked:
            self.assertTrue(self.page.closing())
        self.assertFalse(asked.called)


class SettingsAndTheme(PageCase):
    def test_the_separate_curator_s_settings_are_read_once_and_never_written(self):
        from curator.ui import preferences as own
        path = self.tmp / "old.ini"
        old = QtCore.QSettings(str(path), QtCore.QSettings.Format.IniFormat)
        old.setValue("library/recent", [str(self.made)])
        old.setValue("import/rule", "folder")
        old.setValue("ui/theme", "light")
        old.sync()
        before = path.read_bytes()
        self.store.remove("curator")
        old = QtCore.QSettings(str(path), QtCore.QSettings.Format.IniFormat)
        with mock.patch.object(own, "_old_store", return_value=old):
            self.assertEqual(own.setting("import/rule"), "folder")
            self.assertEqual(own.recent_libraries(), [str(self.made)])
            own.set_setting("import/rule", "name")
            own.remember_library(self.tmp)
        old.sync()
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(own.take_over(old))                       # once
        self.assertEqual(own.setting("import/rule"), "name")
        self.assertNotEqual(self.store.value("ui/theme"), "light")      # the theme is GIOVA's

    def test_a_change_of_theme_reaches_the_whole_page(self):
        self.example()
        page, lib = self.page, self.page.library
        before = theme.window_is_dark()
        try:
            for name in ("light", "dark"):
                theme.set_theme(name)
                theme.use_theme(app)
                app.processEvents()
                other = theme.DARK if name == "light" else theme.LIGHT
                for widget in [page] + page.findChildren(QtWidgets.QWidget):
                    style = widget.styleSheet()
                    for role in ("subtle", "strong", "card", "line", "warning"):
                        self.assertNotIn(other[role], style, (name, role, widget))
                self.assertIn(theme.color("strong"), lib.title.styleSheet())
                self.assertEqual(lib.signal.plot.backgroundBrush().color().name().lower(),
                                 theme.color("plot").lower())
                self.assertEqual(lib.signal.plot.getAxis("bottom").textPen().color().name().lower(),
                                 theme.color("plot_text").lower())
                self.assertIsNotNone(lib.signal.signal)            # what was open stays open
                self.assertEqual(lib.subject.code, "01")
        finally:
            theme.set_theme("dark" if before else "light")
            theme.use_theme(app)
            app.setStyleSheet("")

    def test_one_look_no_copies_of_giova(self):
        ui = ROOT / "curator" / "ui"
        self.assertEqual([p.name for p in ui.iterdir() if p.stem in (
            "app", "axes", "fonts", "headmap", "rail", "splash", "theme", "widgets", "assets")], [])

    def test_help_shows_curator_s_topic(self):
        from eeg.ui.help_dialog import HelpBrowser
        self.page.open_help()
        shown = [b.toPlainText() for b in self.page.findChildren(HelpBrowser)]
        self.assertEqual(len(shown), 1)
        self.assertIn("How a subject is told", shown[0])


if __name__ == "__main__":
    unittest.main()
