"""Accelerometer channels a file types as EEG, the motion plot's sweep, and why trials are left out.

Run: .venv/Scripts/python -m unittest discover -s tests -p "test_*.py"
"""
import os
from pathlib import Path
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from test_epochs import app  # noqa: E402
from test_trial_analysis import scratch  # noqa: E402
from eeg.pipeline.data import left_out_line, reason_kind  # noqa: E402


def accelerometer_typed_as_eeg(directory, fs=500.0, seconds=10):
    """A file whose writer typed every channel EEG, accelerometer included (as LiveAmp EDF exports do)."""
    import mne
    names = ["Fz", "Cz", "x_dir", "y_dir", "z_dir"]
    rng = np.random.default_rng(0)
    data = rng.normal(0, 10e-6, (len(names), int(fs * seconds)))
    data[2:] = 1.0 + rng.normal(0, 0.01, (3, data.shape[1]))     # huge next to EEG, as in the files
    raw = mne.io.RawArray(data, mne.create_info(names, fs, ["eeg"] * len(names)), verbose=False)
    path = Path(directory) / "rec_raw.fif"
    raw.save(path, verbose=False)
    return path


class AccelerometerTypedAsEegTests(unittest.TestCase):
    def test_kept_as_motion_not_as_eeg(self):
        from eeg.formats.mne_io import load
        with scratch() as directory:
            recording = load(accelerometer_typed_as_eeg(directory))
        self.assertEqual(recording.channel_names, ["Fz", "Cz"])
        self.assertEqual(recording.motion_names, ["x_dir", "y_dir", "z_dir"])
        self.assertEqual(recording.motion.shape, (3, recording.n_samples))
        self.assertTrue(any("x_dir" in line for line in recording.reading))


class LeftOutLineTests(unittest.TestCase):
    def test_says_why_in_a_word(self):
        self.assertEqual(reason_kind("Amplitude > 100 µV (Fz)"), "amplitude")
        self.assertEqual(reason_kind("Motion > 50 mg (x_dir)"), "motion")
        self.assertEqual(reason_kind("Marked BAD_motion in the file"), "marked bad")
        self.assertEqual(left_out_line([("40", "A", "Outside recording"), ("41", "B", "Outside recording")]),
                         "2 left out: outside")
        self.assertEqual(left_out_line([("1", "A", "Amplitude > 100 µV (Fz)"), ("2", "A", "Amplitude > 100 µV (Cz)"),
                                        ("9", "A", "Outside recording")]),
                         "3 left out: 2 amplitude, 1 outside")

    def test_block_caption_and_result(self):
        from eeg.pipeline.data import Epochs
        from eeg.ui.workbench.previews import result_line
        epochs = Epochs(np.zeros((2, 1, 10)), 100.0, ["Fz"], ["A", "A"], 0.0, ["1", "2"],
                        [("3", "A", "Outside recording")])
        self.assertEqual(result_line(epochs), "2 trials · 1 left out: outside")
        self.assertIn("1 left out: outside", epochs.describe())
        self.assertNotIn("rejected", epochs.describe())


class MotionSweepTests(unittest.TestCase):
    def setUp(self):
        app()

    def test_motion_sweeps_with_the_traces(self):
        from eeg.ui.live_views import MotionView, motion_summary
        from eeg.ui.plots import TimeSeriesView
        fs, window = 100.0, 1000                               # a 10 s window
        view = MotionView()
        view.configure(["x_dir", "y_dir", "z_dir"], ["a.u."] * 3)
        self.assertEqual(view._plots[0].getAxis("left").labelText, "Motion (a.u.)")    # not a gyroscope
        data = np.vstack([np.arange(window, dtype=float)] * 3)
        position = 2550                                        # the stream's sample count at the newest sample
        view.draw(data, fs, position=position, window=window)
        x, _ = view._curves[0][1].getData()
        self.assertTrue((x >= 0).all() and (x < window / fs).all())
        # the newest sample sits where the traces put it: slot position mod window, the cursor on it
        self.assertAlmostEqual(view._cursors[0].value(), (position % window) / fs)
        self.assertTrue(view._cursors[0].isVisible())
        # left of the cursor the newest stretch, then a gap of the traces' size ahead of it
        gap = int(window * TimeSeriesView.SWEEP_GAP)
        self.assertFalse(((x > (position % window) / fs) & (x < (position % window + gap - 1) / fs)).any())
        view.draw(data, fs)                                    # scrolling: no cursor
        self.assertFalse(view._cursors[0].isVisible())
        self.assertNotIn("rotation", motion_summary(data, fs, ["a.u."] * 3))


if __name__ == "__main__":
    unittest.main()
