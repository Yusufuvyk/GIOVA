"""Curator's help text, for GIOVA's Help window. Pure data, no Qt."""

#: the topic's name in the Help window
TOPIC = "Curator"

HELP = """
<h2>Curator</h2>
<p>Brings recordings that arrive mixed (folders, loose files, ZIP archives inside ZIP archives) into one folder
per subject, shows them, keeps notes beside them and hands them to the Workbench or writes them out as EDF+. The
recordings themselves are never changed.</p>
<h3>Steps</h3>
<table>
<tr><td><b>Import</b></td><td>Add or drop sources, choose the library folder, press Preview. Each row shows what
was found, whose it is and where it goes. Change a subject by double clicking it, then press Import. Copy is the
usual way; Move asks first, since it takes the files out of their folder.</td></tr>
<tr><td><b>Library</b></td><td>Subjects on the left; signal, design, events, notes and files of the chosen one on
the right. The last button of its header opens the recording in the Workbench.</td></tr>
<tr><td><b>Export</b></td><td>One EDF+ file per recording, events and time notes as annotations, names left out
unless you ask for them, and a summary table.</td></tr>
</table>
<h3>How a subject is told</h3>
<table>
<tr><td>Device session files</td><td>A profile reads the code the device wrote (the olfactometer's
oturum.json).</td></tr>
<tr><td>BIDS names</td><td>sub-01_task-rest_eeg.edf belongs to 01.</td></tr>
<tr><td>Your rule</td><td>The first part of the file name, the folder holding it, or a pattern you give.</td></tr>
<tr><td>Other files</td><td>Join a subject found above when their name starts with its code; otherwise they go to
_unsorted.</td></tr>
</table>
<p>007, 07 and 7 are one subject. 02_2 joins 02 when 02 exists. Nothing is overwritten: a file already there
is skipped, a different file with the same name gets _2.</p>
<h3>Design</h3>
<p>A library has one design: the event codes with their counts, the baseline, the time between stimuli and the order
of a round. Write it, or take it from the device session, from a recording known to be right, or from a file:
Anitta's design.json, or the curator.json of another library. A paper names its conditions and seldom their event
codes; the editor asks for the missing ones and offers those of the recording. Every recording is then checked, and
each comparison is listed.</p>
<h3>Keys</h3>
<table>
<tr><td>Ctrl + L, Ctrl + I, Ctrl + E</td><td>Library, Import, Export</td></tr>
<tr><td>Ctrl + O</td><td>Open a library</td></tr>
<tr><td>Ctrl + Enter</td><td>Open the recording in the Workbench</td></tr>
<tr><td>Space</td><td>Play and pause the signal</td></tr>
<tr><td>Mouse wheel</td><td>Move through time; with Ctrl, zoom in time</td></tr>
<tr><td>Click</td><td>Place the cursor</td></tr>
<tr><td>Alt + Left, Alt + Right</td><td>Previous and next event</td></tr>
<tr><td>Ctrl + N</td><td>Time note at the cursor</td></tr>
<tr><td>Ctrl + S</td><td>Save notes (they are also saved when you choose another subject or page)</td></tr>
<tr><td>Ctrl + F</td><td>Search subjects</td></tr>
</table>
<h3>Formats</h3>
<p>BrainVision is read directly. EDF, BDF, GDF, EEGLAB, FIF, Neuroscan CNT, EGI MFF and others are read through
MNE.</p>
"""
