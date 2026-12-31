"""GIOVA's own Help as data for Anitta (apps/chat/manual.json), so that she answers "what does this block do" from it.

    python -m eeg.ui.anitta.manual path/to/manual.json

The packaged program gets it fresh (pack.py). Her repository holds a copy for a start without the program.
"""
import html
import json
from pathlib import Path
import re
import sys


def plain(markup):
    """The words of a Help page, a line per paragraph, list item or table row."""
    text = re.sub(r"\s+", " ", markup)
    text = re.sub(r"</t[dh]>\s*<t[dh][^>]*>", ": ", text)
    text = re.sub(r"</?(?:p|li|ul|ol|tr|table|h\d|br|div|pre)\b[^>]*>", "\n", text)
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    lines = (re.sub(r"\s+", " ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def sections(title, markup):
    """A topic of the Help window in its parts, one for each heading."""
    found = []
    for part in re.split(r"(?=<h3)", markup):
        head = re.match(r"<h3[^>]*>(.*?)</h3>", part, re.S)
        name = plain(head.group(1)) if head else ""
        text = plain(re.sub(r"<h[23][^>]*>.*?</h[23]>", "", part, flags=re.S))
        if text:
            found.append({"topic": title, "part": name, "text": text})
    return found


def settings(kind):
    """What each setting of a block does, with the value it starts with."""
    from .. import help_blocks
    found = []
    for param in sorted(kind.params, key=lambda p: p.advanced):
        value = param.default
        if isinstance(value, bool):
            value = "on" if value else "off"
        elif value is None or isinstance(value, (list, tuple, dict)):
            value = ""
        notes = [plain(help_blocks._only_with(kind, param)).strip("()"),
                 "under Options" if param.advanced else "",
                 "starts at {}".format(value) if value != "" else ""]
        notes = [note for note in notes if note]
        said = "; ".join(notes)
        said = said[:1].upper() + said[1:] + ". " if said else ""
        found.append({"name": param.label or param.name, "text": (said + (param.help or "")).strip()})
    return found


def manual():
    from ...pipeline import graph as g
    from ...pipeline.literature import CLEANING, LIBRARY
    from ...pipeline.templates import TEMPLATES
    from .. import help_blocks, help_content
    blocks = [{"type": kind, "title": g.block(kind).title, "group": category,
               "also": help_blocks.ALSO.get(kind, ""),
               "text": plain(re.sub(r"<h2>.*?</h2>|<h3>Settings</h3>.*?</table>", "", help_blocks.page(kind),
                                    flags=re.S)),
               "settings": settings(g.block(kind))}
              for _, category, kinds in help_blocks.by_category() for kind in kinds]
    chains = [{"title": name, "blocks": [g.block(node.type).title for node in make().nodes.values()]}
              for library in (TEMPLATES, CLEANING, LIBRARY) for name, make in library.items()]
    return {"blocks": blocks, "templates": chains,
            "topics": [part for title, markup in help_content.TOPICS for part in sections(title, markup)]}


def write(path):
    Path(path).write_text(json.dumps(manual(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    write(sys.argv[1])
