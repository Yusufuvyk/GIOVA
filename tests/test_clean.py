"""Cleaning by rule: mains subtracted as sinusoids, PREP's and FASTER's criteria, the blocks that use them and the
two Cleaning profiles.

Line noise and interpolation are compared with MNE-Python, which computes them on its own, PREP with the answer of
PyPREP, its published Python version, and FASTER with that of its authors' MATLAB functions, each to the same
recording. The criteria are tried on synthetic EEG (smooth fields of a few sources over the head) with channels,
components and trials spoilt on purpose: what was spoilt must be found, and for the right reason.
"""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("_MNE_FAKE_HOME_DIR", str(ROOT / "tests" / ".tmp"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import mne  # noqa: E402
import numpy as np  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from test_pipeline import save_fif  # noqa: E402
from test_trial_analysis import scratch  # noqa: E402
from eeg.core.epochs import EventTable  # noqa: E402
from eeg.core.sources import Recording  # noqa: E402
from eeg.pipeline import Graph, Runner, batch, clean, compute, literature, provenance  # noqa: E402
from eeg.pipeline.data import Epochs, left_out_line  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
FS = 250.0
SIXTEEN = ["Fp1", "Fp2", "F7", "F8", "F3", "F4", "T7", "T8", "C3", "C4", "P7", "P8", "P3", "P4", "O1", "O2"]
CAP = mne.channels.make_standard_montage("biosemi64").ch_names


def fields(names=CAP, seconds=60, seed=0, sources=60, fs=FS, noise=1.0):
    """EEG-like µV: 1/f sources all around the head, each a smooth field over it, and a little noise of every sensor's
    own, whose size differs from one to the next as electrodes' does."""
    rng = np.random.default_rng(seed)
    places = mne.channels.make_standard_montage("standard_1005").get_positions()["ch_pos"]
    places = np.array([places[n] for n in names])
    places = places - np.mean(list(places), axis=0)
    places /= np.linalg.norm(places, axis=1, keepdims=True)
    turn, height = np.arange(sources) * np.pi * (3 - np.sqrt(5)), 1 - (2 * np.arange(sources) + 1) / sources
    towards = np.c_[np.cos(turn) * np.sqrt(1 - height ** 2), np.sin(turn) * np.sqrt(1 - height ** 2), height]
    spread = np.exp((places @ towards.T - 1) * 4) * rng.choice([-1, 1], sources)
    n = int(fs * seconds)
    freqs = np.fft.rfftfreq(n, 1 / fs)
    waves = np.fft.irfft((rng.normal(size=(sources, freqs.size)) + 1j * rng.normal(size=(sources, freqs.size)))
                         / np.maximum(freqs, 1), n)
    x = spread @ (waves / waves.std(axis=1, keepdims=True))
    own = rng.uniform(0.5, 1.5, (len(names), 1)) * noise
    return x / x.std() * 15 + own * rng.normal(size=x.shape)


def recording(x, names, events=None, fs=FS):
    return Recording(x, fs, names, events=events)


def cues(trials, every=4.0):
    return EventTable(np.arange(trials) * every, labels=(["left", "right"] * trials)[:trials])


class LineNoiseTests(unittest.TestCase):
    def test_the_same_numbers_as_mne(self):
        rng = np.random.default_rng(1)
        for fs, seconds in ((512.0, 33.3), (250.0, 47.0), (255.0, 31.0), (500.0, 4.0)):
            n = int(fs * seconds)
            x = np.cumsum(rng.normal(size=(3, n)), axis=1) + 20 * np.sin(2 * np.pi * 50.02 * np.arange(n) / fs)
            lines = [f for f in (50.0, 100.0, 150.0, 200.0, 250.0) if f < fs / 2]
            for width in (0.0, 2.0):
                with self.subTest(fs=fs, width=width):
                    theirs = mne.filter.notch_filter(x.copy(), fs, freqs=lines, method="spectrum_fit", mt_bandwidth=2,
                                                     filter_length="10s", notch_widths=width or None,
                                                     verbose="error")
                    self.assertGreater(np.abs(x - theirs).max(), 5)                 # there was something to take
                    np.testing.assert_allclose(clean.subtract_mains(x, fs, 50.0, width), theirs, atol=1e-8)

    def test_mains_and_every_harmonic_go_and_their_neighbours_stay(self):
        fs = 1000.0
        t = np.arange(int(30 * fs)) / fs
        brain = sum(np.sin(2 * np.pi * f * t) for f in (10, 45, 55, 95, 105, 230))[None]
        np.testing.assert_allclose(clean.subtract_mains(brain, fs), brain, atol=0.01)
        for line in range(50, 500, 50):
            mains = 8 * np.sin(2 * np.pi * line * t + line)[None]
            left = clean.subtract_mains(brain + mains, fs) - brain
            with self.subTest(line=line):                   # the method's own rest: 1% at 50 Hz, 7% at 450 Hz
                self.assertLess(left.std(), (0.02 if line == 50 else 0.08) * mains.std())

    def test_gaps_stay_gaps_and_nothing_is_fitted_across_them(self):
        t = np.arange(int(20 * FS)) / FS
        x = np.vstack([np.sin(2 * np.pi * 9 * t) + 5 * np.sin(2 * np.pi * 50 * t)] * 2)
        x[:, 1000:1200] = np.nan
        x[1, 3000:3010] = np.nan                                        # one channel's own gap
        out = clean.subtract_mains(x, FS)
        np.testing.assert_array_equal(np.isnan(out), np.isnan(x))
        np.testing.assert_allclose(out[0, 1200:], clean.subtract_mains(x[:1, 1200:], FS)[0], atol=1e-9)
        self.assertLess(np.nanmax(np.abs(out[:, 300:700] - np.sin(2 * np.pi * 9 * t[300:700]))), 0.05)

    def test_nothing_to_do_gives_the_same_samples(self):
        x = np.random.default_rng(0).normal(size=(2, 900))
        for fs, mains in ((90.0, 50.0), (100.0, 50.0), (250.0, 0.0)):       # above or at Nyquist; off
            np.testing.assert_array_equal(clean.subtract_mains(x, fs, mains), x)

    def test_the_recording_given_is_not_changed(self):
        raw = recording(np.random.default_rng(0).normal(size=(2, 5000)), ["C3", "C4"])
        before = raw.data.copy()
        compute.remove_mains(raw)
        np.testing.assert_array_equal(raw.data, before)


class SplineTests(unittest.TestCase):
    def test_interpolating_gives_mnes_numbers(self):
        rng = np.random.default_rng(2)
        for names, bad in ((CAP, ["Fz", "P8", "T7"]), (SIXTEEN[:8], ["F3"]), ([n.upper() for n in SIXTEEN], ["O1"])):
            x = rng.normal(size=(len(names), 400))
            raw = mne.io.RawArray(x, mne.create_info(names, FS, "eeg"), verbose="error")
            raw.set_montage("standard_1005", match_case=False, verbose="error")
            raw.info["bads"] = list(bad)
            raw.interpolate_bads(mode="accurate", verbose="error")
            np.testing.assert_allclose(clean.rebuilt(x, names, bad), raw.get_data(), atol=1e-7)

    def test_a_channel_without_a_place_on_the_head_is_named(self):
        with self.assertRaisesRegex(ValueError, "X1.*not a 10-20"):
            clean.rebuilt(np.zeros((5, 10)), ["C3", "C4", "Cz", "Pz", "X1"], ["Cz"])


class PrepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.healthy = fields()

    def spoilt(self):
        """(the recording with six channels spoilt, {channel: a word of the reason it must be found for})."""
        rng = np.random.default_rng(5)
        x = self.healthy.copy()
        n = x.shape[1]
        row = {name: CAP.index(name) for name in ("AF3", "C5", "T7", "PO3", "Pz", "FC4")}
        x[row["AF3"]] *= 8
        x[row["C5"]] = rng.normal(0, 15, n)                         # nothing of the brain
        x[row["T7"]] = 0
        x[row["PO3"], 2000:3000] = x[row["PO3"], 2000]              # switched off for 4 s
        x[row["Pz"], 100:200] = np.nan
        x[row["FC4"]] = fields(seed=99)[0]                          # smooth, of a usual size, but not this head's
        return x, {"AF3": "amplitude too high", "C5": "nothing but noise", "T7": "flat", "PO3": "drops out",
                   "Pz": "missing samples", "FC4": "low correlation"}

    def test_healthy_channels_pass(self):
        reasons, skipped = clean.prep_bad_channels(self.healthy, FS, CAP)
        self.assertEqual((reasons, skipped), ({}, []))

    def test_every_spoilt_channel_is_found_for_its_reason_and_no_other(self):
        x, expected = self.spoilt()
        reasons, _ = clean.prep_bad_channels(x, FS, CAP)
        self.assertEqual(sorted(reasons), sorted(expected))
        for name, word in expected.items():
            self.assertIn(word, " · ".join(reasons[name]), name)

    def test_swapped_channels_are_found_by_prediction(self):
        # their amplitude, noise and correlation with something are fine: only their place on the head is wrong
        x = self.healthy.copy()
        a, b = CAP.index("F7"), CAP.index("P8")
        x[[a, b]] = x[[b, a]]
        reasons, _ = clean.prep_bad_channels(x, FS, CAP)
        self.assertEqual(sorted(reasons), ["F7", "P8"])
        self.assertIn("not predicted by the others", reasons["F7"][0])

    def test_gaps_every_channel_shares_blame_none(self):
        x = self.healthy.copy()
        x[:, 5000:5100] = np.nan
        self.assertEqual(clean.prep_bad_channels(x, FS, CAP)[0], {})

    def test_with_few_channels_the_prediction_is_left_out_and_said(self):
        rows = [CAP.index(n) for n in SIXTEEN[:13]]
        _, skipped = clean.prep_bad_channels(self.healthy[rows], FS, SIXTEEN[:13])
        self.assertEqual(len(skipped), 1)
        self.assertIn("needs 14 channels, there are 13", skipped[0])

    def test_the_quantile_is_matlabs(self):
        x = np.random.default_rng(0).normal(size=57)
        for q in (0.25, 0.75, 0.98):
            n = x.size                                              # MATLAB: sorted value k stands at (k - 0.5) / n
            wanted = np.interp(q, (np.arange(1, n + 1) - 0.5) / n, np.sort(x))
            self.assertAlmostEqual(float(clean._quantile(x, q, 0)), wanted, places=12)

    def test_the_robust_average_is_the_average_of_the_healthy_head(self):
        x, expected = self.spoilt()
        out, reasons, _ = clean.robust_average(x, FS, CAP)
        self.assertLessEqual(set(expected), set(reasons))
        true = self.healthy - self.healthy.mean(axis=0)
        good = [k for k, n in enumerate(CAP) if n not in reasons]
        self.assertGreater(len(good), 50)
        plain = np.where(np.isfinite(x), x, 0.0)

        def error(y):
            return np.sqrt(np.mean((y - true)[good] ** 2))
        self.assertLess(error(out), 0.2)
        self.assertLess(error(out), error(plain - plain.mean(axis=0)) / 3)
        self.assertTrue(np.isfinite(out).all())
        np.testing.assert_allclose(out.mean(axis=0), 0, atol=1e-9)

    def test_the_reference_recorded_against_does_not_matter(self):
        # what every channel has in common is the reference's: another one gives the same robust average
        x = self.healthy.copy()
        x[CAP.index("C5")] = np.random.default_rng(5).normal(0, 15, x.shape[1])
        common = 40 * np.sin(2 * np.pi * 3 * np.arange(x.shape[1]) / FS)
        one, why, _ = clean.robust_average(x, FS, CAP)
        two, again, _ = clean.robust_average(x + common, FS, CAP)
        self.assertEqual((sorted(why), sorted(again)), (["C5"], ["C5"]))
        np.testing.assert_allclose(one, two, atol=1e-8)

    def test_too_few_good_channels_is_said(self):
        x = np.zeros((6, 5000))
        x[0] = np.random.default_rng(0).normal(size=5000)
        with self.assertRaisesRegex(ValueError, "Only 1 channel"):
            clean.prep_bad_channels(x, FS, SIXTEEN[:6])


def for_pyprep():
    """The recording PyPREP was asked about: 32 channels, five of them spoilt in ways it looks for."""
    names = CAP[::2]
    x = fields(names, 60, seed=11)
    rng = np.random.default_rng(12)
    x[2] *= 8
    x[9] = rng.normal(0, 15, x.shape[1])
    x[14] = 0
    x[20, 400:450] = np.nan
    x[[5, 28]] = x[[28, 5]]                                         # two electrodes in each other's place
    return x, names


class ReferenceTests(unittest.TestCase):
    """PREP against PyPREP, the published Python version of it: its answer is in tests/data, made by
    tools/pyprep_reference.py."""

    @classmethod
    def setUpClass(cls):
        cls.theirs = json.loads((ROOT / "tests" / "data" / "pyprep_reference.json").read_text(encoding="utf-8"))
        cls.x, cls.names = for_pyprep()

    def test_every_check_gives_pypreps_number_for_every_channel(self):
        unusable, judge, rows = clean._prep(self.x, FS, self.names, 42)
        judge.thin = 1                                              # PyPREP predicts at the full rate
        found = set(unusable) | set(judge.judge())
        self.assertEqual(sorted(found), self.theirs["bad"])
        for name, theirs in self.theirs["measures"].items():
            with self.subTest(name):
                np.testing.assert_allclose(judge.measures[name], np.array(theirs)[rows], atol=1e-7)

    def test_the_robust_average_is_pypreps(self):
        out, reasons, _ = clean.robust_average(self.x, FS, self.names)
        self.assertEqual(sorted(reasons), self.theirs["interpolated"])
        np.testing.assert_allclose(out[:, ::self.theirs["step"]], self.theirs["signal"], atol=1e-6)


def for_faster():
    """What tools/faster_reference.m gives the authors' functions: 32 channels referenced to Fz, 20 components with
    their maps, and the recording cut into 60 trials of 1 s, some of each spoilt."""
    names = CAP[:31] + ["Fz"]
    x = fields(names, 60, seed=21)
    x[names.index("AF3")] *= 6
    x[names.index("C5")] = np.random.default_rng(22).normal(0, 12, x.shape[1])
    x[names.index("P3"), 2500:2750] += 200 * np.sin(np.arange(250) / 9)
    x[:, 9000:9250] *= 7
    sources = fields(CAP[:20], 60, seed=23, noise=0.05)
    rng = np.random.default_rng(24)
    sources[3] = rng.normal(0, 15, sources.shape[1])
    maps = rng.normal(size=(32, 20))
    maps[7, 7] = 40
    return dict(x=x - x[-1], fs=FS, names=names, reference="Fz", sources=sources, maps=maps, eog=["Fp1", "AF7"],
                places=clean._places(tuple(names)))


class FasterReferenceTests(unittest.TestCase):
    """FASTER's four steps against its authors' own MATLAB functions: their answer is in tests/data, made by
    tools/faster_reference.m."""

    @classmethod
    def setUpClass(cls):
        cls.theirs = json.loads((ROOT / "tests" / "data" / "faster_reference.json").read_text(encoding="utf-8"))
        cls.given = for_faster()
        cls.trials = np.stack(np.split(cls.given["x"], 60, axis=1))

    def judged(self, rule, *args, **kwargs):
        """(what `rule` returns, the z-scores of the measures it looked at (things × measures))."""
        seen, outliers = [], clean.outliers

        def watch(measures, threshold):
            values = np.column_stack(list(measures.values()))
            seen.append((values - values.mean(axis=0)) / values.std(axis=0, ddof=1))
            return outliers(measures, threshold)
        with mock.patch.object(clean, "outliers", watch):
            found = rule(*args, **kwargs)
        return found, seen

    def test_channels(self):
        g = self.given
        (found, skipped), z = self.judged(clean.faster_bad_channels, g["x"], FS, g["names"], reference="Fz")
        np.testing.assert_allclose(z[0], self.theirs["channels"], atol=1e-7)
        self.assertEqual([n for n in g["names"] if n in found], [g["names"][k] for k in self.theirs["bad_channels"]])
        self.assertTrue(found)
        self.assertEqual(skipped, [])

    def test_components(self):
        g = self.given
        eog = g["x"][[g["names"].index(n) for n in g["eog"]]]
        found, z = self.judged(clean.faster_components, g["sources"], g["maps"], FS, 95.0, eog)
        np.testing.assert_allclose(z[0], self.theirs["components"], atol=1e-7)
        self.assertEqual(sorted(found), self.theirs["bad_components"])
        self.assertTrue(found)

    def test_trials(self):
        found, z = self.judged(clean.faster_trials, self.trials)
        np.testing.assert_allclose(z[0], self.theirs["trials"], atol=1e-7)
        self.assertEqual(sorted(found), self.theirs["bad_trials"])
        self.assertTrue(found)

    def test_channels_inside_trials(self):
        found, z = self.judged(clean.faster_channels_in_trials, self.trials)
        pairs = [[trial, row] for trial, rows in enumerate(found) for row in sorted(rows)]
        self.assertEqual(pairs, self.theirs["bad_inside"])
        self.assertTrue(pairs)
        np.testing.assert_allclose(z[10], self.theirs["inside_trial_11"], atol=1e-7)


class FasterTests(unittest.TestCase):
    def test_the_rule_is_a_z_score_above_three(self):
        values = np.r_[np.zeros(19), 1.0]
        z = (1 - values.mean()) / values.std(ddof=1)
        self.assertEqual(clean.outliers({"size": values}), {19: ["size (z {:.1f})".format(z)]})
        self.assertEqual(clean.outliers({"size": values}, threshold=z + 0.01), {})
        self.assertEqual(clean.outliers({"size": np.ones(20)}), {})                  # nothing differs

    def test_fewest_is_where_three_can_first_be_passed(self):
        self.assertEqual(clean.fewest(3.0), 11)
        self.assertEqual(clean.outliers({"size": np.r_[np.zeros(9), 1.0]}), {})
        self.assertEqual(list(clean.outliers({"size": np.r_[np.zeros(10), 1.0]})), [10])

    def test_hurst_of_known_noises(self):
        rng = np.random.default_rng(0)
        white = rng.normal(size=(4, 60000))
        np.testing.assert_allclose(clean.hurst(white), 0.5, atol=0.05)
        np.testing.assert_allclose(clean.hurst(np.cumsum(white, axis=1)), 1.0, atol=0.05)
        np.testing.assert_allclose(clean.hurst(white), clean.hurst(7 * white), atol=1e-9)      # size does not matter

    def test_bad_channels(self):
        x = fields()
        self.assertEqual(clean.faster_bad_channels(x, FS, CAP)[0], {})
        x[CAP.index("AF3")] *= 8
        x[CAP.index("C5")] = np.random.default_rng(5).normal(0, 15, x.shape[1])
        x[CAP.index("T7")] = 0
        reasons, _ = clean.faster_bad_channels(x, FS, CAP)
        self.assertEqual(sorted(reasons), ["AF3", "C5", "T7"])
        self.assertIn("variance", reasons["AF3"][0])
        self.assertIn("Hurst exponent", " ".join(reasons["C5"]))
        self.assertEqual(reasons["T7"], ["flat"])
        with self.assertRaisesRegex(ValueError, "at least 11 channels"):
            clean.faster_bad_channels(x[:8], FS, CAP[:8])

    def test_the_reference_channel_is_not_bad_and_its_distance_is_allowed_for(self):
        x = fields()
        referenced = x - x[CAP.index("Fz")]
        reasons, skipped = clean.faster_bad_channels(referenced, FS, CAP, reference="Fz")
        self.assertNotIn("Fz", reasons)
        self.assertEqual(skipped, [])
        reasons, skipped = clean.faster_bad_channels(referenced, FS, CAP)       # not told: a flat channel like any
        self.assertEqual(reasons["Fz"], ["flat"])
        self.assertIn("Re-reference to one channel", skipped[0])
        # a channel named as the reference that carries a signal is no reference any more
        self.assertIn("Re-reference to one channel", clean.faster_bad_channels(x, FS, CAP, reference="Fz")[1][0])

    def test_a_recording_knows_the_one_channel_it_is_referenced_to(self):
        raw = recording(fields(), CAP)
        self.assertEqual(raw.reference, "")
        one = compute.rereference(raw, "channels", ["Fz"])
        self.assertEqual(one.reference, "Fz")
        self.assertEqual(compute.filter_recording(one, 1.0, 40.0).reference, "Fz")
        self.assertEqual(compute.downsample_recording(one, 125.0).reference, "Fz")
        self.assertEqual(compute.rereference(raw, "channels", ["P9", "P10"]).reference, "")
        for mode in ("average", "laplacian"):
            self.assertEqual(compute.rereference(one, mode).reference, "")
        out = compute.repair_channels(one, [], compute.FASTER)
        self.assertFalse(any("Not checked" in note for note in out.cleaning), out.cleaning)

    def test_components(self):
        rng = np.random.default_rng(0)
        count, n = 20, int(40 * FS)
        sources = fields(CAP[:count], 40, seed=4, noise=0)
        sources = sources / sources.std(axis=1, keepdims=True)
        maps = rng.normal(size=(64, count))
        self.assertEqual(clean.faster_components(sources, maps, FS), {})
        sources[3] = rng.normal(size=n)                                             # white: a loose electrode's
        maps[:, 7] = np.eye(64)[5] * 9                                              # on one electrode alone
        eye = np.repeat(rng.normal(size=n // 125) > 1, 125).astype(float)
        sources[11, :eye.size] += 3 * eye
        found = clean.faster_components(sources, maps, FS, eog=eye[None] if eye.size == n else None)
        self.assertEqual(sorted(found), [3, 7, 11])
        self.assertIn("Hurst exponent", " ".join(found[3]))
        self.assertIn("map of few electrodes", found[7][0])
        self.assertIn("correlation with EOG", " ".join(found[11]))
        with self.assertRaisesRegex(ValueError, "at least 11 components"):
            clean.faster_components(sources[:9], maps[:, :9], FS)


class TrialTests(unittest.TestCase):
    def setUp(self):
        x = fields(SIXTEEN, 120, seed=6)
        self.data = np.stack(np.split(x, 60, axis=1))                               # 60 trials of 2 s
        self.data -= self.data.mean(axis=2, keepdims=True)
        self.epochs = Epochs(self.data.copy(), FS, list(SIXTEEN), ["left", "right"] * 30, 0.0,
                             [str(k) for k in range(1, 61)], [("99", "left", compute.LEFT_OUT)])

    def test_a_spoilt_trial_is_left_out_with_its_reason(self):
        before = compute.clean_trials(self.epochs)
        self.epochs.data[20] *= 9
        out = compute.clean_trials(self.epochs)
        self.assertNotIn("21", out.ids)
        self.assertLessEqual(set(before.rejected[:1]), set(out.rejected))           # what was left out before stays
        reason = next(why for i, _, why in out.rejected if i == "21")
        self.assertIn("Unlike the other trials: ", reason)
        self.assertIn("amplitude range", reason)
        self.assertIn("unlike the others", left_out_line(out.rejected[1:]))
        self.assertEqual(len(out.labels), len(out.data))
        kept = [int(i) - 1 for i in out.ids]
        np.testing.assert_array_equal(out.data, self.epochs.data[kept])

    def test_a_channel_spoilt_in_one_trial_is_rebuilt_there_alone(self):
        given = self.epochs.data
        given[7, 4] = np.random.default_rng(1).normal(0, 90, given.shape[2])        # F3 in trial 8
        copy = given.copy()
        out = compute.clean_trials(self.epochs, reject=False, repair=True)
        np.testing.assert_array_equal(given, copy)                                  # what came in is not changed
        self.assertIn("F3", out.repaired["8"])
        rows = [SIXTEEN.index(n) for n in out.repaired["8"]]
        others = np.setdiff1d(np.arange(16), rows)
        np.testing.assert_array_equal(out.data[7][others], given[7][others])
        np.testing.assert_allclose(out.data[7], clean.rebuilt(given[7], SIXTEEN, out.repaired["8"]))
        self.assertLess(np.std(out.data[7, 4] - self.data[7, 4]), np.std(self.data[7, 4]))
        for k, i in enumerate(out.ids):
            if i not in out.repaired:
                np.testing.assert_array_equal(out.data[k], given[k])
        self.assertIn("rebuilt in", out.repaired_line())
        self.assertIn("rebuilt in", out.describe())

    def test_off_and_too_few(self):
        self.assertIs(compute.clean_trials(self.epochs, reject=False), self.epochs)
        few = compute.select_trials(self.epochs, keep=["1-10"])
        with self.assertRaisesRegex(ValueError, "at least 11 trials; there are 10"):
            compute.clean_trials(few)
        narrow = self.epochs.with_data(self.epochs.data[:, :8], names=SIXTEEN[:8])
        with self.assertRaisesRegex(ValueError, "at least 11 channels; there are 8"):
            compute.clean_trials(narrow, reject=False, repair=True)

    def test_the_labels_play_no_part(self):
        self.epochs.data[20] *= 9
        other = self.epochs.with_data(self.epochs.data, labels=["left"] * 60)
        self.assertEqual(compute.clean_trials(self.epochs).ids, compute.clean_trials(other).ids)

    def test_re_referencing_trials_equals_re_referencing_the_recording(self):
        raw = recording(fields(SIXTEEN, 60), SIXTEEN, cues(15))
        cut = compute.cut_epochs(raw, tmin=0.0, tmax=2.0)
        for mode, channels in (("average", ()), ("channels", ["T7", "T8"]), ("laplacian", ())):
            with self.subTest(mode):
                first = compute.cut_epochs(compute.rereference(raw, mode, channels), tmin=0.0, tmax=2.0)
                np.testing.assert_allclose(compute.rereference_trials(cut, mode, channels).data, first.data, atol=1e-10)


class BlockTests(unittest.TestCase):
    def test_by_hand_is_as_it_was(self):
        raw = recording(fields(SIXTEEN), SIXTEEN)
        self.assertIs(compute.repair_channels(raw), raw)
        out = compute.repair_channels(raw, ["F3"])
        self.assertEqual(out.cleaning, [])
        np.testing.assert_allclose(out.data, clean.rebuilt(raw.data, SIXTEEN, ["F3"]), atol=1e-7)

    def test_channels_found_and_named_are_rebuilt_and_the_reason_is_kept(self):
        x = fields()
        x[CAP.index("AF3")] *= 8
        raw = recording(x, CAP)
        for find in (compute.PREP, compute.FASTER):
            with self.subTest(find):
                out = compute.repair_channels(raw, ["O1"], find)
                np.testing.assert_allclose(out.data, clean.rebuilt(x, CAP, ["AF3", "O1"]), atol=1e-7)
                self.assertEqual(len(out.cleaning), 1 if find == compute.PREP else 2)
                self.assertIn("AF3: ", out.cleaning[0])
                self.assertNotIn("O1", out.cleaning[0])                             # the user's own, not the rule's
                self.assertEqual(raw.cleaning, [])
        dropped = compute.repair_channels(raw, [], compute.PREP, "drop")
        self.assertNotIn("AF3", dropped.channel_names)
        with self.assertRaisesRegex(ValueError, "Bad channels are found by hand"):
            compute.repair_channels(raw, [], "guess")

    def test_few_channels_come_with_a_warning(self):
        x = fields()
        x[CAP.index("F3")] *= 8
        rows = [CAP.index(n) for n in SIXTEEN]
        few = compute.repair_channels(recording(x[rows], SIXTEEN), [], compute.PREP).cleaning
        self.assertIn("F3: amplitude too high", few[0])
        self.assertIn("Only 16 channels", few[1])
        self.assertIn("Only 16 channels",
                      compute.rereference(recording(x[rows], SIXTEEN), compute.ROBUST).cleaning[1])
        self.assertEqual(len(compute.repair_channels(recording(x, CAP), [], compute.PREP).cleaning), 1)

    def test_decisions_reach_the_data_handling_of_the_report_once(self):
        from eeg.ui.workbench.report import pipeline_report
        x = fields(SIXTEEN, 80)
        x[4] *= 8
        with scratch() as folder:
            graph = Graph("Cleaned")
            x[:, 12000:12500] *= 9                                                  # all of the thirteenth
            graph.chain(("load", {"path": str(save_fif(recording(x, SIXTEEN, cues(20)), folder))}),
                        ("bad_channels", {"find": compute.PREP}), ("filter", {"low": 1.0, "high": 40.0}),
                        ("epochs", {"tmin": 0.0, "tmax": 3.0}), ("clean_trials", {"repair": True}))
            outputs = Runner(graph).run()
            told = {title: lines for title, lines, _ in provenance.summary(graph, outputs)}
            self.assertIn("F3: amplitude too high", told["Bad channels"][0])
            self.assertNotIn("Filter", told)                                        # it decided nothing
            self.assertIn("trials used", told["Clean trials"][0])
            self.assertNotIn("(z", " ".join(told["Clean trials"]))                  # beside each trial instead
            self.assertIn("Unlike the other trials: ", told["Clean trials"][1])
            text = pipeline_report(graph, outputs).to_html()
            self.assertEqual(text.count("F3: amplitude too high"), 1)
            self.assertIn("Bigdely-Shamlo", text)
            self.assertIn("Nolan H", text)

    def test_rebuilt_channels_are_counted_channel_by_channel(self):
        x = fields(SIXTEEN, 80)
        x[6, 8000:9000] += np.random.default_rng(1).normal(0, 300, 1000)            # T7 in the ninth trial
        with scratch() as folder:
            graph = Graph("Trials")
            graph.chain(("load", {"path": str(save_fif(recording(x, SIXTEEN, cues(20)), folder))}),
                        ("epochs", {"tmin": 0.0, "tmax": 3.0}), ("clean_trials", {"reject": False, "repair": True}))
            told = {title: lines for title, lines, _ in provenance.summary(graph, Runner(graph).run())}
        self.assertEqual(told["Clean trials"][1], "None left out here.")
        self.assertRegex(told["Clean trials"][2], r"rebuilt in .*Trials each was rebuilt in: .*T7 \d")

    def test_ica_by_faster_removes_a_loose_electrodes_component(self):
        x = fields(CAP[:32], 60, noise=0.3)
        x[9] += np.random.default_rng(2).laplace(0, 45, x.shape[1])
        raw = recording(x, CAP[:32])
        out, result = compute.run_ica(raw, eog_channels=["EOG"], find=compute.FASTER, components=15)
        self.assertEqual(sorted(result.reasons), result.found)
        self.assertEqual([int(np.abs(result.patterns[:, c]).argmax()) for c in result.found], [9])
        self.assertLess(out.data[9].std(), x[9].std() / 2)
        self.assertIn("ICA components by FASTER criteria, removed: ", out.cleaning[0])
        self.assertIn("no EOG here", out.cleaning[1])
        # the rule for eye movements stays what it was, and says nothing of its own
        plain, usual = compute.run_ica(raw, eog_channels=["Fp1"], components=15)
        self.assertEqual((usual.reasons, plain.cleaning), ({}, []))

    def test_one_large_artifact_does_not_leave_faster_without_components(self):
        # Dreyer et al. (2023), subject 1: 99% of the variance in one to three components, and FASTER stopped there
        x = fields(CAP[:32], 60, noise=0.3)
        x += np.outer(np.linspace(1, 3, 32), 5 * np.random.default_rng(3).laplace(0, 45, x.shape[1]))
        raw = recording(x, CAP[:32])
        out, result = compute.run_ica(raw, eog_channels=[], find=compute.FASTER)
        self.assertEqual(result.patterns.shape, (32, 32))
        self.assertIn("ICA took all 32 independent components", out.cleaning[0])
        # a share that leaves enough is taken as it is, and nothing is said about it
        out, result = compute.run_ica(recording(fields(CAP[:32], 60, noise=0.3), CAP[:32]), eog_channels=[],
                                      find=compute.FASTER)
        self.assertGreaterEqual(result.patterns.shape[1], 11)
        self.assertLess(result.patterns.shape[1], 32)
        self.assertNotIn("ICA took all", " ".join(out.cleaning))

    def test_a_response_that_comes_with_blinks_stays(self):
        names, lost, left = [*SIXTEEN, "Fz", "Cz", "Pz"], {0.0: [], 2.0: []}, []
        at = lambda name: names.index(name)
        for seed in range(24):
            rng, x = np.random.default_rng(seed), fields(names, 124, seed=seed, sources=40, noise=0.3)
            events = EventTable(2 + 3.0 * np.arange(40), labels=["target"] * 40)
            wave = lambda t, width: np.exp(-((np.arange(x.shape[1]) / FS - t) ** 2) / (2 * width ** 2))
            x[at("Pz")] += sum(9 * wave(t + 0.38, 0.07) for t in events.onsets)
            # after most events, and now and then in between
            when = [*(events.onsets + rng.normal(0.45, 0.05, 40))[rng.random(40) < 0.8], *rng.uniform(1, 122, 30)]
            blinks = sum(150 * wave(t, 0.06) for t in when)
            weights = {"Fp1": 1, "Fp2": 1, "Fz": 0.3, "Cz": 0.05, "Pz": 0.02}
            dirty = x + np.outer([weights.get(n, 0.03) for n in names], blinks)
            mean = lambda data, name, start, end: np.mean([
                data[at(name), int((t + start) * FS):int((t + end) * FS)].mean() for t in events.onsets])
            size = lambda data, name: mean(data, name, 0.3, 0.6) - mean(data, name, -0.2, 0.0)
            for seconds in lost:
                out = compute.correct_eyes(recording(dirty, names, events), response=seconds)
                lost[seconds].append(size(out.data, "Pz") - size(x, "Pz"))
            left.append((size(out.data, "Fz") - size(x, "Fz")) / (size(dirty, "Fz") - size(x, "Fz")))
        # no bias over many recordings of a P3 of about 6 µV; a single one stays uncertain by about 0.7 µV
        self.assertLess(abs(np.mean(lost[2.0])), 0.4, lost)
        self.assertLess(abs(np.mean(lost[2.0])), abs(np.mean(lost[0.0])) / 2, lost)
        self.assertLess(abs(np.mean(left)), 0.1, left)

    def test_eye_correction_leaves_a_recording_without_blinks(self):
        x = fields(SIXTEEN, 30)
        out = compute.correct_eyes(recording(x, SIXTEEN))
        np.testing.assert_array_equal(out.data, x)
        self.assertIn("nothing changed", out.cleaning[0])
        with self.assertRaisesRegex(ValueError, "None of the eye channels"):
            compute.correct_eyes(recording(x, SIXTEEN), eog_channels=["EOG"])

    def test_an_empty_bad_channels_field_says_none(self):
        from eeg.ui.workbench.inspector import Inspector
        graph = Graph("Fields")
        shown = {}
        for kind in ("bad_channels", "channels"):
            inspector = Inspector()
            inspector.show_node(graph, graph.add(kind))
            shown[kind] = [w.placeholderText() for w in inspector.findChildren(QtWidgets.QLineEdit)]
        self.assertIn("none", shown["bad_channels"])
        self.assertNotIn("all", shown["bad_channels"])
        self.assertIn("all", shown["channels"])

    def test_mains_set_to_the_other_frequency_is_said(self):
        x = fields(CAP[:8], 30)
        t = np.arange(x.shape[1]) / FS
        in_europe = recording(x + 20 * np.sin(2 * np.pi * 50 * t), CAP[:8])
        for wrong in (compute.filter_recording(in_europe, high=95.0, notch=60.0),
                      compute.remove_mains(in_europe, mains=60.0)):
            self.assertEqual(len(wrong.cleaning), 1)
            self.assertIn("at 50 Hz, and 60 Hz is set here", wrong.cleaning[0])
        self.assertIn("at 60 Hz", compute.remove_mains(
            recording(x + 20 * np.sin(2 * np.pi * 60 * t), CAP[:8]), mains=50.0).cleaning[0])
        silent = (compute.filter_recording(in_europe, high=95.0, notch=50.0),        # right
                  compute.filter_recording(in_europe, high=40.0, notch=60.0),        # the low-pass takes it out
                  compute.filter_recording(in_europe, high=95.0, notch=0.0),         # no notch asked for
                  compute.filter_recording(in_europe, high=95.0, notch=60.0, notches=[50.0]),
                  compute.remove_mains(recording(x, CAP[:8]), mains=60.0),           # no mains in it at all
                  compute.remove_mains(recording(x[:, :500], CAP[:8]), mains=60.0))  # too short to tell
        self.assertEqual([out.cleaning for out in silent], [[]] * len(silent))
        gaps = in_europe.data.copy()
        gaps[2, 3000:3100] = np.nan
        self.assertEqual(clean.mains_elsewhere(gaps, FS, 60), 50.0)

    def test_the_block_whose_mains_is_wrong_says_so_on_the_sheet(self):
        from eeg.ui.workbench.page import WorkbenchPage
        x = fields(CAP[:8], 30)
        raw = recording(x + 20 * np.sin(2 * np.pi * 50 * np.arange(x.shape[1]) / FS), CAP[:8])
        graph = Graph()
        load, line, filt = graph.chain("load", ("line_noise", {"mains": 60.0}), ("filter", {"notch": 0.0}))
        page = WorkbenchPage()
        page.set_graph(graph)
        keys = Runner(graph, page.cache).current_keys()
        first = compute.remove_mains(raw, mains=60.0)
        page.cache[keys[load]] = {"raw": raw}
        page.cache[keys[line]] = {"raw": first}
        page.cache[keys[filt]] = {"raw": compute.filter_recording(first, notch=0.0)}
        page._refresh_states()
        self.assertTrue(page._mains_wrong(graph, line, keys))
        self.assertFalse(page._mains_wrong(graph, filt, keys))                       # said once, where it is set
        page.modified = False
        page.deleteLater()

    def test_results_say_what_was_cleaned(self):
        from eeg.ui.workbench.previews import preview, result_line
        x = fields(CAP[:32], 60, noise=0.3)
        x[9] += np.random.default_rng(2).laplace(0, 45, x.shape[1])
        raw = recording(x, CAP[:32], cues(15))
        out, result = compute.run_ica(raw, eog_channels=[], find=compute.FASTER, components=15)

        def said(value):
            return "\n".join(label.text() for label in preview(value).findChildren(QtWidgets.QLabel))
        self.assertIn("Cleaned by rule:", said(out))
        self.assertNotIn("Cleaned by rule:", said(raw))
        self.assertIn("Unlike the other components:", said(result))
        epochs = compute.cut_epochs(raw, tmin=0.0, tmax=3.0)
        epochs.data[3] *= 20
        self.assertIn("unlike the others", result_line(compute.clean_trials(epochs)))


class ProfileTests(unittest.TestCase):
    def test_they_say_where_they_come_from_and_end_in_clean_data(self):
        for title, build in literature.CLEANING.items():
            with self.subTest(title):
                graph = build()
                for field in ("id", "citation", "doi", "status", "adaptations"):
                    self.assertTrue(graph.source.get(field), field)
                self.assertEqual(batch.score_nodes(graph), [])
                again = Graph.from_dict(graph.to_dict())
                self.assertEqual(again.source, graph.source)
                self.assertFalse(again.changed_from_source())
                again.nodes[again.sources("load")[0]].params["path"] = "elsewhere.fif"
                self.assertFalse(again.changed_from_source())
                node = next(n for n in again.nodes.values() if n.type in ("line_noise", "clean_trials"))
                node.params["mains" if node.type == "line_noise" else "threshold"] = 4.0
                self.assertTrue(again.changed_from_source())

    def test_compare_offers_only_pipelines_that_end_in_a_score(self):
        self.assertFalse(set(literature.CLEANING) & set(literature.LIBRARY))
        for build in literature.LIBRARY.values():
            self.assertTrue(batch.score_nodes(build()))

    def test_they_run_and_the_report_names_their_source(self):
        from eeg.ui.workbench.report import pipeline_report
        names = CAP[:31] + ["Fz"]
        x = fields(names, 140, noise=0.6)
        t = np.arange(x.shape[1]) / FS
        x += 12 * np.sin(2 * np.pi * 60 * t)
        x[9] *= 8
        with scratch() as folder:
            path = str(save_fif(recording(x, names, cues(18, 7.0)), folder))
            for title, build in literature.CLEANING.items():
                with self.subTest(title):
                    graph = build(path, "")
                    outputs = Runner(graph).run()
                    text = pipeline_report(graph, outputs).to_html()
                    self.assertIn("Literature profile", text)
                    self.assertIn(graph.source["doi"], text)
                    if "BEAPP" not in graph.name:       # it has no step that looks for bad channels
                        self.assertIn("{}: ".format(CAP[9]), text)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--write"]:                                # for tools/pyprep_reference.py
        x, names = for_pyprep()
        np.savez(sys.argv[2], x=x, fs=FS, names=names)
    elif sys.argv[1:2] == ["--write-faster"]:                       # for tools/faster_reference.m
        from scipy.io import savemat
        savemat(sys.argv[2], for_faster())
    else:
        unittest.main()
