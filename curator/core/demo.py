"""A made-up library to try Curator on, written to a temporary folder. No real person's data is in it.

Subject 01 is an olfactometer session with a BrainVision recording (odour markers, a flow dip on some
trials); subject 02 is a plain EDF recording with eyes open and eyes closed blocks.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import numpy as np

from . import export, library, notes, readers

CHANNELS = ["Fp1", "Fp2", "F3", "F4", "C3", "C4", "P3", "P4", "O1", "O2"]
FS = 250


def _eeg(seconds: float, seed: int, alpha=None) -> np.ndarray:
    t = np.arange(int(seconds * FS)) / FS
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(len(CHANNELS)):
        gain = 1.0 if alpha is None else np.interp(t, alpha[0], alpha[1])
        wave = (6 + 10 * gain * (i >= 6)) * np.sin(2 * np.pi * (9.5 + 0.2 * i) * t + i)
        wave += np.convolve(rng.normal(size=t.size), np.ones(15) / 3, "same") * 4
        rows.append(wave)
    return np.array(rows, dtype=np.float32)


def _olfactometer(folder: Path):
    session = folder / "olfactometer" / "20261214_103000_01"
    eeg = folder / "eeg"
    session.mkdir(parents=True)
    eeg.mkdir()
    meta = {"baslangic": "2026-12-14T10:30:00", "katilimci": {"kod": "01", "ad_soyad": "Example"},
            "klinik": {"protokol_adi": "Three odours"},
            "protokol": {"start_delay": 30, "loops": 4,
                         "steps": [{"scent": i, "duration": 2, "rest": 8} for i in (1, 2, 3)]},
            "koku_adlari": {"1": "Rose", "2": "Coffee", "3": "Lemon"}}
    (session / "oturum.json").write_text(json.dumps(meta), encoding="utf-8")
    (session / "klinik_rapor.txt").write_text("EXAMPLE REPORT\nKAYIT GEÇERLİ\n\nMade up for trying the program.\n",
                                              encoding="utf-8")
    data = _eeg(150, 26)
    data[:2] += 70 * np.exp(-((np.arange(data.shape[1]) / FS - 35.4) / 0.16) ** 2)
    header = ("Brain Vision Data Exchange Header File Version 1.0\n[Common Infos]\nDataFile=01_olfakto.eeg\n"
              "MarkerFile=01_olfakto.vmrk\nDataFormat=BINARY\nDataOrientation=MULTIPLEXED\n"
              "NumberOfChannels={}\nSamplingInterval={}\n[Binary Infos]\nBinaryFormat=IEEE_FLOAT_32\n"
              "[Channel Infos]\n").format(len(CHANNELS), int(1e6 / FS))
    header += "".join("Ch{}={},,1,µV\n".format(i, ch) for i, ch in enumerate(CHANNELS, 1))
    (eeg / "01_olfakto.vhdr").write_text(header, encoding="utf-8")
    data.T.astype("<f4").tofile(eeg / "01_olfakto.eeg")
    markers = "[Marker Infos]\nMk1=New Segment,,1,1,0,20261214103000000000\n"
    for i, t in enumerate(range(30, 150, 10), 1):
        code = 3 if i == 5 else 1 + (i - 1) % 3          # trial 5 carries a wrong code on purpose
        markers += "Mk{}=Stimulus,S  {},{},1,0\n".format(i + 1, code, t * FS + 1)
    (eeg / "01_olfakto.vmrk").write_text(markers, encoding="utf-8")
    flow = ["t_s,akis_l_dk,hedef_l_dk,trigger"]
    rng = np.random.default_rng(3)
    for t in np.arange(0, 150, 0.1):
        on = t >= 30 and t % 10 < 2
        dip = {3: 0.64, 10: 0.78, 11: 0.65}.get(int((t - 30) // 10) + 1, 1.0)
        flow.append("{:.1f},{:.3f},{},{}".format(t, max(0.0, 2.5 * on * dip + rng.uniform(-0.05, 0.05)),
                                                 2.5 if on else 0, int(on)))
    (session / "akis.csv").write_text("\n".join(flow), encoding="utf-8")
    (session / "olaylar.csv").write_text("olay,t_s\n", encoding="utf-8")
    n = notes.Notes(text="Use Alt + Left and Alt + Right to step through the odour markers.",
                    fields={"Smell test total": "31"})
    n.add(35.4, "Eye movement", "Artifact", "eeg/01_olfakto.vhdr")
    notes.save(folder, n)


def _resting(folder: Path):
    eeg = folder / "eeg"
    eeg.mkdir(parents=True)
    alpha = ([0, 59.9, 60, 119.9, 120, 180], [0.1, 0.1, 1.0, 1.0, 0.1, 0.1])
    data = _eeg(180, 7, alpha)
    signal = readers.SignalData(eeg / "02_rest.edf", FS, CHANNELS, ["uV"] * len(CHANNELS), data)
    export.write_edf(signal.path, signal, [(0.0, 60.0, "Eyes open"), (60.0, 60.0, "Eyes closed"),
                                           (120.0, 60.0, "Eyes open")], "02",
                     start=datetime(2026, 12, 10, 9, 15))


def make(root: Path) -> Path:
    """The example library under `root`; its path."""
    root = Path(root) / "Example library"
    root.mkdir(parents=True)
    library.ensure_config(root)
    config = library.load_config(root)
    config["fields"] = [{"name": "MMSE score", "when": "before", "hint": "0 to 30"},
                        {"name": "Smell test total", "when": "before"},
                        {"name": "Odours named correctly", "when": "after", "hint": "out of 3"},
                        {"name": "Handedness", "when": "other"}]
    _olfactometer(root / "01")
    from . import design
    session = library.load_subject(root / "01").profiles["olfactometer"][-1]
    config["design"] = design.from_session(session).to_dict()
    library.save_config(root, config)
    _resting(root / "02")
    return root
