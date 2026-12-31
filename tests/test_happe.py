"""HAPPE and BEAPP: MARA, wavelet ICA, extended infomax, the channel rule, channels put back, spectrum and phase.

Tried on signals whose answer is known; tests/test_matlab.py compares them with the original programs.
"""
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("_MNE_FAKE_HOME_DIR", str(ROOT / "tests" / ".tmp"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import numpy as np  # noqa: E402
from PySide6 import QtWidgets  # noqa: E402

from test_clean import CAP, FS, cues, fields, recording  # noqa: E402
from eeg.core.independent import extended_infomax  # noqa: E402
from eeg.core.wavelets import large_part  # noqa: E402
from eeg.pipeline import Graph, Runner, clean, compute, mara, provenance  # noqa: E402
from eeg.pipeline.data import Epochs  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
NAMES = ["Fp1", "Fp2", "F7", "F3", "Fz", "F4", "F8", "T3", "C3", "Cz", "C4", "T4", "P7", "P3", "Pz", "P4", "P8", "O1",
         "O2", "EKG"]


def components(fs=256.0, seconds=65, seed=3):
    """(maps, sources): twelve components of every sort: 1/f with and without alpha, blinks, muscle, a jumping one."""
    rng = np.random.default_rng(seed)
    n = int(fs * seconds)
    freqs = np.fft.rfftfreq(n, 1 / fs)
    maps, sources = rng.normal(size=(len(NAMES), 12)), []
    for k in range(12):
        bend = (0.5, 1.0, 1.5)[k % 3]
        shape = 1 / np.maximum(freqs, 1) ** bend
        if k % 4 == 0:
            shape += 0.6 * np.exp(-(freqs - 10) ** 2 / 2)
        if k % 4 == 1:
            shape = 0.05 + (freqs > 20) * 0.5
        x = np.fft.irfft(shape * (rng.normal(size=freqs.size) + 1j * rng.normal(size=freqs.size)), n)
        x /= x.std()
        if k % 4 == 2:
            for at in rng.integers(0, n - 100, 15):
                x[at:at + 100] += 8 * np.hanning(100)
            maps[:, k] = np.r_[9, 9, 4, 3, 3, 3, 4, rng.normal(size=len(NAMES) - 7) * 0.3]
        if k % 4 == 3:
            maps[:, k] *= 0.05
            maps[k, k] = 5.0
        sources.append(x)
    return maps, np.array(sources)


def trials(raw, tmin=0.0, tmax=3.0):
    return compute.cut_epochs(raw, tmin=tmin, tmax=tmax)


class MaraTests(unittest.TestCase):
    def test_older_names_of_channels_are_known(self):
        maps, sources = components()
        found, known = mara.artifact_probability(maps, sources, 256.0, NAMES)
        self.assertEqual(known, NAMES[:-1])                         # T3 is T7's old name; EKG is no place on the head
        self.assertTrue((found > 0.5).any() and (found < 0.5).any())
        today = [mara.OLD_NAMES.get(name, name) for name in NAMES]
        np.testing.assert_array_equal(mara.artifact_probability(maps, sources, 256.0, today)[0], found)

    def test_the_size_and_sign_of_a_component_say_nothing(self):
        maps, sources = components()
        first, _ = mara.artifact_probability(maps, sources, 256.0, NAMES)
        turned, _ = mara.artifact_probability(-3e-6 * maps, sources * 40, 256.0, NAMES)
        # two of them have a spectrum no 1/f curve fits: where the search for one stops hangs on the last digit
        np.testing.assert_allclose(turned, first, atol=0.05)
        self.assertLess(np.median(np.abs(turned - first)), 1e-6)

    def test_what_it_cannot_judge_it_refuses_in_words(self):
        maps, sources = components(seconds=20)
        for args, reason in (((maps, sources[:, :2000], 256.0, NAMES), "at least 16 s"),
                             ((maps, sources, 60.0, NAMES), "80 Hz"),
                             ((maps, sources, 256.0, ["CH{}".format(k) for k in range(len(NAMES))]), "10-20 names")):
            with self.assertRaisesRegex(ValueError, reason):
                mara.artifact_probability(*args)

    def test_ica_with_mara_takes_the_blinks_out_and_says_so(self):
        x = fields(CAP[:32], 60, noise=0.3)
        rng = np.random.default_rng(4)
        blinks = np.zeros(x.shape[1])
        for at in range(300, x.shape[1] - 200, 900):
            blinks[at + int(rng.integers(100)):][:100] += np.hanning(100) * 150
        weights = np.array([1.0 if n.startswith(("Fp", "AF")) else 0.3 if n.startswith("F") else 0.02
                            for n in CAP[:32]])
        raw = recording(x + weights[:, None] * blinks, CAP[:32])
        out, result = compute.run_ica(raw, find=compute.MARA, components=0, method=compute.EXTENDED)
        front = CAP.index("Fp1")
        self.assertGreater(abs(np.corrcoef(raw.data[front], blinks)[0, 1]), 0.8)
        self.assertLess(abs(np.corrcoef(out.data[front], blinks)[0, 1]), 0.2)
        self.assertEqual(result.artifact.size, result.n_components)
        self.assertEqual(result.excluded, sorted(result.reasons))
        self.assertIn("likely an artifact", out.cleaning[0])
        self.assertEqual(result.eog_channels, [])
        # nothing may be left: the least suspect component always stays
        _, every = compute.run_ica(raw, find=compute.MARA, components=0, method=compute.EXTENDED, probability=-1.0)
        self.assertEqual(len(every.excluded), every.n_components - 1)
        self.assertNotIn(int(np.argmin(every.artifact)), every.excluded)

        from eeg.ui.workbench.previews import preview
        said = "\n".join(w.text() for w in preview(result).findChildren(QtWidgets.QLabel))
        self.assertIn("By MARA:", said)


class InfomaxTests(unittest.TestCase):
    def test_it_finds_peaked_and_flat_sources_whatever_the_start(self):
        rng = np.random.default_rng(0)
        n = 30000
        sources = np.vstack([rng.laplace(size=(5, n)), np.sin(2 * np.pi * 50.3 * np.arange(n) / 250),
                             rng.uniform(-1, 1, (2, n))])
        x = rng.normal(size=(8, 8)) @ sources
        x -= x.mean(axis=1, keepdims=True)
        white = np.linalg.solve(np.linalg.cholesky(np.cov(x)), x)
        for seed in range(3):
            found = extended_infomax(white, seed=seed) @ white
            alike = np.abs(np.corrcoef(found, sources)[:8, 8:])
            self.assertGreater(alike.max(axis=0).min(), 0.99)
            self.assertEqual(len(set(alike.argmax(axis=0))), 8)

    def test_components_0_are_as_many_as_there_are_independent_channels(self):
        x = fields(CAP[:12], 30)
        raw = compute.rereference(recording(x, CAP[:12]))
        for method in ("fastica", compute.EXTENDED):
            _, result = compute.run_ica(raw, eog_channels=[], components=0, method=method)
            self.assertEqual(result.n_components, 11)
        with self.assertRaisesRegex(ValueError, "ICA methods are"):
            compute.run_ica(raw, method="picard")


class WaveletTests(unittest.TestCase):
    def test_what_stands_out_is_the_spike_not_the_noise(self):
        rng = np.random.default_rng(1)
        noise = rng.normal(size=5000)
        spike = np.zeros(5000)
        spike[2000:2100] = 60 * np.hanning(100)
        part = large_part(noise + spike)
        self.assertEqual(part.shape, (5000,))
        self.assertGreater(np.corrcoef(part, spike)[0, 1], 0.97)
        self.assertLess(np.abs(part[:1800]).max(), 1.0)
        self.assertFalse(large_part(np.zeros(100)).any())

    def test_wavelet_ica_takes_off_large_waves_and_keeps_the_rest(self):
        x = fields(CAP[:14], 40, noise=0.5)
        wave = np.zeros(x.shape[1])
        wave[3000:3300] = 700 * np.hanning(300)
        spoilt = x + np.linspace(1, 0.1, 14)[:, None] * wave
        spoilt[:, 100:120] = np.nan                                 # a gap stays a gap
        raw = recording(spoilt, CAP[:14])
        out = compute.wavelet_ica(raw)
        self.assertTrue(np.isnan(out.data[:, 100:120]).all())
        self.assertGreater(np.abs(raw.data[0, 3000:3300]).max(), 600)
        self.assertLess(np.abs(out.data[0, 3000:3300]).max(), 150)
        self.assertIn("Wavelet ICA:", out.cleaning[0])
        self.assertEqual(raw.cleaning, [])
        for wrong in ({"times": 0}, {"level": 0}):
            with self.assertRaisesRegex(ValueError, "threshold"):
                compute.wavelet_ica(raw, **wrong)


class ChannelTests(unittest.TestCase):
    def setUp(self):
        x = fields(CAP[:32], 60, noise=0.3)
        x[5] += np.random.default_rng(2).normal(0, 60, x.shape[1])   # a loose electrode: white noise
        x[20] = 0.0
        self.raw = recording(x, CAP[:32], cues(12))

    def test_happe_finds_the_channel_with_another_spectrum(self):
        reasons, skipped = clean.spectrum_bad_channels(self.raw.data, FS, self.raw.channel_names)
        # one frequency out of 250 is enough for this rule, so it finds more than was spoilt
        self.assertLessEqual({CAP[5], CAP[20]}, set(reasons))
        self.assertLess(len(reasons), 10)
        self.assertIn("power at", reasons[CAP[5]][0])
        self.assertEqual(reasons[CAP[20]], ["flat"])
        self.assertEqual(skipped, [])
        with self.assertRaisesRegex(ValueError, "at least 11 channels"):
            clean.spectrum_bad_channels(self.raw.data[:8], FS, self.raw.channel_names[:8])

    def test_channels_left_out_come_back_in_their_places(self):
        out = compute.repair_channels(self.raw, [CAP[5], CAP[20]], action="drop")
        self.assertEqual(out.n_channels, 30)
        back = compute.rebuild_channels(trials(out))
        self.assertEqual(back.names, CAP[:32])
        self.assertEqual(back.rebuilt, [CAP[5], CAP[20]])
        self.assertIn("rebuilt in every trial", back.describe())
        # interpolated first or last, it is the same sum of the same channels
        first = trials(compute.repair_channels(self.raw, [CAP[5], CAP[20]]))
        np.testing.assert_allclose(back.data, first.data, atol=1e-6)
        self.assertIs(compute.rebuild_channels(first), first)       # nothing was left out: nothing to do
        self.assertEqual(compute.rebuild_channels(back).names, back.names)

    def test_channels_picked_on_purpose_do_not_bring_others_back(self):
        out = compute.repair_channels(self.raw, [CAP[5]], action="drop")
        few = compute.pick_channels(out, CAP[:4])
        self.assertEqual(compute.rebuild_channels(trials(few)).names, CAP[:4])
        cut = compute.pick_trial_channels(trials(out), CAP[:4])
        self.assertEqual(compute.rebuild_channels(cut).names, CAP[:4])
        # taken out in two steps, both come back
        twice = compute.repair_channels(out, [CAP[20]], action="drop")
        self.assertEqual(compute.rebuild_channels(trials(twice)).names, CAP[:32])

    def test_the_report_says_which_came_back(self):
        graph = Graph()
        nodes = graph.chain("load", ("bad_channels", {"channels": [CAP[5], CAP[20]], "action": "drop"}),
                            ("epochs", {"tmin": 0.0, "tmax": 3.0}), "rebuild_channels")
        out = compute.repair_channels(self.raw, [CAP[5], CAP[20]], action="drop")
        cut = trials(out)
        outputs = {nodes[0]: {"raw": self.raw}, nodes[1]: {"raw": out}, nodes[2]: {"epochs": cut},
                   nodes[3]: {"epochs": compute.rebuild_channels(cut)}}
        said = "\n".join(line for _, lines, _ in provenance.summary(graph, outputs) for line in lines)
        self.assertIn("Rebuilt in every trial: {}, {}.".format(CAP[5], CAP[20]), said)


class SpectrumAndPhaseTests(unittest.TestCase):
    def epochs(self, jitter, n=60):
        rng = np.random.default_rng(5)
        t = np.arange(-250, 750) / 250
        phases = [rng.uniform(0, 2 * np.pi) * jitter for _ in range(n)]
        data = np.array([[np.sin(2 * np.pi * 10 * t + phase) * 10 + rng.normal(size=t.size)] for phase in phases])
        return Epochs(data, 250.0, ["C3"], ["a", "b"] * (n // 2), -1.0, [str(k) for k in range(n)])

    def test_phase_locking_is_one_when_locked_and_chance_when_not(self):
        for jitter, low, high in ((0, 0.98, 1.0), (1, 0.0, 0.45)):
            result = compute.phase_locking(self.epochs(jitter), ["C3"], start=0.0, end=2.0)
            at = int(np.argmin(np.abs(result.freqs - 10)))
            middle = result.maps["a"][0, at]
            self.assertTrue(low <= middle.mean() <= high, middle.mean())
            self.assertEqual(result.counts, {"a": 30, "b": 30})
            self.assertGreaterEqual(result.times[0], 0.0)
            self.assertLessEqual(result.times[-1], 2.0)
        self.assertAlmostEqual(result.by_chance("a"), np.sqrt(np.log(20) / 30))

    def test_phase_locking_refuses_what_does_not_fit(self):
        epochs = self.epochs(0, 4)
        for wrong, reason in (({"channels": ["Oz"]}, "Not in the trials"), ({"fmax": 200.0}, "Phase locking needs"),
                              ({"fmin": 1.0}, "longest wavelet"), ({"start": 8.0, "end": 9.0}, "No part")):
            with self.assertRaisesRegex(ValueError, reason):
                compute.phase_locking(epochs, **{"channels": ["C3"], **wrong})

    def test_the_multitaper_spectrum_holds_the_signals_power(self):
        epochs = self.epochs(0)
        spectrum = compute.multitaper_spectrum(epochs)
        total = np.trapezoid(spectrum.power[0, 0], spectrum.freqs)
        self.assertAlmostEqual(total / epochs.data[0, 0].var(), 1.0, delta=0.05)
        self.assertAlmostEqual(spectrum.freqs[spectrum.power.mean(axis=(0, 1)).argmax()], 10, delta=1.0)
        power = compute.band_power(spectrum, [["alpha", 8, 13]], log=False)
        self.assertAlmostEqual(power.values.mean(), 50, delta=5)      # a sine of 10 µV: 50 µV²

    def test_the_map_is_drawn_for_every_channel_and_condition(self):
        from eeg.ui.workbench.previews import preview, result_line
        result = compute.phase_locking(self.epochs(0), ["C3"])
        shown = preview(result)
        self.assertEqual(set(shown.images), {"a", "b"})
        self.assertEqual(result_line(result), "1 channels · a, b")
        graph = Graph()
        self.assertEqual(Runner(graph).run(), {})


if __name__ == "__main__":
    unittest.main()
