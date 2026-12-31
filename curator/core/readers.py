"""Opening a recording, whatever its format, as one plain structure the viewer and the export share.

BrainVision is read by Curator's own reader (fast, no MNE). Every other format goes through MNE when it
is installed, so EDF, BDF, GDF, EEGLAB, FIF, Neuroscan, Nihon Kohden, eXimia and the rest open the same
way. What a file is, is decided by its extension alone (SIGNAL_FORMATS).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from . import brainvision

#: The extension that names a recording, and its format's name. Files that only accompany one
#: (.vmrk, .eeg beside a .vhdr, .fdt beside a .set) are in COMPANIONS.
SIGNAL_FORMATS = {
    ".vhdr": "BrainVision",
    ".edf": "EDF",
    ".bdf": "BDF",
    ".gdf": "GDF",
    ".set": "EEGLAB",
    ".fif": "FIF",
    ".cnt": "Neuroscan CNT",
    ".mff": "EGI MFF",
    ".eeg": "Nihon Kohden",
    ".nxe": "eXimia",
    ".xdf": "XDF",
}
#: Files that travel with a recording of the same stem.
COMPANIONS = {".vhdr": (".vmrk", ".eeg"), ".set": (".fdt",)}


@dataclass
class Event:
    t_s: float
    label: str
    duration: float = 0.0
    comment: bool = False        # a free text marker someone typed, not a stimulus code


@dataclass
class SignalData:
    path: Path
    fs: float
    channels: list[str]
    units: list[str]
    data: np.ndarray                     # (n_channels, n_samples) float32
    events: list[Event] = field(default_factory=list)
    start_time: datetime | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def n_samples(self) -> int:
        return int(self.data.shape[1]) if self.data.ndim == 2 else 0

    @property
    def duration_s(self) -> float:
        return self.n_samples / self.fs if self.fs > 0 else 0.0


def format_of(path: Path) -> str | None:
    """The recording format a file names, or None when it is not a recording by itself."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".eeg" and path.with_suffix(".vhdr").exists():
        return None                      # BrainVision data, opened through its header
    if ext == ".eeg":
        # A lone .eeg is Nihon Kohden only with its .pnt/.21e beside it; otherwise it is BrainVision data
        # whose header is elsewhere.
        siblings = {p.suffix.lower() for p in path.parent.glob(path.stem + ".*")}
        return SIGNAL_FORMATS[".eeg"] if {".pnt", ".21e"} & siblings else None
    return SIGNAL_FORMATS.get(ext)


def companions(path: Path) -> list[Path]:
    """The recording file and the files that belong with it, as they are on disk."""
    path = Path(path)
    out = [path]
    if path.suffix.lower() == ".vhdr":
        try:
            data, marker = brainvision.files_of(path)
        except (OSError, ValueError):
            data, marker = None, None
        out += [p for p in (data, marker) if p is not None]
    for ext in COMPANIONS.get(path.suffix.lower(), ()):
        for cand in (path.with_suffix(ext), path.with_suffix(ext.upper())):
            if cand.is_file() and cand not in out:
                out.append(cand)
    return out


def _edf_header(path: Path) -> tuple[float, datetime | None] | None:
    """Duration and start of an EDF/BDF file from its 256 byte header."""
    try:
        with open(path, "rb") as f:
            head = f.read(256)
        n_records = int(head[236:244].decode("ascii").strip())
        record_s = float(head[244:252].decode("ascii").strip())
        try:
            start = datetime.strptime(head[168:184].decode("ascii"), "%d.%m.%y%H.%M.%S")
        except ValueError:
            start = None
        if start is not None and start.year == 1985 and b"Startdate X" in head[88:168]:
            start = None                 # EDF+ for "date not known"
        return (n_records * record_s if n_records > 0 else None), start
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def quick_info(path: Path) -> tuple[float | None, datetime | None]:
    """Duration in seconds and start time, cheaply (headers only); None where it cannot be told."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".vhdr":
        return brainvision.estimate_duration(path), brainvision.start_time(path)
    if ext in (".edf", ".bdf"):
        found = _edf_header(path)
        if found:
            return found
    return None, None


def read_signal(path: Path) -> SignalData:
    """The whole recording in memory. Raises ValueError with a readable message when it cannot be read."""
    path = Path(path)
    if path.suffix.lower() == ".vhdr":
        bv = brainvision.read_brainvision(path)
        events = [Event(m.t_s, m.desc or m.kind, 0.0) for m in bv.markers if m.is_trigger]
        events += [Event(m.t_s, m.desc, 0.0, True) for m in bv.markers
                   if m.kind in ("Comment", "Comments") and m.desc]
        events.sort(key=lambda e: e.t_s)
        return SignalData(path, bv.fs, [c.name for c in bv.channels], [c.unit for c in bv.channels], bv.data,
                          events, bv.start_time, bv.warnings)
    return _read_with_mne(path)


def _read_with_mne(path: Path) -> SignalData:
    try:
        import mne
    except ImportError as exc:
        raise ValueError("Reading {} files needs MNE, which is not installed".format(path.suffix)) from exc
    mne.set_log_level("ERROR")
    try:
        raw = mne.io.read_raw(str(path), preload=True, verbose="ERROR")
    except Exception as exc:  # MNE raises many kinds for unreadable files
        raise ValueError("Could not read {}: {}".format(path.name, exc)) from exc
    data = raw.get_data()
    units, scaled = [], np.empty(data.shape, dtype=np.float32)
    for i, kind in enumerate(raw.get_channel_types()):
        if kind in ("eeg", "eog", "emg", "ecg", "seeg", "ecog", "dbs", "bio"):
            scaled[i] = data[i] * 1e6
            units.append("µV")
        else:
            scaled[i] = data[i]
            units.append("")
    # with a measurement date, MNE counts onsets from it, which includes the samples before the first one kept
    offset = raw.first_time if raw.annotations.orig_time is not None else 0.0
    events = [Event(float(a["onset"]) - offset, str(a["description"]), float(a["duration"]))
              for a in raw.annotations]
    meas = raw.info.get("meas_date")
    start = meas.replace(tzinfo=None) if meas is not None else None
    return SignalData(path, float(raw.info["sfreq"]), list(raw.ch_names), units, scaled, events, start)


def display_filter(signal: np.ndarray, fs: float, high_pass: float | None = None, low_pass: float | None = None,
                   notch: float | None = None) -> np.ndarray:
    """Zero phase FFT filter for the screen only; the files are never changed. The mean is always removed."""
    n = signal.shape[-1]
    y = signal.astype(np.float32, copy=True)
    if n < 16 or fs <= 0:
        return y
    y -= y.mean(axis=-1, keepdims=True)
    if not (high_pass or low_pass or notch):
        return y
    freqs = np.fft.rfftfreq(n, d=1.0 / fs)
    mask = np.ones(freqs.shape, dtype=np.float32)
    if high_pass:
        width = max(0.2, high_pass * 0.3)
        mask *= np.clip((freqs - (high_pass - width)) / (2.0 * width), 0.0, 1.0)
    if low_pass:
        width = max(1.0, low_pass * 0.1)
        mask *= np.clip(((low_pass + width) - freqs) / (2.0 * width), 0.0, 1.0)
    if notch:
        for harmonic in (notch, notch * 2.0):
            if harmonic < fs / 2.0:
                mask *= np.clip((np.abs(freqs - harmonic) - 0.5) / 1.5, 0.0, 1.0)
    spectrum = np.fft.rfft(y, axis=-1) * mask
    return np.fft.irfft(spectrum, n=n, axis=-1).astype(np.float32)
