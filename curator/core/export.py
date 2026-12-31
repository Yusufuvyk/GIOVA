"""Subjects written out for GIOVA: one EDF+ file per recording, its events and notes as annotations,
and one summary table for the whole export.

EDF+ is written here, without other libraries: 16 bit samples, one second records, an annotation
channel. GIOVA, MNE and EEGLAB read it. Names are left out unless asked for: the patient field holds the
subject code only.
"""

from __future__ import annotations

import csv
import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

import numpy as np

from . import library, notes as notes_mod, readers
from .profiles import Subject

_TO_ASCII = str.maketrans("çÇğĞıİöÖşŞüÜµ", "cCgGiIoOsSuUu")
_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
EVERY, MAIN = "every", "main"
#: the header date EDF+ writes when the real one is not known
UNKNOWN_DATE = datetime(1985, 1, 1)


@dataclass
class Options:
    recordings: str = MAIN          # MAIN: the subject's main recording; EVERY: all of them
    pseudonymise: bool = True       # code only, never a name, in the files and the table
    time_notes: bool = True         # time notes as annotations ("Note: ...")
    summary: bool = True            # subjects_summary.csv


@dataclass
class Result:
    subject: str
    recording: str = ""
    path: Path | None = None
    events: int = 0
    error: str = ""


@dataclass
class Report:
    folder: Path
    results: list[Result] = field(default_factory=list)
    summary: Path | None = None

    def text(self) -> str:
        done = sum(1 for r in self.results if r.path)
        parts = ["{} of {} recordings written".format(done, len(self.results))]
        if self.summary:
            parts.append("summary in {}".format(self.summary.name))
        return ", ".join(parts)


def ascii_text(text: str, underscores: bool = False) -> str:
    out = re.sub(r"[^\x20-\x7E]", "", (text or "").translate(_TO_ASCII)).strip()
    return re.sub(r"\s+", "_", out) if underscores else out


def _field(text: str, length: int) -> bytes:
    return ascii_text(text).encode("ascii", "ignore")[:length].ljust(length, b" ")


def _number(value: float, length: int = 8) -> bytes:
    for text in ("{:.6g}".format(value), "{:.4f}".format(value), "{:.2f}".format(value), "{:.1f}".format(value),
                 str(int(round(value)))):
        if len(text) <= length:
            return text.encode("ascii").ljust(length, b" ")
    return str(int(round(value)))[:length].encode("ascii").ljust(length, b" ")


def _tal(record_onset: float, events) -> bytes:
    """One data record's Time-stamped Annotation Lists: the record's own onset first, then its events."""
    def stamp(value):
        text = "+{:.4f}".format(max(0.0, value)).rstrip("0").rstrip(".")
        return text if text != "+" else "+0"
    parts = [stamp(record_onset).encode("ascii") + b"\x14\x14\x00"]
    for onset, duration, label in events:
        label = (label or "").replace("\x14", " ").replace("\x15", " ").replace("\x00", "").strip()
        if not label:
            continue
        head = stamp(onset).encode("ascii")
        if duration and duration > 0:
            head += b"\x15" + "{:.4f}".format(duration).rstrip("0").rstrip(".").encode("ascii")
        parts.append(head + b"\x14" + label.encode("utf-8") + b"\x14\x00")
    return b"".join(parts)


