"""The experiment a library expects, and a check of one recording against it that shows every step.

A design is written once per library (in curator.json): which event codes are the conditions and how many of
each, how long the baseline before the first stimulus is, and how far apart the stimuli are. It can be taken
from a device session (the olfactometer's protocol) or from a recording already known to be right.

The check never decides alone. It lists each thing it compared with what was expected, what was found and
why it differs, and every event with its time, its condition and the gap to the one before, so the reader
can see at a glance that the labels, the baseline and the timing are what the experiment meant.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

from . import library
from .profiles import Subject

OK, DIFFERS, INFO = "ok", "differs", "info"


def norm(label: str) -> str:
    """One spelling for a code: "S  1", "s1" and "S1" are the same."""
    return re.sub(r"\s+", "", str(label)).lower()


@dataclass
class Condition:
    code: str                  # the event code as the recording writes it, e.g. "S  1" or "S1"
    name: str = ""             # what it means, e.g. "Rose"
    count: int = 0             # how many the experiment gives; 0 when any number is fine


@dataclass
class Design:
    name: str = ""
    conditions: list[Condition] = field(default_factory=list)
    baseline_s: float = 0.0    # recording before the first stimulus; 0 when not checked
    interval_s: float = 0.0    # from one stimulus to the next; 0 when not checked
    tolerance_s: float = 1.0
    sequence: list[str] = field(default_factory=list)   # the codes in the order one round gives them; [] any order

    @property
    def empty(self) -> bool:
        return not self.conditions

    def to_dict(self) -> dict:
        return {"name": self.name, "baseline_s": self.baseline_s, "interval_s": self.interval_s,
                "tolerance_s": self.tolerance_s, "sequence": list(self.sequence),
                "conditions": [{"code": c.code, "name": c.name, "count": c.count} for c in self.conditions]}

    @classmethod
    def from_dict(cls, raw) -> "Design":
        if not isinstance(raw, dict):
            return cls()
        try:
            conditions = [Condition(str(c.get("code", "")), str(c.get("name", "")), int(c.get("count", 0) or 0))
                          for c in raw.get("conditions") or [] if str(c.get("code", "")).strip()]
            return cls(str(raw.get("name", "")), conditions, float(raw.get("baseline_s", 0) or 0),
                       float(raw.get("interval_s", 0) or 0), float(raw.get("tolerance_s", 1) or 1),
                       [str(c) for c in raw.get("sequence") or [] if str(c).strip()])
        except (TypeError, ValueError, AttributeError):
            return cls()

    def condition_of(self, label: str) -> Condition | None:
        key = norm(label)
        return next((c for c in self.conditions if norm(c.code) == key), None)

    def describe(self) -> str:
        parts = []
        for c in self.conditions:
            text = "{}{}".format(c.code.strip(), " " + c.name if c.name else "")
            parts.append("{} × {}".format(c.count, text) if c.count else text)
        out = ", ".join(parts) or "no conditions"
        if self.baseline_s:
            out += "  ·  baseline {:g} s".format(self.baseline_s)
        if self.interval_s:
            out += "  ·  every {:g} s".format(self.interval_s)
        if self.sequence:
            out += "  ·  order {}".format(", ".join(c.strip() for c in self.sequence))
        return out


def from_session(session) -> Design:
    """The olfactometer's protocol as a design: each step an odour, given once per loop."""
    protocol = session.protocol or {}
    steps = [s for s in protocol.get("steps") or [] if isinstance(s, dict)]
    loops = int(protocol.get("loops", 1) or 1)
    counts = {}
    for step in steps:
        code = str(step.get("scent", "")).strip()
        if code:
            counts[code] = counts.get(code, 0) + loops
    conditions = [Condition("S{}".format(code), session.odours.get(code, ""), n) for code, n in counts.items()]
    interval = 0.0
    if steps:
        first = steps[0]
        try:
            interval = float(first.get("duration", 0) or 0) + float(first.get("rest", 0) or 0)
        except (TypeError, ValueError):
            interval = 0.0
        if any(float(s.get("duration", 0) or 0) + float(s.get("rest", 0) or 0) != interval for s in steps):
            interval = 0.0           # steps of different lengths: no one interval to check
    scents = [str(step.get("scent", "")).strip() for step in steps]
    sequence = ["S{}".format(scent) for scent in scents if scent]
    return Design(session.protocol_name or "Olfactometer protocol", conditions,
                  float(protocol.get("start_delay", 0) or 0), interval, sequence=sequence)


def from_recording(signal, subject: Subject | None = None) -> Design:
    """A recording known to be right, as a design: its stimulus codes and counts, its baseline, its spacing.
    Comments (free text markers) are not taken as conditions."""
    counts: dict[str, int] = {}
    for event in signal.events:
        if not event.comment:
            counts[event.label] = counts.get(event.label, 0) + 1
    conditions = []
    for code, n in counts.items():
        named = library.event_label(subject, code) if subject else code
        conditions.append(Condition(code, named if named != code else "", n))
    times = sorted(e.t_s for e in signal.events if e.label in counts)
    gaps = [b - a for a, b in zip(times, times[1:])]
    interval = round(statistics.median(gaps), 2) if gaps else 0.0
    if gaps and max(gaps) - min(gaps) > 2.0:
        interval = 0.0
    order = [e.label for e in sorted(signal.events, key=lambda e: e.t_s) if e.label in counts]
    return Design("From {}".format(signal.path.name), conditions, round(times[0], 1) if times else 0.0, interval,
                  sequence=_period(order))


