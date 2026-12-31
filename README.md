<p align="center">
  <img src="eeg/ui/assets/giova_dark.png" alt="GIOVA" width="110">
</p>

<h1 align="center">GIOVA</h1>

<p align="center"><b>An open-source biosignal lab for EEG</b><br>
Record from a headset, build an analysis from blocks, see how well it really works, and take it with you as Python.</p>

<p align="center">
  <a href="https://github.com/Yusufuvyk/GIOVA/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Yusufuvyk/GIOVA?label=release&color=0A7FAE"></a>
  <a href="https://github.com/Yusufuvyk/GIOVA/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/Yusufuvyk/GIOVA/actions/workflows/tests.yml/badge.svg"></a>
  <img alt="Windows 10 / 11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0A7FAE">
  <img alt="Python 3.13" src="https://img.shields.io/badge/python-3.13-0A7FAE">
  <a href="LICENSE"><img alt="GPL-3.0" src="https://img.shields.io/badge/licence-GPL--3.0-0A7FAE"></a>
  <a href="https://giovalab.org"><img alt="Website: giovalab.org" src="https://img.shields.io/badge/website-giovalab.org-0A7FAE"></a>
  <a href="https://www.youtube.com/@GIOVALab"><img alt="YouTube: GIOVALab" src="https://img.shields.io/badge/YouTube-%40GIOVALab-0A7FAE?logo=youtube&logoColor=white"></a>
</p>

<p align="center">
  <a href="https://github.com/Yusufuvyk/GIOVA/releases/latest"><b>Download for Windows</b></a> ·
  <a href="https://giovalab.org">Website</a> ·
  <a href="https://www.youtube.com/@GIOVALab">Video tutorials</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#build-from-source">Build from source</a> ·
  <a href="https://github.com/Yusufuvyk/GIOVA/issues">Feedback</a>
</p>

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/workbench-light.png">
  <img alt="The Workbench: CSP + LDA on Cho2017 subject 1, 78.0% accuracy, clearly above chance" src="docs/images/workbench-dark.png">
</picture>
<p align="center"><sub>CSP + LDA on subject 1 of the Cho2017 motor imagery dataset: five blocks, run in 12 seconds,
78.0% accuracy read against what a random classifier could reach.</sub></p>

---

## Contents

