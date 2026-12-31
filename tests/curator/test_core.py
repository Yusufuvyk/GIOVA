"""Curator's core on made up data only: intake, library, notes, readers, EDF+ export."""
import json
import shutil
import sys
import zipfile
from pathlib import Path

import numpy as np
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from curator.core import demo, design, export, intake, library, notes, readers  # noqa: E402


def _files(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


class CoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = tmp_path = Path(self._tmp.name)
        self.example = demo.make(tmp_path / "made")

    def tearDown(self):
        self._tmp.cleanup()

    def test_example_library_reads(self):
        subjects = library.scan_library(self.example)
        assert [s.code for s in subjects] == ["01", "02"]
        first, second = subjects
        assert first.status == "Valid" and first.name == "Example"
        assert ("Protocol", "Three odours") in first.details
        assert second.recorded == "2026-12-10 09:15:00" and second.duration_s == 180.0
        signal = readers.read_signal(library.main_recording(first).path)
        assert signal.fs == 250 and len(signal.channels) == 10
        assert library.event_label(first, signal.events[0].label) == "S1 Rose"

    def test_intake_mixed_folders_and_nested_zip(self):
        messy = self.tmp_path / "messy"
        messy.mkdir()
        for p in (self.example / "01" / "eeg").iterdir():
            shutil.copy(p, messy / p.name)
        shutil.copytree(self.example / "01" / "olfactometer", messy / "device")
        (messy / "readme.txt").write_text("x")
        (messy / "01_consent.pdf").write_bytes(b"pdf")
        inner = self.tmp_path / "inner.zip"
        with zipfile.ZipFile(inner, "w") as z:
            z.write(self.example / "02" / "eeg" / "02_rest.edf", "x/sub-002_task-rest_eeg.edf")
        with zipfile.ZipFile(self.tmp_path / "outer.zip", "w") as z:
            z.write(inner, "batch/inner.zip")
        lib = self.tmp_path / "lib"
        with intake.scan([messy, self.tmp_path / "outer.zip"], lib) as plan:
            assert plan.zips == 2
            assert plan.subjects() == ["01", "002"]
            assert plan.unsorted() == 1
            report = intake.apply(plan)
        assert not report.errors
        got = _files(lib)
        assert "01/eeg/01_olfakto.vhdr" in got and "01/eeg/01_olfakto.eeg" in got
        assert "01/olfactometer/20261214_103000_01/oturum.json" in got
        assert "01/files/01_consent.pdf" in got
        assert "002/eeg/sub-002_task-rest_eeg.edf" in got
        assert "_unsorted/readme.txt" in got
        assert (self.tmp_path / "outer.zip").is_file() and (messy / "01_olfakto.vhdr").is_file()   # copied, not moved
        with intake.scan([messy], lib) as again:                                            # nothing new
            assert {r.state for r in again.rows} <= {"already there", "adds to existing"}
            second = intake.apply(again)
        assert second.copied == 0 and _files(lib) == got

    def test_leading_zeros_and_retries_join_one_subject(self):
        src = self.tmp_path / "src"
        src.mkdir()
        edf = self.example / "02" / "eeg" / "02_rest.edf"
        for name in ("007_rest.edf", "07_task.edf", "007_2.edf"):
            shutil.copy(edf, src / name)
        with intake.scan([src], self.tmp_path / "lib") as plan:
            assert plan.subjects() == ["07"]
            intake.apply(plan)
        assert len(list((self.tmp_path / "lib" / "07" / "eeg").iterdir())) == 3

    def test_pattern_rule_and_never_overwrite(self):
        src = self.tmp_path / "src"
        src.mkdir()
        edf = self.example / "02" / "eeg" / "02_rest.edf"
        shutil.copy(edf, src / "S003R01.edf")
        shutil.copy(edf, src / "S003R02.edf")
        lib = self.tmp_path / "lib"
        rule = intake.Rule(intake.BY_PATTERN, r"^(S\d+)")
        with intake.scan([src], lib, rule) as plan:
            assert plan.subjects() == ["S003"]
            intake.apply(plan)
        (src / "S003R01.edf").write_bytes(b"different")
        with intake.scan([src / "S003R01.edf"], lib, rule) as plan:
            assert plan.rows[0].state == "renamed"
            intake.apply(plan)
        names = sorted(p.name for p in (lib / "S003" / "eeg").iterdir())
        assert names == ["S003R01.edf", "S003R01_2.edf", "S003R02.edf"]
        assert (lib / "S003" / "eeg" / "S003R01.edf").stat().st_size == edf.stat().st_size

    def test_zip_cannot_write_outside(self):
        bad = self.tmp_path / "bad.zip"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("../escape.txt", "x")
            z.writestr("ok/01_a.txt", "x")
        folder, _ = intake.extract_zip(bad, self.tmp_path / "out")
        assert not (self.tmp_path / "out" / "escape.txt").exists() and (folder / "ok" / "01_a.txt").is_file()

    def test_legacy_notes_are_read_and_kept(self):
        folder = self.tmp_path / "05"
        (folder / "eeg").mkdir(parents=True)
        legacy = {"custom_name": "Name", "status_override": "TEKRAR İNCELE", "status_reason": "noise",
                  "general_note": "g", "tags": ["Artefakt"], "mmse": {"score": "27"},
                  "smell_test": {"total_score": "30", "classification": "Belirtilmedi"},
                  "timestamp_notes": [{"id": "a", "t_s": 12.5, "text": "blink", "tag": "Artefakt",
                                       "recording": "eeg/05.vhdr"}]}
        (folder / "notlar.json").write_text(json.dumps(legacy), encoding="utf-8")
        n = notes.load(folder)
        assert (n.name, n.status, n.reason) == ("Name", "Check again", "noise")
        assert n.fields == {"MMSE score": "27", "Smell test total": "30"}
        assert n.time_notes[0].recording == "eeg/05.vhdr" and n.time_notes[0].t_s == 12.5
        notes.save(folder, n)
        assert json.loads((folder / "notlar.json").read_text(encoding="utf-8")) == legacy
        assert notes.load(folder).status == "Check again"

    def test_export_reads_back_with_mne(self):
        import mne
        subjects = library.scan_library(self.example)
        report = export.export(subjects, self.tmp_path / "out")
        assert [r.error for r in report.results] == ["", ""]
        raw = mne.io.read_raw_edf(self.tmp_path / "out" / "01.edf", preload=True, verbose="ERROR")
        labels = list(raw.annotations.description)
        assert "S1 Rose" in labels and "Note: Artifact Eye movement" in labels
        assert raw.info["sfreq"] == 250
        original = readers.read_signal(library.main_recording(subjects[0]).path)
        back = raw.get_data()[0] * 1e6
        assert np.max(np.abs(back[: original.n_samples] - original.data[0])) < 0.05
        header = (self.tmp_path / "out" / "01.edf").read_bytes()[8:88].decode("ascii")
        assert "Example" not in header and header.startswith("01 ")
        summary = (self.tmp_path / "out" / "subjects_summary.csv").read_text(encoding="utf-8-sig")
        assert "Example" not in summary and "Smell test total" in summary

    def test_design_from_session_matches_and_shows_differences(self):
        subject = library.scan_library(self.example)[0]
        session = subject.profiles["olfactometer"][-1]
        plan = design.from_session(session)
        self.assertEqual([(c.code, c.name, c.count) for c in plan.conditions],
                         [("S1", "Rose", 4), ("S2", "Coffee", 4), ("S3", "Lemon", 4)])
        self.assertEqual((plan.baseline_s, plan.interval_s), (30.0, 10.0))
        signal = readers.read_signal(library.main_recording(subject).path)
        report = design.check(plan, signal, subject)
        # the example gives trial 5 the code of odour 3 instead of 2: both counts are off by one, and said so
        off = {line.check: line.why for line in report.lines if line.state == design.DIFFERS}
        self.assertEqual(off, {"Count of S2 Coffee": "1 missing", "Count of S3 Lemon": "1 more than planned",
                               "Order of stimuli": "see the events marked below"})
        wrong = [r for r in report.rows if r.state == design.DIFFERS]
        self.assertEqual([(r.t_s, r.why) for r in wrong], [(70.0, "S2 Coffee expected here by the order")])
        # one odour missing and one too early: both named, with the reason
        signal.events = [e for e in signal.events if e.t_s != 60.0]
        signal.events[0].t_s = 20.0
        report = design.check(plan, signal, subject)
        whys = " | ".join(line.why for line in report.lines if line.state == design.DIFFERS)
        self.assertIn("1 missing", whys)
        self.assertIn("early", whys)
        self.assertTrue(report.flagged_times)
        again = design.Design.from_dict(plan.to_dict())
        self.assertEqual(again.describe(), plan.describe())

    def test_design_from_a_good_recording(self):
        subject = library.scan_library(self.example)[1]
        signal = readers.read_signal(subject.recordings[0].path)
        plan = design.from_recording(signal, subject)
        self.assertEqual({(c.code, c.count) for c in plan.conditions}, {("Eyes open", 2), ("Eyes closed", 1)})
        self.assertEqual(design.check(plan, signal, subject).differences, 0)

    def test_fields_keep_when_they_are_taken(self):
        config = library.load_config(self.example)
        self.assertEqual(config["fields"][0], {"name": "MMSE score", "when": "before", "hint": "0 to 30"})
        config["fields"].append("Plain old field")
        library.save_config(self.example, config)
        again = library.load_config(self.example)
        self.assertEqual(again["fields"][-1], {"name": "Plain old field", "when": "other", "hint": ""})


if __name__ == "__main__":
    unittest.main()
