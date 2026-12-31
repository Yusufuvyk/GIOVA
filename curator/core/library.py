"""A library: one folder per subject, each holding its recordings, a profile's folders and other files.

The library's own settings (the note fields, quick tags and statuses its team uses) are in curator.json at
its top, so everyone opening the same library sees the same form.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from . import readers
from .profiles import PROFILES, Recording, Subject

CONFIG = "curator.json"
NOTES = "curator_notes.json"
#: Olfakto İnceleyici's notes, read when a subject has no Curator notes yet.
LEGACY_NOTES = "notlar.json"
NOTES_FILES = {NOTES, LEGACY_NOTES}
#: Subfolders that mark a folder as a subject's (Curator's own and Olfakto İnceleyici's).
KINDS = {"eeg", "files", "olfactometer", "trigger_test", "olfakto", "tetik_testi", "testler"}

#: When a field is filled: the tests and scores taken before the session, after it, or anything else.
WHEN = (("before", "Before the session"), ("after", "After the session"), ("other", "Other"))

DEFAULT_CONFIG = {
    "fields": [],                # [{"name", "when", "hint"}]; a plain string is a field under "other"
    "design": {},                # the experiment the library expects (design.py)
    "tags": ["Artifact", "Movement", "High noise", "Check again", "Important"],
    "statuses": ["Valid", "Check again", "Incomplete", "Exclude"],
}


def natural(text: str):
    """Sort key: "2" before "10", letters without case."""
    return [(0, int(part), "") if part.isdigit() else (1, 0, part.lower()) for part in re.split(r"(\d+)", text)]


def is_subject_dir(folder: Path) -> bool:
    folder = Path(folder)
    if not folder.is_dir() or folder.name.startswith(("_", ".")):
        return False
    try:
        return any((p.is_dir() and p.name.lower() in KINDS) or p.name in NOTES_FILES for p in folder.iterdir())
    except OSError:
        return False


def field_entry(raw) -> dict | None:
    """A field definition as {"name", "when", "hint"}; None when it has no name."""
    if isinstance(raw, dict):
        name = str(raw.get("name", "")).strip()
        when = str(raw.get("when", "other"))
        hint = str(raw.get("hint", "")).strip()
    else:
        name, when, hint = str(raw).strip(), "other", ""
    if not name:
        return None
    return {"name": name, "when": when if when in dict(WHEN) else "other", "hint": hint}


def load_config(root: Path) -> dict:
    config = {key: (dict(value) if isinstance(value, dict) else list(value)) for key, value in DEFAULT_CONFIG.items()}
    try:
        stored = json.loads((Path(root) / CONFIG).read_text(encoding="utf-8"))
        for key in ("tags", "statuses"):
            if isinstance(stored.get(key), list):
                config[key] = [str(v) for v in stored[key] if str(v).strip()]
        if isinstance(stored.get("fields"), list):
            config["fields"] = [f for f in (field_entry(v) for v in stored["fields"]) if f]
        if isinstance(stored.get("design"), dict):
            config["design"] = stored["design"]
    except (OSError, ValueError, AttributeError):
        pass
    config["fields"] = [f for f in (field_entry(v) for v in config["fields"]) if f]
    return config


def save_config(root: Path, config: dict) -> None:
    payload = {key: config.get(key, DEFAULT_CONFIG[key]) for key in DEFAULT_CONFIG}
    payload["fields"] = [f for f in (field_entry(v) for v in payload["fields"]) if f]
    payload["created_by"] = "GIOVA Curator"
    (Path(root) / CONFIG).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def ensure_config(root: Path) -> None:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    if not (root / CONFIG).is_file():
        save_config(root, DEFAULT_CONFIG)


def _stamp(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S") if value else ""


def load_subject(folder: Path) -> Subject | None:
    """A subject folder read: its recordings, its other files, what each profile knows."""
    folder = Path(folder)
    if not folder.is_dir():
        return None
    subject = Subject(code=folder.name, folder=folder)
    companions = set()
    paths = sorted((p for p in folder.rglob("*") if p.is_file()), key=lambda p: natural(str(p)))
    for path in paths:
        fmt = readers.format_of(path)
        if fmt is None:
            continue
        rel = path.parent.relative_to(folder).as_posix()
        duration, started = readers.quick_info(path)
        subject.recordings.append(Recording(path, fmt, "" if rel == "." else rel, duration, _stamp(started)))
        companions.update(readers.companions(path))
    subject.files = [p for p in paths if p not in companions and p.name not in NOTES_FILES
                     and not p.name.startswith(".")]
    for profile in PROFILES:
        profile.describe(subject)
    if not subject.recorded:
        subject.recorded = next((r.started for r in subject.recordings if r.started), "")
    if not subject.status:
        subject.status = "Ready" if subject.recordings else "No recording"
    if not subject.recordings and not subject.files and not subject.profiles:
        return None
    return subject


def scan_library(root: Path) -> list[Subject]:
    """Every subject under `root`, in natural order. A root that is itself one subject's folder gives one."""
    root = Path(root)
    if not root.is_dir():
        return []
    subjects = []
    for child in sorted(root.iterdir(), key=lambda p: natural(p.name)):
        if child.is_dir() and not child.name.startswith(("_", ".")):
            try:
                subject = load_subject(child)
            except OSError:
                continue
            if subject is not None:
                subjects.append(subject)
    if not subjects and not (root / CONFIG).is_file():
        single = load_subject(root)
        if single is not None:
            subjects.append(single)
    return subjects


def unsorted_count(root: Path) -> int:
    folder = Path(root) / "_unsorted"
    return sum(1 for _ in folder.iterdir()) if folder.is_dir() else 0


def main_recording(subject: Subject) -> Recording | None:
    for profile in PROFILES:
        found = profile.main_recording(subject)
        if found is not None:
            return found
    return subject.recordings[0] if subject.recordings else None


def event_label(subject: Subject, label: str) -> str:
    for profile in PROFILES:
        named = profile.event_label(subject, label)
        if named != label:
            return named
    return label
