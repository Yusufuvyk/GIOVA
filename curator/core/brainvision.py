"""BrainVision (.vhdr, .vmrk, .eeg) reader in plain NumPy. Reads only, never writes the files.

Taken from Olfakto İnceleyici and kept without MNE so a library of BrainVision files opens fast.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

MARKER_RE = re.compile(r"^Mk(\d+)=([^,]*),([^,]*),(\d+)(.*)$")

BINARY_DTYPES = {
    "IEEE_FLOAT_32": np.dtype("<f4"),
    "INT_16": np.dtype("<i2"),
    "UINT_16": np.dtype("<u2"),
    "INT_32": np.dtype("<i4"),
}


@dataclass
class BVChannel:
    index: int
    name: str
    reference: str
    resolution: float   # one stored unit = resolution * unit
    unit: str


@dataclass
class BVMarker:
    number: int
    kind: str           # Stimulus, Response, Comment, New Segment ...
    desc: str           # "S  1", "R  2", free text
    pos: int            # 1 based sample
    size: int = 1
    channel: int = 0
    date_str: str = ""
    t_s: float = 0.0

    @property
    def is_trigger(self) -> bool:
        return self.kind not in ("New Segment", "Comment", "Comments")


@dataclass
class BVHeader:
    common: dict
    binary: dict
    channels: list[BVChannel]


@dataclass
class BVRecording:
    vhdr_path: Path
    eeg_path: Path
    vmrk_path: Path | None
    fs: float
    channels: list[BVChannel]
    markers: list[BVMarker]
    data: np.ndarray                    # (n_channels, n_samples) float32, in the channels' unit
    start_time: datetime | None = None
    warnings: list[str] = field(default_factory=list)


def read_text(path: Path) -> str:
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def sibling(folder: Path, ref_name: str) -> Path | None:
    """DataFile or MarkerFile in the header's folder, whatever path or letter case the header wrote."""
    if not ref_name:
        return None
    direct = folder / ref_name
    if direct.is_file():
        return direct
    base = re.split(r"[\\/]", ref_name)[-1]
    if (folder / base).is_file():
        return folder / base
    low = base.lower()
    try:
        for p in folder.iterdir():
            if p.is_file() and p.name.lower() == low:
                return p
    except OSError:
        pass
    return None


def parse_vhdr(vhdr_path: Path) -> BVHeader:
    section = ""
    common: dict[str, str] = {}
    binary: dict[str, str] = {}
    channels: list[BVChannel] = []
    for raw in read_text(vhdr_path).splitlines():
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            continue
        if "=" not in line:
            continue
        key, val = (s.strip() for s in line.split("=", 1))
        if section == "Common Infos":
            common[key] = val
        elif section == "Binary Infos":
            binary[key] = val
        elif section == "Channel Infos" and key.startswith("Ch"):
            parts = val.split(",")
            name = parts[0].strip() if parts and parts[0].strip() else key
            ref = parts[1].strip() if len(parts) > 1 else ""
            try:
                res = float(parts[2]) if len(parts) > 2 and parts[2].strip() else 1.0
            except ValueError:
                res = 1.0
            unit = parts[3].strip() if len(parts) > 3 and parts[3].strip() else "µV"
            try:
                idx = int(key[2:]) - 1
            except ValueError:
                idx = len(channels)
            channels.append(BVChannel(idx, name, ref, res, unit))
    return BVHeader(common, binary, channels)


def sampling_rate(header: BVHeader) -> float:
    interval = header.common.get("SamplingInterval", "")
    if not interval:
        raise ValueError("The header gives no SamplingInterval")
    return 1e6 / float(interval)


def parse_vmrk(vmrk_path: Path, fs: float) -> tuple[list[BVMarker], datetime | None]:
    markers: list[BVMarker] = []
    start: datetime | None = None
    if vmrk_path is None or not Path(vmrk_path).is_file():
        return markers, start
    for raw in read_text(vmrk_path).splitlines():
        m = MARKER_RE.match(raw.strip())
        if not m:
            continue
        rest = m[5].split(",") if m[5] else []
        size = int(rest[1]) if len(rest) > 1 and rest[1].strip().isdigit() else 1
        channel = int(rest[2]) if len(rest) > 2 and rest[2].strip().isdigit() else 0
        date_str = rest[3].strip() if len(rest) > 3 else ""
        kind, pos = m[2].strip(), int(m[4])
        if kind == "New Segment" and len(date_str) >= 14 and start is None:
            try:
                start = datetime.strptime(date_str[:14], "%Y%m%d%H%M%S")
            except ValueError:
                pass
        markers.append(BVMarker(int(m[1]), kind, m[3].strip(), pos, size, channel, date_str,
                                (pos - 1) / fs if fs > 0 else 0.0))
    return markers, start


