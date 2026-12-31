"""What Curator knows about a library, and what a profile may add to it.

A profile holds what is special about one kind of data: a device's session folder, a file naming rule,
names for its event codes, a status it writes. Without any profile Curator still sorts and shows every
recording it can read; a profile only makes it say more.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Found:
    """One thing intake places: a recording with its companions, a session folder, or a loose file."""
    paths: list[Path]
    folder: bool                 # True: paths[0] is a folder that goes as a whole
    subject: str                 # "" when no subject could be told
    kind: str                    # the subfolder it goes to under the subject: eeg, files, ...
    source: str                  # what it is, for the preview: "BrainVision", "Olfactometer session", "File"
    how: str = ""                # how the subject was found, for the preview
    aliases: list[str] = field(default_factory=list)   # file stems that belong to the same subject

    @property
    def name(self) -> str:
        return self.paths[0].name


@dataclass
class Recording:
    path: Path                   # the file that names it (.vhdr, .edf, ...)
    format: str
    kind: str                    # its folder under the subject, "" when at the subject's top
    duration_s: float | None = None
    started: str = ""            # YYYY-MM-DD HH:MM:SS when known

    @property
    def label(self) -> str:
        return "{}/{}".format(self.kind, self.path.name) if self.kind else self.path.name


@dataclass
class Subject:
    code: str
    folder: Path
    recordings: list[Recording] = field(default_factory=list)
    files: list[Path] = field(default_factory=list)          # everything else under the folder
    name: str = ""                                           # from a device file, when one says
    recorded: str = ""
    status: str = ""                                         # what the data says; notes may override
    details: list[tuple[str, str]] = field(default_factory=list)   # (label, value) for the header
    profiles: dict[str, object] = field(default_factory=dict)      # profile key -> what it read

    @property
    def duration_s(self) -> float | None:
        known = [r.duration_s for r in self.recordings if r.duration_s]
        return max(known) if known else None


class Profile:
    """The hooks a profile may fill. Every one has a neutral default."""

    key = ""
    title = ""

    def claim_folder(self, folder: Path) -> Found | None:
        """A folder that is one unit for this profile (a device session), placed as a whole."""
        return None

    def name_rule(self, stem: str) -> tuple[str, str] | None:
        """(subject, kind) told by a file's stem, when this profile's naming says it."""
        return None

    def describe(self, subject: Subject) -> None:
        """Read what this profile knows about an organised subject folder into `subject`."""

    def event_label(self, subject: Subject, label: str) -> str:
        """A readable name for an event code, e.g. "S  1" -> "S1 Rose"; the code itself when unknown."""
        return label

    def main_recording(self, subject: Subject) -> Recording | None:
        """The recording to show and export first, when this profile prefers one."""
        return None
