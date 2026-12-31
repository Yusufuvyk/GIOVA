"""GIOVA's HAPPE and BEAPP steps beside the original programs, run in MATLAB R2025b on the signals made here.

HAPPE 1.0 (with the EEGLAB 14.0.0b, MARA and FASTER functions it brings) and BEAPP's spectrum;
tests/data/matlab_reference.json holds what their own functions gave (tools/matlab_reference.m makes it anew). ICA is
not in it: it is solved another way, and every start ends elsewhere.
"""
import json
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

from test_clean import CAP, FS, fields  # noqa: E402
from test_happe import components  # noqa: E402
from eeg.core.wavelets import large_part  # noqa: E402
from eeg.pipeline import clean, compute, mara  # noqa: E402
from eeg.pipeline.data import Epochs  # noqa: E402

#: MARA.m knows no T3 and T4, today's T7 and T8 (GIOVA knows both names); EKG is no place on the head for either
NAMES = ["Fp1", "Fp2", "F7", "F3", "Fz", "F4", "F8", "T7", "C3", "Cz", "C4", "T8", "P7", "P3", "Pz", "P4", "P8", "O1",
         "O2", "EKG"]


def signals():
    """What both programs were given."""
    names = CAP[:32]
    x = fields(names, 60, seed=5, noise=0.5)
    rng = np.random.default_rng(6)
    x[5] += rng.normal(0, 40, x.shape[1])                       # a loose electrode
    x[9, 2300:2600] += 400 * np.hanning(300)                    # one that moved in the third trial
    maps, sources = components()
    return {"x": x, "fs": FS, "names": names, "maps": maps, "sources": sources, "mfs": 256.0, "mnames": NAMES}


class MatlabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.given = signals()
        cls.matlab = json.loads((ROOT / "tests" / "data" / "matlab_reference.json").read_text(encoding="utf-8"))

    def trials(self, centred=False):
        x = self.given["x"][:, :10000].reshape(32, 10, 1000).transpose(1, 0, 2)
        if centred:
            x = x - x.mean(axis=2, keepdims=True)               # `pmtm` leaves a trial's mean in, below 1 Hz
        return Epochs(x, FS, self.given["names"], ["a"] * 10, 0.0, list(range(1, 11)))

    def test_the_same_bad_channels(self):
        found, _ = clean.spectrum_bad_channels(self.given["x"], FS, self.given["names"])
        theirs = [name for one in self.matlab["rounds"] for name in one]
        self.assertEqual(sorted(found), sorted(theirs))
        self.assertIn(CAP[5], theirs)

    def test_the_same_part_of_a_component_stands_out(self):
        for source, theirs in zip(self.given["sources"], self.matlab["part"]):
            np.testing.assert_allclose(large_part(source[:5000])[::50], theirs, atol=1e-4)

    def test_mara_gives_the_same_probabilities(self):
        found, _ = mara.artifact_probability(self.given["maps"], self.given["sources"], 256.0, NAMES)
        theirs = np.array(self.matlab["mara"])
        # 5 and 9 have a spectrum no 1/f curve fits: where the search for one stops hangs on the last digit
        clear = np.setdiff1d(np.arange(12), (5, 9))
        np.testing.assert_allclose(found[clear], theirs[clear], atol=5e-4)
        np.testing.assert_allclose(found, theirs, atol=0.15)
        self.assertEqual(list(found > 0.5), list(theirs > 0.5))

    def test_the_same_channels_in_the_same_trials(self):
        found = clean.faster_channels_in_trials(self.trials().data)
        theirs = [[k for k, bad in enumerate(row) if bad] for row in self.matlab["cells"]]
        self.assertEqual([sorted(one) for one in found], theirs)
        self.assertIn(9, theirs[2])

    def test_the_same_multitaper_spectrum(self):
        # 3 tapers of these 4 s, as BEAPP's
        ours = compute.multitaper_spectrum(self.trials(centred=True), bandwidth=1.0)
        np.testing.assert_allclose(ours.freqs, self.matlab["f"], atol=1e-9)
        # both weight a taper by how little it leaks; MATLAB then divides by 3, MNE-Python by the weights' sum (2.957)
        ratio = ours.power[:3, 0] / np.array(self.matlab["eigen"])
        inside = (ours.freqs >= 1) & (ours.freqs <= 40)
        np.testing.assert_allclose(ratio, 3 / 2.957, rtol=0.03)
        # `pmtm` as BEAPP calls it weights the tapers anew at every frequency; band power is the same within 2%
        change = ours.power[:3, 0][:, inside] / np.array(self.matlab["adaptive"])[:, inside]
        self.assertLess(abs(np.median(change) - 1), 0.02)


def write_signals(path):
    """The signals and the channels' places as a .mat file, for tools/matlab_reference.m."""
    from scipy.io import savemat
    given = signals()
    places = clean._places(tuple(given["names"]))
    # EKG is nowhere: MARA goes by the names, and EEGLAB only wants a number
    heads = clean._places(tuple("P9" if name == "EKG" else name for name in NAMES))
    savemat(path, {**given, "names": np.array(given["names"], object), "mnames": np.array(NAMES, object),
                   "xyz": places, "mxyz": heads})


if __name__ == "__main__":
    if sys.argv[1:2] == ["--write"]:
        write_signals(sys.argv[2])
    else:
        unittest.main()
