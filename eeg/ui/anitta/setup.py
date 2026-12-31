"""Where Anitta is on this computer: her code, the folder with her models, and node.

All of it comes from one file beside the program, not part of git:

    giova.local.json   { "anitta": "<folder of her code>", "assets": "<folder with her models>", "node": "" }

A path may be relative to the file. Without the file the packaged program looks in the `anitta` folder it carries.

No Qt.
"""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import sys

FILE = "giova.local.json"
RUN = Path("apps/chat/run.mjs")


@dataclass(frozen=True)
class Setup:
    #: the folder of her code, the one with apps/chat/run.mjs
    code: Path = None
    #: the folder with `runtime` and `models`
    assets: Path = None
    node: Path = None
    #: the folder that holds `eeg` and `curator` as source files, for her sandbox
    giova: Path = None
    #: what is missing, in plain words; "" when she can be started
    problem: str = ""


def program_folder():
    """The folder of the exe, or of eeg_studio.py."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


def source_folder():
    """Where `eeg` and `curator` lie as source files: the packaged program carries them under `python`."""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS) / "python"
    return Path(__file__).resolve().parents[3]


def find_node(named, code, folder):
    """node.exe: the one named, the one carried with the program, or the one installed."""
    if named is not None:
        return named if named.is_file() else None
    for place in (code / "node.exe", folder / "node.exe"):
        if place.is_file():
            return place
    found = shutil.which("node")
    if found:
        return Path(found)
    programs = os.environ.get("ProgramFiles")
    installed = Path(programs) / "nodejs" / "node.exe" if programs else None
    return installed if installed is not None and installed.is_file() else None


def read_setup(folder=None):
    if folder is None and os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return Setup(problem="Anitta is not started in a test.")        # a test must never load her model
    folder = Path(folder or program_folder())
    file, said = folder / FILE, {}
    if file.is_file():
        try:
            said = json.loads(file.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            return Setup(problem="{} cannot be read: {}".format(FILE, exc))
        if not isinstance(said, dict):
            return Setup(problem="{} does not name any folder.".format(FILE))

    def place(key):
        value = said.get(key)
        return (folder / value).resolve() if isinstance(value, str) and value.strip() else None

    code = place("anitta") or folder / "anitta"
    if not (code / RUN).is_file():
        return Setup(problem="Her code is not in {}.".format(code) if place("anitta") else
                     "{} beside the program has to name the folder of her code.".format(FILE))
    assets = place("assets") or code
    if not (assets / "runtime").is_dir():
        return Setup(code, problem="Her models are not in {}.".format(assets))
    node = find_node(place("node"), code, folder)
    if node is None:
        return Setup(code, assets, problem="Node.js was not found.")
    # Without an NVIDIA card her own model cannot run, but Claude, Gemini or GPT can answer. Her page says so.
    return Setup(code, assets, node, source_folder())
