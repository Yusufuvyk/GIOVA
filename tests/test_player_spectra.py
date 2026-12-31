"""The recording player's spectra (1.0.2): drift removed for display, a steady spectrum of the moment, a
spectrogram whose columns are averaged."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402

from eeg.ui.workbench.player import amplitude_now, drift_removed, spectrogram_db  # noqa: E402

FS = 125.0


class PlayerSpectra(unittest.TestCase):
    def test_a_sine_reads_its_amplitude(self):
        t = np.arange(int(4 * FS)) / FS
        freqs, amplitude = amplitude_now(10.0 * np.sin(2 * np.pi * 10.0 * t), FS)
        peak = int(np.argmax(amplitude))
        self.assertAlmostEqual(freqs[peak], 10.0)
        self.assertAlmostEqual(amplitude[peak], 10.0, delta=1.5)

    def test_drift_is_removed_for_display_and_gaps_stay(self):
        t = np.arange(int(30 * FS)) / FS
        x = 20.0 * np.sin(2 * np.pi * 10.0 * t) + 200.0 * t - 3000.0      # a steep ramp under alpha
        x[1000:1010] = np.nan
        out = drift_removed(x[None, :], FS)[0]
        self.assertTrue(np.isnan(out[1000:1010]).all())
        middle = out[2000:3000]
        self.assertLess(abs(np.nanmean(middle)), 2.0)                       # the ramp gone
        self.assertAlmostEqual(np.nanstd(middle) * np.sqrt(2), 20.0, delta=2.0)   # alpha kept

    def test_spectrogram_columns_are_steadier_than_single_segments(self):
        rng = np.random.default_rng(0)
        x = rng.normal(0, 10, int(120 * FS))
        freqs, times, db = spectrogram_db(x, FS)
        self.assertGreater(freqs[0], 0.9)
        self.assertLess(np.std(db[:, 5:-5]), 3.0)                           # white noise: flat, little speckle


if __name__ == "__main__":
    unittest.main()
