"""The olfactometer's session folders (oturum.json, olaylar.csv, akis.csv, klinik_rapor.txt) and its file names.

The device writes its files with Turkish names and keys; they are read as they are. What Curator shows
about them is in English.

Naming the device uses beside a BrainVision recording "<code>":
    <code>_olfakto.vhdr           the same recording with the odour markers written in
    <code>_olfakto_olaylar.csv    EEG sample of each trial
    <code>_tetiktesti.vhdr        the trigger test before the session
"""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .base import Found, Profile, Subject

SESSION_DIR_RE = re.compile(r"^\d{8}_\d{6}_(.+)$")
UNNAMED = "isimsiz"
#: the Recorder's status polls, written about once a second into the report
_POLL_RE = re.compile(r"^\d{2}:\d{2}:\d{2}\s+(?:->\s*(?:State|GetAcquisitionState)|<-\s*\d+)\s*$")
SUFFIXES = (("_olfakto_olaylar", "eeg"), ("_tetiktesti", "trigger_test"), ("_olfakto", "eeg"))
KIND = "olfactometer"


@dataclass
class Session:
    folder: Path
    started: str = ""
    code: str = ""
    name: str = ""
    age: str = ""
    sex: str = ""
    protocol_name: str = ""
    odours: dict[str, str] = field(default_factory=dict)
    protocol: dict = field(default_factory=dict)
    report: str = ""
    report_status: str = ""
    events_csv: Path | None = None
    flow_csv: Path | None = None


def is_session(folder: Path) -> bool:
    folder = Path(folder)
    return folder.is_dir() and ((folder / "oturum.json").is_file()
                                or ((folder / "olaylar.csv").is_file() and (folder / "akis.csv").is_file()))