def write_edf(path: Path, signal: readers.SignalData, annotations, code: str = "X", name: str = "X",
              start: datetime | None = None) -> Path:
    """EDF+C file of `signal` with `annotations` [(onset s, duration s, label)]."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    n_ch, n, fs = len(signal.channels), signal.n_samples, float(signal.fs)
    if n_ch <= 0 or n <= 0 or fs <= 0:
        raise ValueError("The recording holds no samples")
    record_s = 1.0
    per_record = max(1, int(round(fs)))
    if abs(per_record - fs) > 1e-3:
        record_s = per_record / fs
    n_records = int(math.ceil(n / per_record))
    buckets = [[] for _ in range(n_records)]
    for onset, duration, label in sorted(annotations, key=lambda a: a[0]):
        if 0 <= onset <= n_records * record_s:
            buckets[min(n_records - 1, int(onset // record_s))].append((onset, duration, label))
    tals = [_tal(r * record_s, buckets[r]) for r in range(n_records)]
    ann_samples = max(60, int(math.ceil(max(len(t) for t in tals) / 2.0)) + 8)
    lows, highs = [], []
    for c in range(n_ch):
        lo, hi = float(np.nanmin(signal.data[c])), float(np.nanmax(signal.data[c]))
        if not (math.isfinite(lo) and math.isfinite(hi)) or hi - lo < 1e-3:
            lo, hi = -100.0, 100.0
        else:
            margin = max(1.0, (hi - lo) * 0.05)
            lo, hi = lo - margin, hi + margin
        lows.append(lo)
        highs.append(hi)
    when = start or signal.start_time
    code = ascii_text(code, True) or "X"
    patient = "{} X X {}".format(code, ascii_text(name, True) or "X")
    if when is None:                     # EDF+ says "Startdate X" for an unknown date; the header holds 1985
        when, day = UNKNOWN_DATE, "X"
    else:
        day = "{:02d}-{}-{:04d}".format(when.day, _MONTHS[when.month - 1], when.year)
    recording = "Startdate {} {} X GIOVA_Curator".format(day, code)
    ns = n_ch + 1
    head = bytearray()
    head += _field("0", 8) + _field(patient, 80) + _field(recording, 80)
    head += _field(when.strftime("%d.%m.%y"), 8) + _field(when.strftime("%H.%M.%S"), 8)
    head += _field(str(256 * (ns + 1)), 8) + _field("EDF+C", 44) + _field(str(n_records), 8)
    head += _number(record_s) + _field(str(ns), 4)
    for label in list(signal.channels) + ["EDF Annotations"]:
        head += _field(label, 16)
    head += b"".join(_field("", 80) for _ in range(ns))
    for c in range(n_ch):
        head += _field(signal.units[c] if c < len(signal.units) else "", 8)
    head += _field("", 8)
    head += b"".join(_number(v) for v in lows) + _field("-1", 8)
    head += b"".join(_number(v) for v in highs) + _field("1", 8)
    head += b"".join(_field("-32768", 8) for _ in range(ns)) + b"".join(_field("32767", 8) for _ in range(ns))
    head += b"".join(_field("", 80) for _ in range(ns))
    head += b"".join(_field(str(per_record), 8) for _ in range(n_ch)) + _field(str(ann_samples), 8)
    head += b"".join(_field("", 32) for _ in range(ns))
    assert len(head) == 256 * (ns + 1)
    low = np.array(lows)[:, None]
    scale = 65535.0 / (np.array(highs) - np.array(lows))[:, None]
    digital = np.clip(np.round((signal.data.astype(np.float64) - low) * scale - 32768.0), -32768, 32767)
    digital = digital.astype("<i2")
    if n_records * per_record > n:
        zero = np.clip(np.round((0.0 - low) * scale - 32768.0), -32768, 32767).astype("<i2")
        digital = np.concatenate([digital, np.repeat(zero, n_records * per_record - n, axis=1)], axis=1)
    with open(path, "wb") as out:
        out.write(head)
        for r in range(n_records):
            out.write(np.ascontiguousarray(digital[:, r * per_record:(r + 1) * per_record]).tobytes())
            out.write(tals[r] + b"\x00" * (ann_samples * 2 - len(tals[r])))
    return path


def annotations_for(subject: Subject, signal: readers.SignalData, notes: notes_mod.Notes, recording_key: str,
                    options: Options):
    out = [(e.t_s, e.duration, library.event_label(subject, e.label)) for e in signal.events]
    if options.time_notes:
        for note in notes.for_recording(recording_key):
            label = "Note: {}".format(" ".join(x for x in (note.tag, note.text) if x)).strip()
            out.append((note.t_s, 0.0, label))
    return out


def export(subjects: list[Subject], folder: Path, options: Options | None = None,
           log: Callable[[str], None] | None = None, progress: Callable[[int, int], None] | None = None) -> Report:
    options = options or Options()
    log = log or (lambda _m: None)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    report = Report(folder)
    rows = []
    jobs = []
    for subject in subjects:
        if options.recordings == EVERY:
            chosen = subject.recordings
        else:
            main = library.main_recording(subject)
            chosen = [main] if main else []
        if not chosen:
            report.results.append(Result(subject.code, error="no recording"))
            log("{}: no recording".format(subject.code))
        jobs += [(subject, rec) for rec in chosen]
    for i, (subject, rec) in enumerate(jobs):
        if progress:
            progress(i, len(jobs))
        notes = notes_mod.load(subject.folder)
        key = rec.path.relative_to(subject.folder).as_posix()
        stem = ascii_text(subject.code, True) or "subject"
        if options.recordings == EVERY and len(subject.recordings) > 1:
            stem += "_" + ascii_text(rec.path.stem, True)
        target = folder / (stem + ".edf")
        try:
            signal = readers.read_signal(rec.path)
            annotations = annotations_for(subject, signal, notes, key, options)
            name = "X" if options.pseudonymise else (notes.name or subject.name or "X")
            write_edf(target, signal, annotations, subject.code, name)
        except (ValueError, OSError) as exc:
            report.results.append(Result(subject.code, key, error=str(exc)))
            log("{}: {}".format(subject.code, exc))
            continue
        report.results.append(Result(subject.code, key, target, len(signal.events)))
        log("{} written ({} channels, {} events)".format(target.name, len(signal.channels), len(signal.events)))
        row = {"subject": subject.code}
        if not options.pseudonymise:
            row["name"] = notes.name or subject.name
        row.update({"recorded": subject.recorded, "status": notes.status or subject.status,
                    "status_reason": notes.reason, "recording": key, "edf_file": target.name,
                    "duration_s": "{:.2f}".format(signal.duration_s), "channels": len(signal.channels),
                    "fs_hz": "{:g}".format(signal.fs), "events": len(signal.events),
                    "tags": ", ".join(notes.tags), "note": notes.text.replace("\n", " ")})
        for label, value in subject.details:
            row.setdefault(label.lower(), value)
        for label, value in notes.fields.items():
            row.setdefault(label, value)
        rows.append(row)
    if progress:
        progress(len(jobs), len(jobs))
    if options.summary and rows:
        columns = []
        for row in rows:
            columns += [k for k in row if k not in columns]
        report.summary = folder / "subjects_summary.csv"
        with open(report.summary, "w", newline="", encoding="utf-8-sig") as out:
            writer = csv.DictWriter(out, fieldnames=columns, delimiter=";")
            writer.writeheader()
            writer.writerows(rows)
    return report