def _period(order: list[str]) -> list[str]:
    """The shortest round the order repeats (at least twice), or [] when it does not repeat."""
    for size in range(1, len(order) // 2 + 1):
        if all(norm(order[i]) == norm(order[i % size]) for i in range(len(order))) and size < len(order):
            return order[:size] if size > 1 else []
    return []


@dataclass
class Line:
    check: str
    expected: str
    found: str
    state: str
    why: str = ""


@dataclass
class Row:
    number: int
    t_s: float
    code: str
    meaning: str
    condition: str          # the condition's code, "" when the event is no condition
    gap_s: float | None
    state: str
    why: str = ""


@dataclass
class Report:
    lines: list[Line] = field(default_factory=list)
    rows: list[Row] = field(default_factory=list)

    @property
    def differences(self) -> int:
        return sum(1 for line in self.lines if line.state == DIFFERS)

    @property
    def flagged_times(self) -> list[float]:
        return [r.t_s for r in self.rows if r.state == DIFFERS]

    def verdict(self) -> str:
        if not self.lines:
            return "No design to check against"
        n = self.differences
        return "Matches the design" if n == 0 else "{} difference{} from the design".format(n, "" if n == 1 else "s")


def check(design: Design, signal, subject: Subject | None = None) -> Report:
    report = Report()
    if design.empty:
        return report
    tol = max(design.tolerance_s, 0.0)
    stimuli = [e for e in sorted(signal.events, key=lambda e: e.t_s) if design.condition_of(e.label)]
    others = [e for e in signal.events if not design.condition_of(e.label)]

    for c in design.conditions:
        found = sum(1 for e in stimuli if norm(e.label) == norm(c.code))
        label = "{}{}".format(c.code.strip(), " " + c.name if c.name else "")
        if c.count:
            state = OK if found == c.count else DIFFERS
            why = "" if state == OK else "{} {}".format(abs(found - c.count),
                                                         "missing" if found < c.count else "more than planned")
            report.lines.append(Line("Count of {}".format(label), str(c.count), str(found), state, why))
        else:
            report.lines.append(Line("Count of {}".format(label), "any", str(found), OK if found else DIFFERS,
                                     "" if found else "none in the recording"))
    planned = sum(c.count for c in design.conditions)
    if planned:
        report.lines.append(Line("All stimuli", str(planned), str(len(stimuli)),
                                 OK if len(stimuli) == planned else DIFFERS))

    if design.baseline_s:
        if stimuli:
            first = stimuli[0].t_s
            state = OK if first >= design.baseline_s - tol else DIFFERS
            why = "" if state == OK else "the first stimulus comes {:.1f} s early".format(design.baseline_s - first)
            report.lines.append(Line("Baseline before the first stimulus", "{:g} s".format(design.baseline_s),
                                     "{:.1f} s".format(first), state, why))
        else:
            report.lines.append(Line("Baseline before the first stimulus", "{:g} s".format(design.baseline_s),
                                     "no stimulus", DIFFERS))

    gaps = []
    previous = None
    position = 0                 # the stimulus' place in the run, for the order
    for i, event in enumerate(sorted(signal.events, key=lambda e: e.t_s), 1):
        condition = design.condition_of(event.label)
        meaning = library.event_label(subject, event.label) if subject else event.label
        if condition is None:
            report.rows.append(Row(i, event.t_s, event.label, meaning, "", None, INFO, "not a condition"))
            continue
        gap = event.t_s - previous if previous is not None else None
        previous = event.t_s
        state, why = OK, ""
        if gap is not None:
            gaps.append(gap)
            if design.interval_s and abs(gap - design.interval_s) > tol:
                state = DIFFERS
                why = "{:.2f} s after the previous stimulus, {:g} s planned".format(gap, design.interval_s)
        elif design.baseline_s and event.t_s < design.baseline_s - tol:
            state, why = DIFFERS, "inside the baseline"
        if design.sequence:
            wanted = design.sequence[position % len(design.sequence)]
            if norm(wanted) != norm(event.label):
                expected = design.condition_of(wanted)
                state = DIFFERS
                why = "; ".join(x for x in (why, "{}{} expected here by the order".format(
                    wanted.strip(), " " + expected.name if expected and expected.name else "")) if x)
        position += 1
        report.rows.append(Row(i, event.t_s, event.label, meaning, condition.code, gap, state, why))

    if design.interval_s and gaps:
        off = sum(1 for g in gaps if abs(g - design.interval_s) > tol)
        report.lines.append(Line("Time between stimuli", "{:g} s ± {:g}".format(design.interval_s, tol),
                                 "{:.2f} s typical ({:.2f} to {:.2f})".format(statistics.median(gaps), min(gaps),
                                                                             max(gaps)),
                                 OK if off == 0 else DIFFERS,
                                 "" if off == 0 else "{} gap{} outside".format(off, "" if off == 1 else "s")))
    if design.sequence and stimuli:
        wrong = sum(1 for r in report.rows if "by the order" in r.why)
        report.lines.append(Line("Order of stimuli", ", ".join(c.strip() for c in design.sequence) + " repeated",
                                 "all in order" if not wrong else "{} out of order".format(wrong),
                                 OK if not wrong else DIFFERS,
                                 "" if not wrong else "see the events marked below"))
    if stimuli:
        after = signal.duration_s - stimuli[-1].t_s
        report.lines.append(Line("Recording after the last stimulus", "", "{:.1f} s".format(after),
                                 INFO if after >= max(design.interval_s, 1.0) else DIFFERS,
                                 "" if after >= max(design.interval_s, 1.0) else "the recording may end too soon"))
    if others:
        kinds: dict[str, int] = {}
        for e in others:
            kinds[e.label] = kinds.get(e.label, 0) + 1
        report.lines.append(Line("Other events", "", ", ".join("{} × {}".format(n, k) for k, n in kinds.items()),
                                 INFO, "listed, not checked"))
    return report
