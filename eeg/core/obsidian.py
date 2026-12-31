"""Obsidian: the vaults on this computer, and how a report's words are written in its Markdown.

A vault is a folder of Markdown files with a `.obsidian` folder in it. GIOVA writes a report into it as one more note;
Obsidian need not run, and nothing of the vault is read but its place. No Qt.
"""
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote


def settings_file():
    """Where Obsidian keeps the list of its vaults on this system."""
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "obsidian" / "obsidian.json"


def is_vault(folder):
    return bool(str(folder)) and (Path(folder) / ".obsidian").is_dir()


def vaults(file=None):
    """The folders of the vaults Obsidian knows, the one opened last first; [] without Obsidian."""
    try:
        known = json.loads(Path(file or settings_file()).read_text(encoding="utf-8"))["vaults"].values()
        rows = sorted(((v.get("ts") or 0, str(v["path"])) for v in known), reverse=True)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
    return [path for _, path in rows if is_vault(path)]


def note_name(title):
    """`title` as a note's name: without what Windows forbids in a file's name and what breaks a [[link]]."""
    name = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|#^\[\]\x00-\x1f]', " ", str(title))).strip(" .")
    return name[:100].strip(" .") or "Report"


def new_note(folder, title, when):
    """The path of a note that is not there yet: `title`, the date and the time, and a number if need be."""
    stem = "{} {}".format(note_name(title), when.strftime("%Y-%m-%d %H.%M"))
    path, k = Path(folder) / (stem + ".md"), 2
    while path.exists():
        path, k = Path(folder) / "{} ({}).md".format(stem, k), k + 1
    return path


def open_link(path):
    """The link that opens a note in Obsidian."""
    return "obsidian://open?path=" + quote(str(Path(path).resolve()), safe="")


def text(words):
    """`words` as Markdown shows them, letter for letter: nothing in them turns into a heading, a list, emphasis, a
    link, a #tag, a formula or a comment."""
    out = re.sub(r"([\\`*\[\]<>|~#$^])", r"\\\1", str(words))
    out = re.sub(r"(?<![^\W_])_|_(?![^\W_])", r"\\_", out)            # within_a_word it is only a letter
    out = re.sub(r"==|%%", lambda m: "\\" + m[0][0] + "\\" + m[0][1], out)
    out = re.sub(r"^(\s*)([-+=])", r"\1\\\2", out, flags=re.M)
    return re.sub(r"^(\s*\d+)([.)])(?=\s|$)", r"\1\\\2", out, flags=re.M)


def cell(words):
    """`words` for a table's cell, which is one line."""
    return re.sub(r"\s*\n\s*", "<br>", text(words).strip()) or " "


def front_matter(facts):
    """Obsidian's properties of a note: `facts` (name -> text, number, truth or a list of them) as YAML."""
    lines = ["---"]
    for name, value in facts.items():
        if isinstance(value, (list, tuple)):
            lines += ["{}:".format(name)] + ["  - " + json.dumps(v, ensure_ascii=False) for v in value]
        else:
            lines.append("{}: {}".format(name, json.dumps(value, ensure_ascii=False)))
    return "\n".join(lines + ["---"])


def fenced(code):
    """A block of code, fenced by more backticks than any row of them in it."""
    longest = max((len(m) for m in re.findall(r"`+", code)), default=0)
    fence = "`" * max(3, longest + 1)
    return "{0}\n{1}\n{0}".format(fence, code)
