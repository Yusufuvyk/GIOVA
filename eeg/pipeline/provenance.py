"""What the program did on its own in a run, said plainly: how each file was read, which trials were used, and
which were left out and why.

A result is only as trustworthy as what went into it, and much of that is decided without the user typing it:
a layout that joined some runs and left others out, channels dropped as not EEG, spans the file marks as bad,
trials past the recording's end, a motion threshold. Each reader writes its own notes on the Recording
(`Recording.reading`) and each trial cutter its reasons (`Epochs.rejected`); this gathers them per block, for the
report of one pipeline and for a comparison over many recordings.

No Qt.
"""
from pathlib import Path
import re

import numpy as np

from .graph import block

#: Blocks that leave trials out, each with its own reasons (Select trials adds to what came in).
CUTTERS = ("epochs", "select_trials", "clean_trials", "rebuild_channels")


#: Blocks that change the signal to clean it: what each did to it is said (`change`). Not the filters: slow drifts
#: are far larger than the EEG, so a high-pass changes "100%" of any recording, which says nothing.
CLEANERS = ("line_noise", "bad_channels", "reference", "eye_correction", "wavelet_ica", "ica",
            "clean_trials", "trial_reference", "wavelet_denoise")
#: Samples per channel the change is measured on: enough for a percentage, quick on an hour of recording
MEASURED = 200_000


def _counts(labels):
    tally = {}
    for label in labels:
        tally[label] = tally.get(label, 0) + 1
    return ", ".join("{} {}".format(n, label) for label, n in tally.items())


def _reasons(rejected):
    """'Marked BAD_artifacts in the file x15, Outside recording x1': the reasons, most common first; how far each
    trial was out (its z) is said beside the trial, not here."""
    tally = {}
    for _, _, reason in rejected:
        reason = re.sub(r" \(z -?[\d.]+\)", "", reason)
        tally[reason] = tally.get(reason, 0) + 1
    return ", ".join("{} x{}".format(reason, n) for reason, n in sorted(tally.items(), key=lambda kv: -kv[1]))


def summary(graph, outputs):
    """[(heading, [lines], [(trial, condition, reason)])] for a run's `outputs` ({node: {port: value}}): each
    Recording block with its reading notes, each block that cleaned by rule with what it decided, each block that
    cuts or selects trials with the trials it used and the ones it left out (its own, not those left out before it)."""
    from ..core.sources import Recording
    from .data import Epochs
    out = []
    for node_id in graph.order():
        values = outputs.get(node_id) or {}
        node = graph.nodes[node_id]
        title = node.label or block(node.type).title
        for value in values.values():
            if node.type == "load" and isinstance(value, Recording):
                name = Path(value.path).name if value.path else "recording"
                out.append(("{} · {}".format(title, name), list(getattr(value, "reading", [])) or
                            ["Read as it is: nothing was left out or changed."], []))
            if isinstance(value, Recording) and node.type != "load":
                # what this block decided by rule: the notes it added to those that came in
                feed = graph.feeds(node_id).get("raw")
                given = (outputs.get(feed.source) or {}).get(feed.output) if feed is not None else None
                own = list(value.cleaning[len(getattr(given, "cleaning", [])):])
                if own:
                    out.append((title, own, []))
            if node.type in CUTTERS and isinstance(value, Epochs):
                before = 0
                feed = graph.feeds(node_id).get("epochs")
                if node.type != "epochs" and feed is not None:
                    given = (outputs.get(feed.source) or {}).get(feed.output)
                    before = len(getattr(given, "rejected", []) or [])
                own = list(value.rejected[before:])
                lines = ["{} trials used: {}.".format(len(value.labels), _counts(value.labels) or "none")]
                if own:
                    lines.append("{} left out: {}.".format(len(own), _reasons(own)))
                else:
                    lines.append("None left out here.")
                flagged = sum(1 for entry in (value.meta or []) if entry.get("flags"))
                if flagged:
                    lines.append("{} trials marked for review (flat channel or unusually large swing) and "
                                 "kept.".format(flagged))
                if node.type == "clean_trials" and value.repaired_line():
                    often = {}
                    for name in (n for i in value.ids for n in value.repaired.get(i, ())):
                        often[name] = often.get(name, 0) + 1
                    lines.append("{}. Trials each was rebuilt in: {}.".format(value.repaired_line(), ", ".join(
                        "{} {}".format(name, n) for name, n in sorted(often.items(), key=lambda kv: -kv[1]))))
                if getattr(value, "rebuilt", None):
                    lines.append("Rebuilt in every trial: {}.".format(", ".join(value.rebuilt)))
                if getattr(value, "unmeasured", None):
                    lines.append("Not measured during these trials (switched off or flat), left out of regions: "
                                 "{}.".format(", ".join(value.unmeasured)))
                out.append((title, lines, [(str(i), str(c), str(r)) for i, c, r in own]))
    return out


