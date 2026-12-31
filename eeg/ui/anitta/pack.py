"""Build step (build_exe.bat): Anitta's code and node.exe into the packaged program.

    python -m eeg.ui.anitta.pack dist/GIOVA

What it takes, and from where, is in giova.local.json of the project folder (setup.py). Her code is the last commit of
her repository, only read. Her models and her Python stay in the assets folder: they are far too large to copy.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile

from . import manual, setup

#: what apps/chat/run.mjs reads from its own folder
PARTS = ("apps", "tools", "agents", "README.md", "evaluation/owner-store.mjs", "evaluation/learning.mjs",
         "evaluation/checks.mjs")
#: Python for her page, too large for her repository
PYODIDE = Path("apps/chat/vendor/pyodide")
#: this version's Help, which she answers questions about the program from
MANUAL = Path("apps/chat/manual.json")


def git(code, *words):
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")            # not even its index is written
    return subprocess.run(["git", "-C", str(code), *words], env=env, check=True, capture_output=True).stdout


def not_committed(code):
    """Files of PARTS that differ from the last commit: they are not packed as they are now."""
    lines = git(code, "-c", "core.quotepath=off", "status", "--porcelain", "--untracked-files=all", "--", *PARTS)
    return [line[3:] for line in lines.decode("utf-8", "replace").splitlines()]


def pack(program, found):
    """Fill `program`/anitta from `found` (a Setup), and write the file that names it."""
    target = Path(program) / "anitta"
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    with tempfile.TemporaryFile() as file:
        file.write(git(found.code, "archive", "--format=tar", "HEAD", "--", *PARTS))
        file.seek(0)
        with tarfile.open(fileobj=file) as archive:
            archive.extractall(target, filter="data")
    for place in (found.code, found.assets):
        if (place / PYODIDE).is_dir():
            shutil.copytree(place / PYODIDE, target / PYODIDE, dirs_exist_ok=True)
            break
    if (target / MANUAL).parent.is_dir():
        manual.write(target / MANUAL)
    shutil.copyfile(found.node, target / "node.exe")
    said = {"anitta": "anitta", "assets": found.assets.as_posix(), "node": ""}
    (Path(program) / setup.FILE).write_text(json.dumps(said, indent=2) + "\n", encoding="utf-8")
    return target


def main():
    found = setup.read_setup()
    if not (found.code and found.assets and found.node):
        print("Built without Anitta. {}".format(found.problem))
        return
    changed = not_committed(found.code)
    target = pack(sys.argv[1], found)
    size = sum(file.stat().st_size for file in target.rglob("*") if file.is_file())
    print("Anitta is in {}, {:.0f} MB, from the last commit of {}".format(target, size / 1e6, found.code))
    if changed:
        print("Not in it, because not committed:\n  " + "\n  ".join(changed))


if __name__ == "__main__":
    main()
