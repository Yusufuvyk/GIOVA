"""Mixed folders, loose files and ZIP archives (nested ones too) sorted into one folder per subject.

Two steps, so nothing moves before it is seen:

    plan = scan(sources, library, rule)    # what goes where; the subject of each row may be changed
    report = apply(plan, move=False)       # copies (or moves) them; plan.close() when done

The library it fills:

    <library>/
        02/
            eeg/            02.vhdr, 02.vmrk, 02.eeg, ...    (a recording keeps its companions beside it)
            olfactometer/   20261214_142226_02/...           (a profile's folder goes whole)
            files/          anything else named after the subject
        _unsorted/          what no subject could be told for

Nothing is overwritten: a file already there with the same size is skipped, a different one gets "_2".
ZIP archives are only read, never changed or deleted, even when moving.
"""

from __future__ import annotations

import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import library, readers
from .profiles import PROFILES, Found

UNSORTED = "_unsorted"
FILES = "files"
EEG = "eeg"
BIDS_RE = re.compile(r"(?:^|[_/\\])sub-([A-Za-z0-9]+)")
RETRY_RE = re.compile(r"^(.+)_(\d+)$")
SKIP_NAMES = {"thumbs.db", "desktop.ini", ".ds_store", library.CONFIG}
SKIP_DIRS = {"__macosx", ".git", "$recycle.bin"}
MAX_ZIP_DEPTH = 4

#: How a subject code is told from a file when nothing more certain says it.
BY_NAME, BY_FOLDER, BY_PATTERN = "name", "folder", "pattern"


@dataclass
class Rule:
    mode: str = BY_NAME
    pattern: str = ""        # a regular expression; its first group (or the whole match) is the code

    def compiled(self):
        if self.mode != BY_PATTERN or not self.pattern:
            return None
        return re.compile(self.pattern, re.IGNORECASE)


def canonical(code: str) -> str:
    """One key for one subject: "007", "07" and "7" are the same; letters ignore case."""
    code = code.strip()
    return str(int(code)) if code.isdigit() else code.lower()


def safe_name(code: str) -> str:
    return re.sub(r'[<>:"/\\|?*]+', "_", code.strip()).strip(". ")


def first_token(stem: str) -> str:
    return re.split(r"[_\-\s.]+", stem.strip())[0] if stem.strip() else ""


@dataclass
class Row:
    item: Found
    temporary: bool          # came out of a ZIP
    base: Path               # the source root it was found under, for the folder rule
    state: str = ""          # new / already there / renamed, filled by the preview


@dataclass
class Plan:
    library: Path
    rows: list[Row] = field(default_factory=list)
    zips: int = 0
    errors: list[str] = field(default_factory=list)
    folders: dict[str, str] = field(default_factory=dict)       # canonical code -> folder name
    _tmp: tempfile.TemporaryDirectory | None = None

    def folder_for(self, code: str) -> str:
        if not code.strip():
            return UNSORTED
        key = canonical(code)
        if key not in self.folders:
            self.folders[key] = safe_name(code) or UNSORTED
        return self.folders[key]

    def destination(self, row: Row) -> Path:
        folder = self.folder_for(row.item.subject)
        if folder == UNSORTED:
            return self.library / UNSORTED / row.item.name
        return self.library / folder / row.item.kind / row.item.name

    def subjects(self) -> list[str]:
        return sorted({self.folder_for(r.item.subject) for r in self.rows} - {UNSORTED}, key=library.natural)

    def unsorted(self) -> int:
        return sum(1 for r in self.rows if not r.item.subject.strip())

    def close(self):
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


@dataclass
class Report:
    library: Path
    copied: int = 0
    moved: int = 0
    skipped: int = 0
    subjects: set[str] = field(default_factory=set)
    errors: list[str] = field(default_factory=list)

    def summary(self) -> str:
        done = self.copied + self.moved
        parts = ["{} item{} placed".format(done, "" if done == 1 else "s"),
                 "{} subject{}".format(len(self.subjects), "" if len(self.subjects) == 1 else "s")]
        if self.skipped:
            parts.append("{} already there".format(self.skipped))
        if self.errors:
            parts.append("{} not placed".format(len(self.errors)))
        return ", ".join(parts)


# ----------------------------------------------------------------------
# scanning
# ----------------------------------------------------------------------


