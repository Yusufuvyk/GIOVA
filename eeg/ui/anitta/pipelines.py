"""A pipeline that comes from Anitta's page: checked with GIOVA's own loader, its recordings found.

The text is data. A recording in it is a file name from Anitta's working copy ("sub-01/rest.edf"), so it is looked
for in the active project and in the folders opened for her, and nowhere else, whatever path the text names.
Nothing here runs a pipeline.

No Qt.
"""
import filecmp
import json
import os
from pathlib import Path
import re

from ...pipeline import Graph

#: longer texts are not pipelines
MOST = 4_000_000
#: files looked at in a project before the search by name ends
FILES = 50_000
#: her sandbox makes this one when there is no recording, and it ends with the copy
SYNTHETIC = ".anitta/synthetic_raw.fif"
ATTACHED = "attached"
SKIPPED = {"node_modules", "__pycache__", "venv", "env", "site-packages"}


def read(text, title=""):
    """The Graph in `text`; ValueError in plain words when it is not one."""
    if not isinstance(text, str) or len(text) > MOST:
        raise ValueError("This is not a pipeline.")
    try:
        raw = json.loads(text)
    except ValueError:
        raise ValueError("This is not a pipeline.") from None
    graph = Graph.from_dict(raw)
    if not graph.nodes:
        raise ValueError("This pipeline has no blocks.")
    name = str(graph.name or "").strip()
    graph.name = str(title).strip()[:120] if title and name in ("", "Pipeline") else name[:120] or "Pipeline"
    return graph


def steps(path):
    """The names in a path, without a drive, a server or steps upwards."""
    names = [name for name in re.split(r"[\\/]+", str(path)) if name and name not in (".", "..")]
    return [name for name in names if ":" not in name]


def is_synthetic(path):
    return "/".join(steps(path)[-2:]) == SYNTHETIC


def files_named(folder, name):
    """Every file called `name` under `folder`."""
    found, seen = [], 0
    for place, folders, files in os.walk(folder):
        folders[:] = [f for f in folders if not f.startswith(".") and f.lower() not in SKIPPED]
        found += [Path(place) / f for f in files if f.lower() == name.lower()]
        seen += len(files)
        if seen > FILES:
            break
    return found


def at_its_path(folder, names):
    """The file `names` leads to from `folder`, never one outside it."""
    path = folder.joinpath(*names)
    return path if path.is_file() and path.resolve().is_relative_to(folder) else None


def by_its_name(folder, names):
    """The file of that name whose folders fit best. None when several fit equally well, or when the only one lies in
    another folder than the named: another subject's recording must not slip in."""
    def alike(path):
        count = 0
        for a, b in zip(reversed(path.parts), reversed(names)):     # `folder` may be one inside the folder she had
            if a.lower() != b.lower():
                break
            count += 1
        return count
    ranked = sorted(((alike(path), path) for path in files_named(folder, names[-1])), key=lambda item: -item[0])
    if not ranked or ranked[0][0] < min(2, len(names)) or (len(ranked) > 1 and ranked[0][0] == ranked[1][0]):
        return None
    return ranked[0][1]


def copies(paths):
    """Whether these are the same recording byte for byte, with the files that belong to it (.eeg, .vmrk, .fdt)."""
    def parts(path):
        return {file.suffix.lower(): file for file in path.parent.iterdir()
                if file.is_file() and file.stem.lower() == path.stem.lower()
                and file.suffix.lower() in (path.suffix.lower(), ".eeg", ".vmrk", ".fdt")}
    first, *others = [parts(path) for path in paths]
    return all(other.keys() == first.keys()
               and all(filecmp.cmp(first[kind], other[kind], shallow=False) for kind in first)
               for other in others)


def find(folders, wanted):
    """The recording `wanted` in the `folders`: at that path in one of them, else by its name. None when there is
    none, and when two folders have different ones: which of them she used is not known then. Of equal copies the one
    in the first folder is taken."""
    names = steps(wanted)
    folders = [Path(folder).resolve() for folder in folders if Path(folder).is_dir()]
    for look in (at_its_path, by_its_name) if names else ():
        found = list(dict.fromkeys(path.resolve() for path in (look(folder, names) for folder in folders)
                                   if path is not None))
        if found:
            return found[0] if len(found) == 1 or copies(found) else None
    return None


def place_recordings(graph, folders):
    """Full paths for the recordings `graph` reads. Those not found are taken out, and their names returned."""
    missing = []
    for node in graph.sources("load"):
        wanted = str(graph.params(node).get("path") or "")
        if not wanted:
            continue
        # A file added to the chat lies in this folder of her copy, and on the disk where the user took it from.
        names = steps(wanted)
        own = "/".join(names[1:]) if len(names) > 1 and names[0] == ATTACHED else wanted
        found = None if is_synthetic(wanted) else find(folders, own)
        if found is None:
            missing.append(SYNTHETIC if is_synthetic(wanted) else "/".join(steps(wanted)[-2:]) or "the recording")
        graph.set(node, path=str(found) if found is not None else "")
    return list(dict.fromkeys(missing))


def message(graph, missing):
    """What to say after opening: what still has to be chosen or joined."""
    if SYNTHETIC in missing:
        return "Opened in the Workbench. It was made with synthetic test data, so choose a recording."
    if missing:
        return "Opened in the Workbench. Choose the recording {} there.".format(" and ".join(missing))
    problems = graph.problems()
    if problems:
        return "Opened in the Workbench. {}.".format(problems[0][1].rstrip("."))
    return "Opened in the Workbench."
