"""A subject's notes, kept beside its files in curator_notes.json. The recordings are never touched.

Notes hold a display name, a status chosen by the reader (over what the data says), a general note,
quick tags, time notes tied to one recording, and free fields the library defines (a test score, a date).
A subject that only has Olfakto İnceleyici's notlar.json is read from it; saving writes curator_notes.json
and leaves notlar.json as it was.
"""

from __future__ import annotations

import json
import math
import os
import shutil
import tempfile
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .library import LEGACY_NOTES, NOTES

#: Olfakto İnceleyici's statuses, as Curator names them.
LEGACY_STATUS = {
    "GEÇERLİ": "Valid", "TEKRAR İNCELE": "Check again", "YARIDA KALDI": "Incomplete", "HARİÇ TUT": "Exclude",
    "EŞLEME SORUNLU": "Sync issue", "PLANLI DURDURULDU": "Stopped as planned",
}


@dataclass
class TimeNote:
    id: str
    t_s: float
    text: str
    tag: str = ""
    recording: str = ""          # the recording's path under the subject folder; "" for every recording
    created: str = ""

    @property
    def time_label(self) -> str:
        return "{:02d}:{:05.2f}".format(int(self.t_s // 60), self.t_s % 60)


@dataclass
class Notes:
    name: str = ""
    status: str = ""
    reason: str = ""
    text: str = ""
    tags: list[str] = field(default_factory=list)
    fields: dict[str, str] = field(default_factory=dict)
    time_notes: list[TimeNote] = field(default_factory=list)
    updated: str = ""
    legacy: bool = False         # read from notlar.json

    def add(self, t_s: float, text: str, tag: str = "", recording: str = "") -> TimeNote:
        note = TimeNote(uuid.uuid4().hex[:8], round(float(t_s), 3), text.strip(), tag.strip(), recording,
                        datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        self.time_notes.append(note)
        self.time_notes.sort(key=lambda n: n.t_s)
        return note

    def remove(self, note_id: str) -> None:
        self.time_notes = [n for n in self.time_notes if n.id != note_id]

    def for_recording(self, recording: str) -> list[TimeNote]:
        return [n for n in self.time_notes if not n.recording or n.recording == recording]

    def searchable(self) -> str:
        parts = [self.name, self.status, self.reason, self.text, " ".join(self.tags), " ".join(self.fields.values())]
        parts += ["{} {}".format(n.tag, n.text) for n in self.time_notes]
        return " ".join(parts).lower()


def _time_notes(items, recording_key="recording") -> list[TimeNote]:
    out = []
    for item in items or []:
        t = float(item.get("t_s", 0.0))
        if not math.isfinite(t) or t < 0:
            continue
        out.append(TimeNote(str(item.get("id") or uuid.uuid4().hex[:8]), t, str(item.get("text", "")),
                            str(item.get("tag", "")), str(item.get(recording_key, "")),
                            str(item.get("created", item.get("created_at", "")))))
    return sorted(out, key=lambda n: n.t_s)


def _legacy(raw: dict, folder: Path) -> Notes:
    """notlar.json as Curator notes: MMSE and smell test scores become fields."""
    fields = {}
    mmse = raw.get("mmse") or {}
    smell = raw.get("smell_test") or {}
    for label, value in (("MMSE score", mmse.get("score")), ("MMSE date", mmse.get("date")),
                         ("MMSE note", mmse.get("note")), ("Smell test total", smell.get("total_score")),
                         ("Smell threshold", smell.get("threshold")),
                         ("Smell discrimination", smell.get("discrimination")),
                         ("Smell identification", smell.get("identification")),
                         ("Smell test class", "" if smell.get("classification") in (None, "Belirtilmedi")
                          else smell.get("classification")),
                         ("Smell test date", smell.get("date")), ("Smell test note", smell.get("note"))):
        if value not in (None, ""):
            fields[label] = str(value)
    notes = Notes(str(raw.get("custom_name", "")), "", str(raw.get("status_reason", "")),
                  str(raw.get("general_note", "")), [str(t) for t in raw.get("tags", [])], fields,
                  _time_notes(raw.get("timestamp_notes")), str(raw.get("updated_at", "")), True)
    override = str(raw.get("status_override", "")).strip()
    notes.status = LEGACY_STATUS.get(override, override)
    # Olfakto İnceleyici kept a recording's path as the header's file name; Curator keeps it under the subject
    for note in notes.time_notes:
        if note.recording and "/" not in note.recording:
            match = next(iter(folder.rglob(note.recording)), None)
            note.recording = match.relative_to(folder).as_posix() if match else note.recording
    return notes


def load(folder: Path) -> Notes:
    folder = Path(folder)
    for name in (NOTES, LEGACY_NOTES):
        path = folder / name
        if not path.is_file():
            continue
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if name == LEGACY_NOTES:
                return _legacy(raw, folder)
            return Notes(str(raw.get("name", "")), str(raw.get("status", "")), str(raw.get("reason", "")),
                         str(raw.get("text", "")), [str(t) for t in raw.get("tags", [])],
                         {str(k): str(v) for k, v in (raw.get("fields") or {}).items()},
                         _time_notes(raw.get("time_notes")), str(raw.get("updated", "")))
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return Notes()


def save(folder: Path, notes: Notes) -> Path:
    """Write the notes at once and whole: a half written file is never left behind."""
    folder = Path(folder)
    notes.updated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    payload = {"name": notes.name, "status": notes.status, "reason": notes.reason, "text": notes.text,
               "tags": notes.tags, "fields": notes.fields,
               "time_notes": [asdict(n) for n in notes.time_notes], "updated": notes.updated}
    path = folder / NOTES
    handle, temp = tempfile.mkstemp(dir=folder, prefix=".curator-notes-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(payload, out, ensure_ascii=False, indent=2)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    notes.legacy = False
    return path


def attach(folder: Path, source: Path) -> Path:
    """Copy a file (a scanned form, a test sheet) into the subject's files folder; never overwrites."""
    source = Path(source)
    dest_dir = Path(folder) / "files"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / source.name
    n = 2
    while dest.exists() and dest.resolve() != source.resolve():
        dest = dest_dir / "{}_{}{}".format(source.stem, n, source.suffix)
        n += 1
    if dest.resolve() != source.resolve():
        shutil.copy2(source, dest)
    return dest
