"""GIOVA Curator: bring mixed recordings into order, look at them, annotate them, hand them to GIOVA.

Two layers, the dependencies pointing downwards only:

    ui    -> core
    core  what a library, a subject and a recording are; intake, notes, readers, EDF+ export.
          No Qt, testable headless.
    core/profiles  what is special about one kind of data (a device's session folder, a file
          naming rule). Everything a profile does not know stays generic.

A page of GIOVA (eeg/ui/curator_page.py): theme, fonts, icons and widgets are those of eeg/ui.
"""
__all__ = ["core", "ui"]

NAME = "GIOVA Curator"
VERSION = "0.1.0"
TAGLINE = "Sort, inspect and annotate recordings"