def _given(graph, outputs, node_id):
    """(what came into a cleaning block, what left it), recordings or trials; (None, None) when either is gone."""
    from ..core.sources import Recording
    from .data import Epochs
    for port in ("raw", "epochs"):
        feed = graph.feeds(node_id).get(port)
        if feed is not None:
            before = (outputs.get(feed.source) or {}).get(feed.output)
            after = next((v for v in (outputs.get(node_id) or {}).values() if isinstance(v, (Recording, Epochs))), None)
            if type(before) is type(after) and before is not None:
                return before, after
    return None, None


def change(graph, outputs, node_id):
    """{channel: rms of what the block changed, as a share of the channel's own rms} for a cleaning block that ran,
    over the channels and trials that came through it; {} when there is nothing to compare."""
    from .data import Epochs
    if graph.nodes[node_id].type not in CLEANERS:
        return {}
    before, after = _given(graph, outputs, node_id)
    if before is None or before.fs != after.fs or before.data.shape[-1] != after.data.shape[-1]:
        return {}
    trials = isinstance(before, Epochs)
    was, now = (before.names, after.names) if trials else (before.channel_names, after.channel_names)
    rows = slice(None)
    if trials:
        place = {i: k for k, i in enumerate(before.ids)}
        if not after.ids or any(i not in place for i in after.ids):
            return {}
        rows = [place[i] for i in after.ids]
    out = {}
    for k, name in enumerate(now):
        if name not in was:
            continue
        x = before.data[rows, was.index(name)] if trials else before.data[was.index(name)]
        y = after.data[:, k] if trials else after.data[k]
        step = max(x.size // MEASURED, 1)
        x, y = np.ravel(x)[::step], np.ravel(y)[::step]
        there = np.isfinite(x) & np.isfinite(y)
        if there.any():
            size = float(np.std(x[there]))
            if size < 1e-9 * float(np.abs(x[there]).max(initial=0.0)) or size < 1e-9:       # flat but for rounding
                size = 0.0
            moved = float(np.std(y[there] - x[there]))      # an offset taken off is not a change of the signal
            out[name] = moved / size if size > 0 else (float("inf") if moved > 1e-9 else 0.0)
    return out


def change_line(changed):
    """`change` in words: "changed by 12% (middle channel), most Fp1, 85%"."""
    if not changed:
        return ""
    share = lambda v: "wholly (it was flat)" if not np.isfinite(v) else "{:.0%}".format(v) if v >= 0.01 or v == 0 \
        else "under 1%"
    most = max(changed, key=changed.get)
    if changed[most] == 0:
        return "the signal is unchanged"
    return "changed by {} (middle channel), most {}, {}".format(share(float(np.median(list(changed.values())))), most,
                                                                share(changed[most]))


def before_after(graph, outputs):
    """[(what, in words)]: a recording before and after its cleaning, on one table: channels, components, trials,
    and how much each step changed the signal. [] when nothing cleaned it."""
    from ..core.sources import Recording
    from .data import Epochs, IcaResult
    steps = [n for n in graph.order() if graph.nodes[n].type in CLEANERS and outputs.get(n)]
    if not steps:
        return []
    out = []
    values = [v for n in graph.order() for v in (outputs.get(n) or {}).values()]
    recordings = [v for v in values if isinstance(v, Recording)]
    trials = [v for v in values if isinstance(v, Epochs)]
    if recordings:
        first = list(recordings[0].channel_names)
        last = list(trials[-1].names if trials else recordings[-1].channel_names)
        gone = [n for n in first if n not in last]
        rebuilt = list(trials[-1].rebuilt) if trials else []
        said = "{} read, {} at the end".format(len(first), len(last))
        out.append(("Channels", said + ("; not among them: " + ", ".join(gone) if gone else "")
                    + ("; left out and rebuilt: " + ", ".join(rebuilt) if rebuilt else "")))
    for v in values:
        if isinstance(v, IcaResult):
            out.append(("Independent components", "{} of {} removed".format(len(v.excluded), v.n_components)))
    if trials:
        out.append(("Trials", "{} used, {} left out".format(len(trials[-1].labels), len(trials[-1].rejected))))
    for node_id in steps:
        line = change_line(change(graph, outputs, node_id))
        if line:
            out.append((graph.nodes[node_id].label or block(graph.nodes[node_id].type).title, line))
    return out


def trial_counts(graph, outputs):
    """(used, left out, reasons) over the blocks that cut or select trials: what a comparison table says of one
    recording; None when the pipeline makes no trials."""
    from .data import Epochs
    used, left = None, []
    for node_id in graph.order():
        node = graph.nodes[node_id]
        if node.type not in CUTTERS:
            continue
        for value in (outputs.get(node_id) or {}).values():
            if isinstance(value, Epochs):
                used = len(value.labels)
                left = list(value.rejected)
    if used is None:
        return None
    return used, len(left), _reasons(left)


def reading(graph, outputs):
    """The reading notes of the pipeline's first Recording block that ran, or []."""
    from ..core.sources import Recording
    for node_id in graph.sources("load"):
        for value in (outputs.get(node_id) or {}).values():
            if isinstance(value, Recording):
                return list(getattr(value, "reading", []))
    return []
