# Curator

Brings recordings that arrive mixed (folders, loose files, ZIP archives inside ZIP archives) into one folder
per subject, shows them, keeps notes beside them, hands them to the Workbench or writes them out as EDF+. The
recordings themselves are never changed.

It was a program of its own and is now a page of GIOVA (`eeg/ui/curator_page.py`), with GIOVA's theme, fonts,
icons and widgets. The core has no Qt and can be used alone.

## The page

| Part | Shortcut | What it does |
|---|---|---|
| Library | Ctrl+L | Subjects on the left; signal, design, events, notes, files and session of the chosen one |
| Import | Ctrl+I | Sources, a preview of where each file goes, then copy or move |
| Export | Ctrl+E | One EDF+ file per recording and a summary table |

Ctrl+O opens a library. In the library: Ctrl+F search, Ctrl+S save the notes, Ctrl+N time note at the cursor,
Space play, Alt+Left and Alt+Right the event before and after, Ctrl+Return the recording in the Workbench. They
work while the page has the keyboard, so they do not reach into GIOVA's other pages.

Folders, files and archives dropped anywhere on the page go to Import; a dropped design file goes to the
design editor.

For the window: `CuratorPage(parent=None)`, `closing()` (False when the window has to stay open), the signals
`open_recording(str)` and `status_changed(str)`. Importing the module loads nothing of Curator.

A format GIOVA does not read itself (`.cnt`, `.mff`, `.nxe`, `.xdf`, Nihon Kohden `.eeg`) is written as EDF+
beside the library first, after a question.

## Tests

```powershell
.venv\Scripts\python -m unittest discover -s tests/curator -p "test_*.py"
```

Made up data only (`curator/core/demo.py`). No real recording is used or needed. The folder has no
`__init__.py`: as a package it would hide `curator` itself when `tests` is on the path.

## Layout

```
curator/
    core/                 no Qt
        intake.py         scan sources (ZIPs unpacked), tell subjects, preview, then place (copy or move)
        library.py        a library: one folder per subject; curator.json holds its fields, tags, statuses, design
        notes.py          curator_notes.json beside each subject; reads the older notlar.json
        readers.py        BrainVision directly, other formats through MNE
        brainvision.py
        export.py         EDF+ writer, summary table
        design.py         the experiment a library expects, and a check that shows every comparison
        montages.py       electrode positions
        demo.py           the example library
        profiles/
            base.py       the hooks a profile may fill
            olfactometer.py
    ui/
        library_page.py   start view, subjects list, header, tabs
        signal_view.py    stacked channels, events, time notes, player bar
        design_view.py    the Design tab, its editor, design files
        subject_views.py  Notes, Events, Files, Session tabs
        import_page.py
        export_page.py
        look.py           colours by role, given again when GIOVA changes between dark and light
        icons.py          the icons GIOVA does not have, and icons that follow the theme
        jobs.py           work in a thread that can be stopped between two files
        preferences.py    settings
        trace.py          the working animation (the Workbench's, without loading the Workbench)
        help.py           the Help topic
```

## Settings

In GIOVA's store under `curator/`: the last libraries, copy or move, the rule and its pattern. The separate
Curator's own store (`GIOVA/Curator`) is read once, at the first need, and never written.

## Raw data

- A preview writes nothing. ZIP archives are unpacked in a temporary folder, never beside themselves.
- Copy writes only into the library. A library inside a source is refused, unless the source is that library.
- Move takes files out of their folder, so it asks each time. Archives always stay.
- Two files with the same name and size count as one file for the core. The page compares their content first:
  Copy leaves the second one out and says so, Move does nothing until it has another subject.
- An export goes beside the library (`<library>_for_GIOVA`). A folder inside the library, or one holding
  recordings that Curator did not write, is refused.

## How a subject is told

1. A profile's own files (the olfactometer's `oturum.json` gives the code).
2. BIDS names: `sub-01_task-rest_eeg.edf` belongs to `01`.
3. The rule chosen on the Import page: the first part of the file name, the folder holding it, or a pattern.
4. Other files join a subject found above when their name starts with its code; otherwise `_unsorted`.

`007`, `07` and `7` are one subject; `02_2` joins `02` when `02` exists. Nothing is overwritten.

## A new kind of data

Add a module under `core/profiles/` with a `Profile` subclass (claim a device folder, a naming rule, event
names, a preferred recording, what to read about a subject) and list it in `profiles/__init__.py`.

## Design check

Each library holds one design in curator.json: the conditions (event code, meaning, count), the baseline before
the first stimulus, the time between stimuli with an allowed difference, and the order one round gives. It is
written by hand, or taken from the olfactometer's protocol, from a recording known to be right, or from a file.
The Design tab lists every comparison (expected, found, why) and every event with its gap to the one before;
events that differ are marked on the signal and the player bar too.

A design file is a JSON file with the key `design`: Anitta's `design.json`, or the `curator.json` of another
library. Its form is that of `Design.from_dict`:

```json
{"source": "paper.pdf",
 "design": {"name": "Odours", "baseline_s": 30, "interval_s": 10, "tolerance_s": 1,
            "conditions": [{"code": "", "name": "Rose", "count": 30}], "sequence": ["Rose"]},
 "missing": ["How long was each odour?"]}
```

A paper names its conditions and seldom their event codes. The editor opens with every condition, proposes the
codes of the open recording and is not closed with OK while one is missing. Nothing is stored before OK.

## Not done yet

- Air flow per trial (from akis.csv) is shown in the Session tab but not part of the design check yet.
