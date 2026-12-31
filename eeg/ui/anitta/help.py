"""The Help window's topic about Anitta."""

HELP = """
<h2>Anitta</h2>
<p>Ask in plain English for a figure or an analysis of a recording. Anitta builds a pipeline from GIOVA's blocks,
runs it on a copy of your files and shows the result. With her own model everything stays on this computer.</p>
<h3>Questions about GIOVA</h3>
<p>Ask her how something is done here: <i>How do I export a pipeline as Python code? Which block removes blinks?</i> Or
select a block in the Workbench and ask <i>What does this block do?</i> She answers from these Help pages and names the
page below the answer. She sees which block is selected, not your screen.</p>
<h3>A raw recording</h3>
<p>Drop an EDF, BDF, GDF, BrainVision, FIF, EEGLAB or MATLAB file, or a large CSV of BrainFlow, on the message box.
Drop the three files of a BrainVision recording together, and the table of the stimulus device with them if the markers
do not say which trial was which. Then describe it, for example: <i>Each trial is 10 s: 2 s odour, then 8 s air.
Filter it from 1 to 40 Hz, then do an ERD analysis with -2 to 0 s as the baseline, 0 is the odour onset. Split it by
the labels rose and lemon.</i> Trials get names only from a table whose number of trials and times fit the markers.
Look at the lines marked CHECK in the steps.</p>
<h3>Claude, Gemini or GPT instead of her own model</h3>
<p>Click the name of the model under the message box and enter a key of the service. The key is encrypted by Windows for
your account. Your messages, the texts she reads and the results then go to that company and are billed by it; the
analyses still run here and the recording itself is not sent. A subscription to one of their apps is not a key.</p>
<h3>Where to find her</h3>
<p><b>Ctrl+J</b>, or the panel icon at the foot of the rail, opens and closes her beside the page in view;
<b>Ctrl+6</b> gives her the whole window. It is the same chat in both places, and an answer goes on while she
moves. The first opening takes a while: her model is loaded into the graphics card, and it leaves the card when
GIOVA closes.</p>
<h3>From a figure to the Workbench</h3>
<p>Click a figure to open its pipeline in a new tab of the Workbench, with the block selected that the figure shows.
Nothing runs until you press <b>Run</b>. A recording is looked for in the active project and in the folders you opened
for her; if it is not found, the message above the sheet says which one to choose.</p>
<h3>When she does not start</h3>
<p>Her own model needs an NVIDIA graphics card; without one, connect Claude, Gemini or GPT.
The file <i>giova.local.json</i> beside the program has to name her folder.
Her place says what is missing. The rest of GIOVA works without her.</p>
"""