- [What GIOVA is](#what-giova-is)
- [Quick start](#quick-start)
- [Learn and try](#learn-and-try)
- [A tour of the program](#a-tour-of-the-program)
- [The blocks](#the-blocks)
- [Results you can defend](#results-you-can-defend)
- [Devices and files](#devices-and-files)
- [Checked, not assumed](#checked-not-assumed)
- [Build from source](#build-from-source)
- [How it is built](#how-it-is-built)
- [Contributing](#contributing)
- [Privacy, safety and licence](#privacy-safety-and-licence)

## What GIOVA is

GIOVA is a desktop program for EEG research and teaching. A whole study fits in one window: from the
electrodes on the head to a classification result you can defend and a script others can run.

| | |
|---|---|
| **Live monitor** | Stream from an OpenBCI Cyton (8 channels, or 16 with Daisy) or a g.tec Unicorn, check every electrode's signal and impedance, mark events and record. |
| **Workbench** | Wire about 50 blocks on a sheet: recording → filter → trials → features → model → cross-validation. Each block shows its result as you go; only what changed is computed again. |
| **Honest results** | Every learning step is fitted inside the training folds. Accuracy is read against the limit of a random classifier, with a permutation test one click away. |
| **Compare** | Several pipelines over many recordings, side by side; train on the other recordings, on other people, or on a person's first sessions and test on the later ones; published cleaning methods beside no cleaning, judged by one classifier. |
| **Curator** | Recordings that arrive mixed, sorted into one folder per subject, with notes, designs and EDF+ export. |
| **Reports and Python** | PDF, Word, HTML, Markdown or the figures alone, with the methods written out; straight into an Obsidian vault too; any pipeline exported as Python that runs without GIOVA. |
| **Help** | A page for every block: what it does, what it is for, what it cannot do, with the block as it looks on the sheet. |

Light and dark themes, no account, nothing to install, your recordings stay on your computer.

## Quick start

1. Download `GIOVA-1.2.0-windows-x64.zip` from the [latest release](https://github.com/Yusufuvyk/GIOVA/releases/latest).
2. Unzip it anywhere and run `GIOVA\GIOVA.exe`. Keep the whole folder together; nothing is installed.
3. Windows may say it protected your PC, because the program is not signed yet: choose **More info → Run anyway**.

Windows 10 or 11, 64-bit. About 730 MB on disk once unzipped.

**Your first analysis in a minute**

1. On **Home**, choose **Classify motor imagery**. A ready CSP + LDA pipeline opens on the Workbench.
2. Click the **Recording** block and choose a file (any [supported format](#devices-and-files)).
3. Press **Run** (F5). Each block fills in its result; click **Cross-validate** to see the accuracy, the folds
   and the confusion matrix.
4. Change a setting, for example the Filter's band, and run again: only the blocks after it are computed again.
5. Save the pipeline (`.pipeline.json`), a **Report**, or the **Python** script.

No recording at hand? The pictures here use the public [Cho2017](https://doi.org/10.5524/100295) motor
imagery dataset, which GIOVA reads as it is downloaded.

## Learn and try

| | |
|---|---|
| **Website** | [giovalab.org](https://giovalab.org): what GIOVA does, the downloads and the video tutorials in one place. |
| **Video tutorials** | [youtube.com/@GIOVALab](https://www.youtube.com/@GIOVALab): step-by-step walkthroughs of the program. |
| **Web edition** | [giovalab.org/demo](https://giovalab.org/demo): the Workbench in your browser, nothing to install. |

## A tour of the program

### Home

Everything starts from here: the live monitor, the Workbench, a quick analysis of one recording with a ready
profile, and the Games tab. **Continue** lists the recordings, pipelines and reports you used last.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/home-light.png">
  <img alt="Home: live monitor, Workbench, quick analysis and games, with recent work and tasks to start from" src="docs/images/home-dark.png">
</picture>

### Live monitor

Connect an OpenBCI Cyton, Cyton + Daisy or g.tec Unicorn, or play a recorded file back. For every channel the
monitor shows the raw signal quality (amplitude, time at the rails, mains noise at 50 or 60 Hz), the time
series and the spectrum. It checks impedance, takes event markers and records into the active project's
folder. **Live features** shows band power and other features on the stream as it comes in.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/monitor-light.png">
  <img alt="Live monitor: signal quality of 27 channels in a table, and their time series with an event marked" src="docs/images/monitor-dark.png">
</picture>
<p align="center"><sub>A recording of the public dataset of Dreyer et al. (2023) played back: the quality of every channel on
the left, the signals and an event on the right.</sub></p>

### Workbench

Drag blocks from the left onto the sheet and wire them; only connections that make sense are accepted, and the
ports that would accept a wire light up while you drag it. The **Library** beside the blocks holds ready-made
pipelines, three from the literature, four that clean a recording by published rules, and your own.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/results-light.png">
  <img alt="Band power per condition: theta, alpha and beta power for left and right hand imagery, with a table per channel" src="docs/images/results-dark.png">
</picture>
<p align="center"><sub>Band power per condition on the same subject: bars per band and hand, and every channel's
mean ± SD in the table below.</sub></p>

**Cleaning by published rules.** PREP, FASTER, HAPPE and BEAPP open from the Library as blocks you can read and
change. A long pipeline is laid out in lines that fit the window.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/cleaning-light.png">
  <img alt="HAPPE on the Workbench: ten blocks in two lines, from the recording to clean trials" src="docs/images/cleaning-dark.png">
</picture>

The sheet moves freely, as a drawing program's canvas does:

| To | Do |
|---|---|
| Move around | drag on empty sheet, two fingers on a touchpad, or the wheel (Shift + wheel: sideways) |
| Zoom toward the mouse | Ctrl + wheel, a pinch, or + / − (5 % to 400 %) |
| Jump to a view | **0** 100 %, **1** the whole pipeline, **2** the selected blocks, or the zoom bar in the lower left |
| Select several blocks | drag with the right button, or Shift + drag (or a plain drag, if you choose so in **Settings → Interface**); Ctrl + A: all |
| Copy a pipeline or part of it | Ctrl + C, X, V and D, with settings and wires, into another tab too |
| Lay a long pipeline out in lines | **T**, or **Tidy up** in the zoom bar |
| Undo / redo | Ctrl + Z / Ctrl + Y, settings and moves included |
| Find a block | **Search blocks** over the list (*notch*, *alpha*, *blink*); Enter adds it |
| Run / stop | F5, or the Run button |

Drag a block or a wire to the edge of the sheet and the sheet comes along. Each tab opens where you left it.

### Compare

Press **Compare** and add pipelines and recordings. Every pipeline runs on every recording, and a paired test says
whether one is better. Judge them within each recording, across recordings or people, or as a BCI is used: trained
on a person's first sessions, tested on the later ones. **Cleaning methods, one classifier** puts the published
cleaning pipelines beside no cleaning at all.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/compare-light.png">
  <img alt="Compare: two pipelines trained on each person's first two recordings and tested on the four later ones" src="docs/images/compare-dark.png">
</picture>
<p align="center"><sub>Six people of the public dataset of Dreyer et al. (2023): trained on the first two recordings of each,
tested on the four that follow.</sub></p>

### Reports

**Report** writes down what a pipeline did and found: the pipeline as drawn, the methods in words, every figure and
table, the trials left out, the software versions and the references. Save it as PDF, Word, HTML or Markdown, or send
it straight to your **Obsidian** vault as a note, with its figures and with the accuracy among its properties.

<img alt="Two pages of a report: the pipeline and its methods; the scores, the accuracy of each fold and the ROC curve" src="docs/images/report.png">
<p align="center"><sub>Two of the six pages of the report on the CSP + LDA pipeline above. A note in Obsidian holds the same.</sub></p>

### Help

One page for every block, searchable, with the block drawn as it looks on the sheet, and pages on how the
calculations are done. **Help → Send feedback** opens an issue here with the version filled in.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/help-light.png">
  <img alt="Help: the CSP block's page, with what it is for, what it cannot do and its settings" src="docs/images/help-dark.png">
</picture>

## The blocks

| Group | Blocks |
|---|---|
| **Input** | recording |
| **Preprocessing** | units and gain, channel selection, line noise, bad channels (by hand or by PREP's, FASTER's or HAPPE's criteria) and interpolation, re-reference (average, robust average, chosen channels, Laplacian), IIR / FIR / ideal filters, downsampling, eye correction by regression, wavelet ICA, ICA (by EOG, FASTER or MARA) |
| **Trials** | epochs from events or a table, channels of trials, time windows, per-trial filters, picking trials by hand, cleaning trials by rule, rebuilding left-out channels, re-reference, wavelet denoising, baseline |
| **Spectral** | DWT bands, filter banks, Welch and multitaper PSD, FFT, phase locking (ITPC), time-frequency (STFT, complex Morlet wavelets) with ERD / ERS and head maps over time |
| **Feature extraction** | band power and ratios, signal features (RMS, Hjorth, entropy) |
| **Statistics** | comparing time windows between conditions |
| **Machine learning** | data augmentation; CSP, TRCSP, FBCSP; Riemannian covariance and tangent space; standardisation, PCA, feature selection, MIBIF; LDA, SVM, logistic regression, random forest, kNN, MDM, NBPW; cross-validation with nested tuning |

Each block shows only the settings that apply to it as it is set (an STFT's window with STFT, a Chebyshev's
ripple with that design); the rest wait behind **Options**.

**Ready-made pipelines:** band power per condition, ERD / ERS, a trial lab (look, pick, STFT, wavelets), and
motor imagery with CSP + LDA, band power + LDA, or Riemann + logistic regression. **From the literature:**
MDRM, TRCSP + LDA and FBCSP-MIBIF-NBPW, each with its source and what was adapted. **Cleaning:** PREP, FASTER, HAPPE and
BEAPP, which name every channel, component and trial they changed or left out, and why.

## Results you can defend

- **No leakage.** Scaling, CSP, feature selection and tuning are fitted inside each training fold, never on the
  test trials. Nested tuning lets you set the values, the inner folds and the score (accuracy or balanced
  accuracy).
- **Chance, stated plainly.** Accuracy is judged against the exact binomial limit of a random classifier for
  the number of tested trials (Combrisson & Jerbi, 2015). Under cross-validation that limit is approximate,
  because the test trials are not independent (Noirhomme et al., 2014), and GIOVA says so. A **permutation
  test**, which does not assume it, runs from under any result with as many shuffles as you choose.
- **More than accuracy.** Balanced accuracy when the conditions are unequal, Cohen's κ, F1, ROC AUC, the
  folds and the confusion matrix.
- **Written down.** A report carries the methods in words, every figure, every trial left out and why, and
  tables laid out as in papers.
- **Reproducible elsewhere.** The Python export runs without GIOVA: scikit-learn and pyRiemann where they have
  the step, GIOVA's own code where they would give other numbers. A zip with a short `run.py`, or one script.

## Devices and files

| Devices (through BrainFlow) | |
|---|---|
| OpenBCI Cyton | 8 channels, 250 Hz |
| OpenBCI Cyton + Daisy | 16 channels, 125 Hz |
| g.tec Unicorn Hybrid Black | 8 channels, 250 Hz, Bluetooth |

| Files | |
|---|---|
| MATLAB | v7 and v7.3, with a dialog for any layout |
| CSV | OpenBCI / BrainFlow recordings and plain tables |
| EDF / BDF, GDF | through MNE |
| BrainVision, FIF, EEGLAB | through MNE |

Events come from the file, from a marker CSV beside it, or from a paradigm you write down.

## Checked, not assumed

- **More than 800 automated tests** run on Windows and Linux for every change and before every build, and the
  packaged program checks itself (`GIOVA.exe --selftest`). They include tests drawn from the literature: no
  learning step learns from the test trials, the permutation test's false positive rate on noise, metamorphic
  relations (amplitude, channel order, time shift, condition names, units) and property-based round trips of
  every text field and pipeline file.
- **Against the reference libraries.** CSP, LDA and every classifier give the same predictions as MNE and
  scikit-learn on the same folds; tuning picks the same values as scikit-learn's `GridSearchCV`.
- **PREP against PyPREP.** Every check has the same value for every channel, and with the same random draws the
  cleaned signal is the same, on four recordings of Cho2017.
- **FASTER against its authors' MATLAB functions.** All 15 measures and every decision (channels, components,
  trials, channels in trials) are the same on the same four recordings.
- **HAPPE and BEAPP against the original programs in MATLAB.** HAPPE here is version 1.0, the one of the 2018 paper,
  with wavelet ICA and MARA; HAPPE 4 is another method, by default without either. Every step was given the same input
  on two recordings of Dreyer et al. (2023) and one of Cho2017: the same bad channels, the same wavelet part, MARA's
  probabilities within 0.002 and the same components out, the same channels in the same trials, phase locking r 0.99.
  ICA is solved anew, so a borderline component can be judged differently; rebuilt channels and BEAPP's spectrum are
  computed a little differently, and each profile says how.
- **Cleaning can cost accuracy.** On Cho2017 subject 1 the same CSP + LDA gives 81.5% without cleaning, 77.5% after
  FASTER, 76.5% after BEAPP, 75.0% after PREP and chance after HAPPE, whose wavelet step changes 86% of the signal
  and whose MARA step then takes out 35 of 58 components: made for short recordings full of artifacts, it is hard on this
  one. One subject is no verdict on a method; Compare shows what each does to your recordings.
- **On real data.** On the 52 subjects of the Cho2017 motor imagery dataset, CSP + LDA averaged 65.3%,
  against 66.2% for MOABB with the same choices (Wilcoxon p = 0.61). After an average reference, GIOVA's CSP
  and MNE's match subject for subject (Cho2017 subjects 1–5, 74.6% both).
- **The export.** Exported scripts are run in a separate Python where GIOVA cannot be imported, and every
  output is compared with the Workbench's.

## Build from source

Python 3.13 on Windows:

```bash
git clone https://github.com/Yusufuvyk/GIOVA.git
cd GIOVA
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python eeg_studio.py
```

`build_exe.bat` runs the tests, builds `dist\GIOVA\GIOVA.exe` with PyInstaller, runs its self-test and zips
it for release. `requirements-lock.txt` pins every package to the versions the release was tested with.

## How it is built

```
eeg/
  ui/        Qt windows: Home, Monitor, Workbench, Games, Help   (PySide6, pyqtgraph)
  pipeline/  the engine: blocks, graph, runner, learning, export (no Qt)
  formats/   reading files into one Recording                    (no Qt)
  core/      signal processing, devices, projects                (numpy, scipy, MNE, BrainFlow)
curator/     sorting recordings by subject: the core and its page
tests/       the automated tests
tools/       screenshots, line endings, third-party licences
```

Dependencies only point downwards. The engine knows nothing about windows, so the Workbench, Compare, the
tests and the exported scripts all run the same code.

## Contributing

Problems and ideas are welcome as [issues](https://github.com/Yusufuvyk/GIOVA/issues) (Help → Send feedback
opens one with the version filled in). A change comes with a test, and passes these two, as CI checks on
Windows and Linux:

```bash
.venv\Scripts\python -m unittest discover -s tests
.venv\Scripts\ruff check .
```

What changed in each version: [CHANGELOG.md](CHANGELOG.md).

## Privacy, safety and licence

**Your data stays with you.** GIOVA sends nothing anywhere: no usage statistics, no crash reports, no
recordings. The one exception is yours to make: Anitta, the assistant, is not part of the download, and where she is
set up with a key of Claude, Gemini or GPT, your messages and the results go to that company. Help → Send feedback opens a new issue in your browser; what you write there is all that is shared.

**Not a medical device.** GIOVA is for research and teaching. It is not made, tested or approved for
diagnosing, monitoring or treating any condition, and its results must not be used for such decisions. It
comes with no warranty.

**Licence.** GIOVA is free software under the [GNU General Public License v3.0](LICENSE): use it, study it,
share it and change it; versions you share stay under the same licence, with their source. The libraries it
builds on keep their own licences, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

**Citing.** If GIOVA helps your work, please cite it: GitHub's **Cite this repository** button reads
[CITATION.cff](CITATION.cff).