def _meta(folder: Path) -> dict:
    try:
        return json.loads((folder / "oturum.json").read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return {}


def session_code(folder: Path) -> tuple[str, str, list[str]]:
    """(subject code, how it was found, the EEG file stems the session names)."""
    meta = _meta(folder)
    participant = meta.get("katilimci") or {}
    code = str(participant.get("kod") or "").strip()
    how = "session file"
    stems = []
    eeg_file = str((meta.get("klinik") or {}).get("eeg_dosyasi") or "").strip()
    if eeg_file:
        stem = Path(re.split(r"[\\/]", eeg_file)[-1]).stem
        if stem:
            stems.append(stem)
    if not code or code.lower() == UNNAMED:
        code, how = "", ""
        match = SESSION_DIR_RE.match(folder.name)
        if match and match.group(1).lower() != UNNAMED:
            code, how = match.group(1).strip(), "session folder name"
    if not code and stems:
        code, how = stems[0], "EEG file named in the session"
    return code, how, stems


def clean_report(text: str) -> str:
    """The clinical report without the Recorder's repeated status polls."""
    kept, hidden = [], 0
    for line in (text or "").splitlines():
        if _POLL_RE.match(line.strip()):
            hidden += 1
        else:
            kept.append(line)
    if hidden:
        kept += ["", "[{} repeated Recorder status lines hidden]".format(hidden)]
    return "\n".join(kept)


def report_status(first_lines: str) -> str:
    up = first_lines.upper()
    if "GEÇERLİ" in up or "GECERLI" in up:
        return "Valid"
    if "SORUNLU" in up:
        return "Sync issue"
    if "YARIDA" in up:
        return "Incomplete"
    return ""


def read_session(folder: Path) -> Session:
    folder = Path(folder)
    meta = _meta(folder)
    participant = meta.get("katilimci") or {}
    clinical = meta.get("klinik") or {}
    s = Session(folder=folder)
    s.started = str(meta.get("baslangic") or "").replace("T", " ")[:19]
    s.code = str(participant.get("kod") or "").strip()
    s.name = str(participant.get("ad_soyad") or "").strip()
    s.age = str(participant.get("yas") or "").strip()
    s.sex = str(participant.get("cinsiyet") or "").strip()
    s.protocol_name = str(clinical.get("protokol_adi") or "").strip()
    s.odours = {str(k): str(v) for k, v in (meta.get("koku_adlari") or {}).items()}
    s.protocol = dict(meta.get("protokol") or {})
    report = folder / "klinik_rapor.txt"
    if report.is_file():
        s.report = report.read_text(encoding="utf-8", errors="replace")
        s.report_status = report_status("\n".join(s.report.splitlines()[:3]))
    s.events_csv = folder / "olaylar.csv" if (folder / "olaylar.csv").is_file() else None
    s.flow_csv = folder / "akis.csv" if (folder / "akis.csv").is_file() else None
    return s


def read_flow(path: Path) -> tuple[list[float], list[float], list[float]]:
    """akis.csv as (time s, flow L/min, target L/min)."""
    t, flow, target = [], [], []
    if not path or not Path(path).is_file():
        return t, flow, target
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as f:
        for row in csv.DictReader(f):
            try:
                values = float(row["t_s"]), float(row["akis_l_dk"]), float(row["hedef_l_dk"])
            except (KeyError, ValueError, TypeError):
                continue
            t.append(values[0])
            flow.append(values[1])
            target.append(values[2])
    return t, flow, target


def odour_duration(session: Session) -> float:
    """How long an odour is given, from the protocol's first step (2 s when it does not say)."""
    for step in session.protocol.get("steps") or []:
        if isinstance(step, dict) and step.get("duration"):
            try:
                return float(step["duration"])
            except (TypeError, ValueError):
                pass
    return 2.0


class Olfactometer(Profile):
    key = "olfactometer"
    title = "Olfactometer session"

    def claim_folder(self, folder):
        if not is_session(folder):
            return None
        code, how, stems = session_code(folder)
        return Found([Path(folder)], True, code, KIND, self.title, how, stems)

    def name_rule(self, stem):
        low = stem.lower()
        for suffix, kind in SUFFIXES:
            if low.endswith(suffix) and len(stem) > len(suffix):
                return stem[: -len(suffix)], kind
        return None

    def sessions(self, subject: Subject) -> list[Session]:
        found = subject.profiles.get(self.key)
        return list(found) if found else []

    def describe(self, subject):
        sessions = []
        for folder in sorted(p for p in subject.folder.rglob("*") if p.is_dir()):
            if is_session(folder) and not any(folder.is_relative_to(s.folder) for s in sessions):
                sessions.append(read_session(folder))
        if (subject.folder / "oturum.json").is_file():
            sessions.append(read_session(subject.folder))
        if not sessions:
            return
        subject.profiles[self.key] = sessions
        last = sessions[-1]
        subject.name = subject.name or last.name
        subject.recorded = last.started or subject.recorded
        subject.status = last.report_status or subject.status
        for label, value in (("Protocol", last.protocol_name), ("Age", last.age), ("Sex", last.sex),
                             ("Sessions", str(len(sessions)) if len(sessions) > 1 else "")):
            if value:
                subject.details.append((label, value))
        session_files = {p for s in sessions for p in s.folder.iterdir() if p.is_file()}
        subject.files = [p for p in subject.files if p not in session_files]

    def event_label(self, subject, label):
        odours = {}
        for s in self.sessions(subject):
            odours.update(s.odours)
        return odour_label(label, odours)

    def main_recording(self, subject):
        if self.key not in subject.profiles:
            return None
        signals = [r for r in subject.recordings if r.kind != "trigger_test"
                   and not r.path.stem.lower().endswith("_tetiktesti")]
        for r in signals:
            if r.path.stem.lower().endswith("_olfakto"):
                return r
        return signals[0] if signals else None


def odour_label(label: str, odours: dict[str, str]) -> str:
    """"S  3" with odour 3 named Lemon becomes "S3 Lemon"; other labels stay as they are."""
    match = re.match(r"^S\s*(\d+)$", label.strip())
    if not match or not odours:
        return label
    name = odours.get(match.group(1), "").strip()
    return "S{} {}".format(match.group(1), name) if name else label