def _zip_name(member: zipfile.ZipInfo) -> str:
    """The member's name as it was meant: archives made on Windows often store cp437 bytes."""
    name = member.filename
    if member.flag_bits & 0x800:
        return name
    try:
        raw = name.encode("cp437")
    except UnicodeEncodeError:
        return name
    for enc in ("utf-8", "cp1254", "cp857"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return name


def extract_zip(zip_path: Path, into: Path, depth: int = 0) -> tuple[Path, int]:
    """Unpack a ZIP (and the ZIPs inside it) under `into`, refusing paths that leave it. (folder, count)."""
    target = into / "zip_{}".format(zip_path.stem)
    n = 2
    while target.exists():
        target = into / "zip_{}_{}".format(zip_path.stem, n)
        n += 1
    target.mkdir(parents=True)
    root = target.resolve()
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            rel = _zip_name(member).replace("\\", "/")
            if not rel or rel.startswith("/") or ".." in Path(rel).parts:
                continue
            dest = (target / rel).resolve()
            if not dest.is_relative_to(root):
                continue
            if member.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
    count = 1
    if depth < MAX_ZIP_DEPTH:
        for nested in sorted(target.rglob("*.zip")):
            try:
                _, more = extract_zip(nested, nested.parent, depth + 1)
                count += more
            except (zipfile.BadZipFile, OSError):
                continue
            nested.unlink(missing_ok=True)
    return target, count


def _skip(path: Path) -> bool:
    name = path.name.lower()
    return name.startswith((".", "~$")) or name in SKIP_NAMES or name in library.NOTES_FILES


def _subject_of(path: Path, base: Path, rule: Rule) -> tuple[str, str, str]:
    """(subject, kind, how) for a file, from the most certain source there is."""
    stem = path.name.split(".")[0] if path.suffix.lower() == ".gz" else path.stem
    kind, profile_code = "", ""
    for profile in PROFILES:
        told = profile.name_rule(stem)
        if told:
            profile_code, kind = told
            break
    pattern = rule.compiled()
    if pattern is not None:
        match = pattern.search(path.name)
        if match:
            return (match.group(1) if match.groups() else match.group(0)), kind, "pattern"
        return "", kind, ""
    rel = path.relative_to(base).as_posix() if path.is_relative_to(base) else path.name
    match = BIDS_RE.search(rel)
    if match:
        return match.group(1), kind, "BIDS name"
    if profile_code:
        return profile_code, kind, "file name"
    if rule.mode == BY_FOLDER and path.parent != base and path.parent.is_relative_to(base):
        return path.parent.name, kind, "folder name"
    return first_token(stem), kind, "file name"


def scan(sources: list[Path], target: Path, rule: Rule | None = None,
         log: Callable[[str], None] | None = None) -> Plan:
    """What every source holds and where it would go. Nothing is copied yet."""
    rule = rule or Rule()
    log = log or (lambda _m: None)
    target = Path(target).resolve()
    plan = Plan(library=target)
    plan._tmp = tempfile.TemporaryDirectory(prefix="curator_")
    tmp = Path(plan._tmp.name)
    for child in sorted(target.iterdir()) if target.is_dir() else ():
        if child.is_dir() and library.is_subject_dir(child):
            plan.folders[canonical(child.name)] = child.name
    loose: list[Row] = []

    def walk(folder: Path, base: Path, temporary: bool):
        is_library = folder == target
        try:
            entries = sorted(folder.iterdir(), key=lambda p: library.natural(p.name))
        except OSError as exc:
            plan.errors.append("{}: {}".format(folder, exc))
            return
        files, taken = [], set()
        for entry in entries:
            if entry.is_dir():
                if entry.name.lower() in SKIP_DIRS or entry.name.startswith("."):
                    continue
                if entry.resolve() == target and not is_library:
                    continue
                if is_library and (entry.name == UNSORTED or library.is_subject_dir(entry)):
                    continue
                claimed = None
                for profile in PROFILES:
                    claimed = profile.claim_folder(entry)
                    if claimed:
                        break
                if claimed:
                    plan.rows.append(Row(claimed, temporary, base))
                else:
                    walk(entry, base, temporary)
            elif entry.is_file() and not _skip(entry):
                files.append(entry)
        for path in files:
            if path.suffix.lower() == ".zip":
                log("Opening {}".format(path.name))
                try:
                    unpacked, count = extract_zip(path, tmp)
                    plan.zips += count
                    walk(unpacked, unpacked, True)
                except (zipfile.BadZipFile, OSError) as exc:
                    plan.errors.append("{}: not a readable ZIP ({})".format(path.name, exc))
                taken.add(path)
        for path in files:
            if path in taken or readers.format_of(path) is None:
                continue
            group = [p for p in readers.companions(path) if p.parent == path.parent]
            taken.update(group)
            subject, kind, how = _subject_of(path, base, rule)
            plan.rows.append(Row(Found(group, False, subject, kind or EEG, readers.format_of(path), how),
                                 temporary, base))
        for path in files:
            if path not in taken:
                subject, kind, how = _subject_of(path, base, rule)
                loose.append(Row(Found([path], False, subject, kind or FILES, "File", how), temporary, base))

    for source in sources:
        source = Path(source).resolve()
        if not source.exists():
            plan.errors.append("Not found: {}".format(source))
        elif source.is_dir():
            claimed = next((c for c in (p.claim_folder(source) for p in PROFILES) if c), None)
            if claimed:
                plan.rows.append(Row(claimed, False, source.parent))
            else:
                walk(source, source, False)
        elif source.suffix.lower() == ".zip":
            try:
                unpacked, count = extract_zip(source, tmp)
                plan.zips += count
                walk(unpacked, unpacked, True)
            except (zipfile.BadZipFile, OSError) as exc:
                plan.errors.append("{}: not a readable ZIP ({})".format(source.name, exc))
        elif not _skip(source):
            fmt = readers.format_of(source)
            subject, kind, how = _subject_of(source, source.parent, rule)
            if fmt:
                plan.rows.append(Row(Found(readers.companions(source), False, subject, kind or EEG, fmt, how),
                                     False, source.parent))
            else:
                loose.append(Row(Found([source], False, subject, kind or FILES, "File", how), False, source.parent))

    _settle_subjects(plan, loose)
    preview(plan)
    return plan


def _settle_subjects(plan: Plan, loose: list[Row]):
    """Recordings and sessions decide which subjects exist; loose files join one or go to _unsorted."""
    aliases = {}
    for row in plan.rows:
        for stem in row.item.aliases:
            if row.item.subject:
                aliases[canonical(stem)] = row.item.subject
    for row in plan.rows:
        key = canonical(row.item.subject) if row.item.subject else ""
        if key in aliases and row.item.how != "pattern":
            row.item.subject = aliases[key]
    known = {canonical(r.item.subject) for r in plan.rows if r.item.subject} | set(plan.folders)
    for row in plan.rows:                                     # "02_2" joins "02" when "02" exists
        match = RETRY_RE.match(row.item.subject)
        if match and canonical(match.group(1)) in known and canonical(row.item.subject) not in plan.folders:
            row.item.subject = match.group(1)
    # the shorter spelling of a number names the folder ("02" rather than "002"), unless one exists
    for row in plan.rows:
        code = row.item.subject
        key = canonical(code) if code else ""
        if code and key not in plan.folders:
            plan.folder_for(code)
        elif code and code.isdigit() and plan.folders[key].isdigit() and len(code) < len(plan.folders[key]) \
                and not (plan.library / plan.folders[key]).exists():
            plan.folders[key] = safe_name(code)
    for row in loose:
        if row.item.subject and canonical(row.item.subject) not in known and row.item.how != "pattern":
            row.item.subject, row.item.how = "", ""
        plan.rows.append(row)


def preview(plan: Plan):
    """Fill each row's state: what would happen to it now."""
    for row in plan.rows:
        dest = plan.destination(row)
        if not dest.exists():
            row.state = "new"
        elif row.item.folder:
            row.state = "adds to existing"
        elif dest.is_file() and dest.stat().st_size == row.item.paths[0].stat().st_size:
            row.state = "already there"
        else:
            row.state = "renamed"


# ----------------------------------------------------------------------
# applying
# ----------------------------------------------------------------------


def _free(dest: Path) -> Path:
    stem, suffix, n = dest.stem, dest.suffix, 2
    while dest.exists():
        dest = dest.with_name("{}_{}{}".format(stem, n, suffix))
        n += 1
    return dest


def _place_file(src: Path, dest: Path, move: bool) -> str:
    """"copied", "moved" or "skipped". Never overwrites."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if src.resolve() == dest.resolve() or src.stat().st_size == dest.stat().st_size:
            if move and src.resolve() != dest.resolve():
                src.unlink(missing_ok=True)
            return "skipped"
        dest = _free(dest)
    if move:
        shutil.move(str(src), str(dest))
        return "moved"
    shutil.copy2(str(src), str(dest))
    return "copied"


def _place_folder(src: Path, dest: Path, move: bool) -> str:
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        if move:
            shutil.move(str(src), str(dest))
            return "moved"
        shutil.copytree(str(src), str(dest))
        return "copied"
    if src.resolve() == dest.resolve():
        return "skipped"
    done = {_place_file(p, dest / p.relative_to(src), move) for p in sorted(src.rglob("*")) if p.is_file()}
    if move:
        shutil.rmtree(src, ignore_errors=True)
    return ("moved" if move else "copied") if done - {"skipped"} else "skipped"


def apply(plan: Plan, move: bool = False, log: Callable[[str], None] | None = None,
          progress: Callable[[int, int], None] | None = None) -> Report:
    """Place every row. Rows from ZIPs are always copied; the archives stay as they were."""
    log = log or (lambda _m: None)
    report = Report(library=plan.library)
    library.ensure_config(plan.library)
    total = len(plan.rows)
    for i, row in enumerate(plan.rows):
        if progress:
            progress(i, total)
        dest = plan.destination(row)
        really_move = move and not row.temporary
        try:
            if row.item.folder:
                action = _place_folder(row.item.paths[0], dest, really_move)
            else:
                actions = {_place_file(p, dest.parent / p.name, really_move) for p in row.item.paths}
                action = "skipped" if actions == {"skipped"} else ("moved" if really_move else "copied")
        except OSError as exc:
            report.errors.append("{}: {}".format(row.item.name, exc))
            continue
        if action == "skipped":
            report.skipped += 1
        else:
            setattr(report, action, getattr(report, action) + 1)
            log("{} {} to {}".format(action.capitalize(), row.item.name, dest.parent.relative_to(plan.library)))
        folder = plan.folder_for(row.item.subject)
        if folder != UNSORTED:
            report.subjects.add(folder)
    if progress:
        progress(total, total)
    return report