def files_of(vhdr_path: Path, header: BVHeader | None = None) -> tuple[Path | None, Path | None]:
    """The data and marker files a header points to, when they exist."""
    vhdr_path = Path(vhdr_path)
    header = header or parse_vhdr(vhdr_path)
    data = sibling(vhdr_path.parent, header.common.get("DataFile", vhdr_path.with_suffix(".eeg").name))
    if data is None and vhdr_path.with_suffix(".eeg").is_file():
        data = vhdr_path.with_suffix(".eeg")
    marker = sibling(vhdr_path.parent, header.common.get("MarkerFile", vhdr_path.with_suffix(".vmrk").name))
    if marker is None and vhdr_path.with_suffix(".vmrk").is_file():
        marker = vhdr_path.with_suffix(".vmrk")
    return data, marker


def estimate_duration(vhdr_path: Path) -> float | None:
    """Seconds, from the header and the data file's size, without reading the samples."""
    try:
        header = parse_vhdr(vhdr_path)
        fs = sampling_rate(header)
        n_ch = int(header.common.get("NumberOfChannels", len(header.channels) or 0))
        dtype = BINARY_DTYPES.get(header.binary.get("BinaryFormat", "IEEE_FLOAT_32").upper())
        data, _ = files_of(vhdr_path, header)
        if n_ch <= 0 or dtype is None or data is None:
            return None
        n = data.stat().st_size // (n_ch * dtype.itemsize)
        return n / fs if n > 0 else None
    except (OSError, ValueError):
        return None


def start_time(vhdr_path: Path) -> datetime | None:
    try:
        header = parse_vhdr(vhdr_path)
        _, marker = files_of(vhdr_path, header)
        return parse_vmrk(marker, sampling_rate(header))[1] if marker else None
    except (OSError, ValueError):
        return None


def read_brainvision(vhdr_path: Path) -> BVRecording:
    vhdr_path = Path(vhdr_path)
    header = parse_vhdr(vhdr_path)
    fs = sampling_rate(header)
    n_ch = int(header.common.get("NumberOfChannels", len(header.channels) or 1))
    channels = list(header.channels)
    for i in range(len(channels), n_ch):
        channels.append(BVChannel(i, f"Ch{i + 1}", "", 1.0, "µV"))
    channels = channels[:n_ch]
    data_path, marker_path = files_of(vhdr_path, header)
    markers, start = parse_vmrk(marker_path, fs) if marker_path else ([], None)
    warnings: list[str] = []
    empty = np.zeros((n_ch, 0), dtype=np.float32)
    if data_path is None:
        warnings.append("The data file named in the header was not found")
        return BVRecording(vhdr_path, vhdr_path.with_suffix(".eeg"), marker_path, fs, channels, markers, empty,
                           start, warnings)
    if header.common.get("DataFormat", "BINARY").upper() != "BINARY":
        raise ValueError("Only BINARY BrainVision data can be read")
    fmt = header.binary.get("BinaryFormat", "IEEE_FLOAT_32").upper()
    dtype = BINARY_DTYPES.get(fmt)
    if dtype is None:
        raise ValueError(f"Unsupported BinaryFormat {fmt}")
    raw = np.fromfile(data_path, dtype=dtype)
    n = raw.size // n_ch
    if n == 0:
        return BVRecording(vhdr_path, data_path, marker_path, fs, channels, markers, empty, start, warnings)
    raw = raw[: n * n_ch]
    if header.common.get("DataOrientation", "MULTIPLEXED").upper() == "VECTORIZED":
        data = raw.reshape((n_ch, n)).astype(np.float32)
    else:
        data = raw.reshape((n, n_ch)).T.astype(np.float32, copy=True)
    scales = np.array([c.resolution for c in channels], dtype=np.float32)[:, None]
    if not np.allclose(scales, 1.0):
        data *= scales
    return BVRecording(vhdr_path, data_path, marker_path, fs, channels, markers, data, start, warnings)
