"""PyPREP's answer to a recording, for tests/test_clean.py (ReferenceTests): GIOVA's PREP must give the same numbers.

PyPREP needs a newer MNE-Python than GIOVA, so it is run in an environment of its own and only its answer is kept:

    .venv/Scripts/python tests/test_clean.py --write recording.npz          (GIOVA's environment)
    python tools/pyprep_reference.py recording.npz tests/data/pyprep_reference.json     (one with `pip install pyprep`)

PyPREP's check of the spectrum is switched off: it is not in the paper, and GIOVA does not have it.
"""
import json
import sys

import mne
import numpy as np
import pyprep
from pyprep import NoisyChannels, Reference

SEED = 42
#: every this many samples of the cleaned signal is kept
STEP = 250


def main(source, target):
    mne.set_log_level("ERROR")
    with np.load(source) as stored:
        x, fs, names = stored["x"], float(stored["fs"]), [str(n) for n in stored["names"]]
    raw = mne.io.RawArray(x * 1e-6, mne.create_info(names, fs, "eeg"))
    raw.set_montage("standard_1005")
    NoisyChannels.find_bad_by_PSD = lambda self, *args, **kwargs: setattr(self, "bad_by_psd", [])
    judge = NoisyChannels(raw, random_state=np.random.RandomState(SEED))
    judge.find_all_bads()
    found, told = judge.get_bads(as_dict=True), judge._extra_info
    cleaned = Reference(raw.copy(), {"ref_chs": names, "reref_chs": names}, random_state=SEED)
    cleaned.perform_reference()
    answer = {
        "made with": "PyPREP {}, MNE-Python {}, NumPy {}".format(pyprep.__version__, mne.__version__, np.__version__),
        "bad": sorted(found["bad_all"]),
        "measures": {
            "deviation": told["bad_by_deviation"]["robust_channel_deviations"],
            "noise": told["bad_by_hf_noise"]["hf_noise_zscores"],
            "correlation": told["bad_by_correlation"]["bad_window_fractions"],
            "prediction": told["bad_by_ransac"]["bad_window_fractions"]},
        "interpolated": sorted(cleaned.interpolated_channels),
        "step": STEP,
        "signal": np.round(cleaned.raw.get_data()[:, ::STEP] * 1e6, 9)}
    with open(target, "w", encoding="utf-8", newline="\n") as out:
        json.dump(answer, out, default=lambda array: array.tolist())
        out.write("\n")


if __name__ == "__main__":
    main(*sys.argv[1:3])
