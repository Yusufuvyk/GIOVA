# Changelog

## 1.2.0 (2026-12-31)

- **Two more cleaning pipelines in the Library: HAPPE and BEAPP.** *Gabard-Durnam 2018 · HAPPE* (version 1.0, not the
  later HAPPE 4) takes out bad channels,
  subtracts what stands out of the independent components (wavelet ICA), removes the components MARA calls artifacts,
  and puts the channels back in. *Levin 2018 · BEAPP* cleans with ICA and MARA and gives the power spectrum and phase
  locking. Every step was compared with the original programs running in MATLAB; each profile says what agreed and how it
  differs from its paper.
- **New blocks.** *Wavelet ICA*; *Rebuild channels* (brings back, in every trial, the channels left out);
  *Multitaper PSD*; *Phase locking (ITPC)*; *PCA*, fitted on the training trials of each fold; *Eye correction*, a
  regression of blinks that keeps the response.
- **ICA can find artifacts with MARA**, and solve with extended infomax. *Components: 0* takes as many as there are
  independent channels. Its second output says that it is there to look at.
- **Compare: cleaning methods, one classifier.** Under **+**, PREP, FASTER, HAPPE and BEAPP are each followed by the same
  8-30 Hz band, CSP and LDA, beside the recording as it is, with the events and window of your own pipeline.
- **Compare: first recordings, tested on later ones**, and **across people**. The window says whose each recording is
  before it starts, and the test between pipelines counts people, not files.
- **Compare closes with the button that opened it.** Its pipelines and results stay.
- **Before and after cleaning.** A cleaning block says how much of the signal it changed; reports list channels,
  components and trials beside it.
- **A report goes to Obsidian.** The arrow beside *Report* writes it as a note, with its figures, tables and properties,
  into the vault you choose; *Settings, Obsidian* keeps the choice. Markdown is also a format to save a report in.
- **FASTER works on recordings with one large artifact.** Where 99% of the variance sat in fewer than the 11 components
  its rule compares, it stopped with an error; it now takes all independent components, and says so.
- **Clearer messages.** A headset that does not start says what to check for that device, and a step that runs out of
  memory says so and what helps.
- **A report made in the dark theme is readable.** The accuracy and what each figure shows were printed almost white
  on white. The ROC curve has the dashed line of a random classifier that its note speaks of.
- **The dark window stays dark after a report.** Saving one could leave the selected block and its settings white.
- **Mains warning.** Line noise and Filter say so when the recording's mains is at 50 Hz and they are set to 60, or the
  other way round.
- **Long pipelines are laid out in lines**, not one long row. **T**, or *Tidy up* in the zoom bar, lays out the sheet
  open now; a sheet you arranged by hand is not touched until you ask.
- **A selection box with the right button.** Drag with it on empty sheet; a click still opens the menu.
- **Curator is a page of GIOVA**: recordings that arrive mixed, sorted by subject, with notes, designs and EDF+ export.
- **Anitta**, an assistant that builds pipelines from a question, has a place in the window. She is a program of her own
  and is not in the download.
- **Events written down.** The Recording block takes a table of events for a file that has none.
- A pipeline with a BrainFlow file can be exported again. Files can be analysed without the headset library.

## 1.1.0 (2026-12-23)

- **Copy a whole pipeline.** On the Workbench's sheet Ctrl+A selects every block, Ctrl+C, X, V and D copy, cut, paste
  and duplicate the selected ones with their settings, names and the wires among them, into another tab too. A
  right-click on one of several selected blocks keeps them selected, and its menu acts on all of them; before, the
  selection fell to that block.
- **Undo.** Ctrl+Z goes back through every edit of a tab, settings and moves included, and Ctrl+Y forward again.
- **Search blocks.** A box over the Blocks list looks in names, settings and what a block is for (*notch*, *alpha*,
  *blink*); Enter adds the best match.
- **The Monitor's recording list is the projects' tree.** The box beside *File playback* showed only the files at the
  top of the active project; it now opens the tree of the Projects pane, with a search. Arrows go to the recording
  before or after, *Browse* offers every kind of file GIOVA reads, and a new recording appears by itself in both.
- **Time-frequency / ERD says what it is measured against.** The setting is called *ERD baseline* and stands in a group
  of its own. The line under the map names the seconds used, says when the baseline ends so near the event that signal
  after it gets in, and, with *Reference: condition*, names the condition and says when the map shown is the reference
  itself. The numbers are the same.
- **Number boxes take 9.6 on every Windows.** On a Turkish or German Windows they wanted 9,6 and refused the point; now
  both are read as 9.6 and shown with a point.
- *Save as* has an icon of its own instead of the copying one.

- **Cleaning pipelines in the Library: PREP and FASTER.** A new group, *Cleaning*, holds two published pipelines that
  clean a recording for any analysis after them. *Bigdely-Shamlo 2015 · PREP* subtracts mains, finds and interpolates
  bad channels and takes a robust average reference. *Nolan 2010 · FASTER* leaves out or rebuilds what stands apart at
  every level: channels, ICA components, trials, and channels inside a trial. Each profile lists how it differs from
  its paper. On four Cho2017 recordings PREP gives the numbers of PyPREP, its published Python version, and FASTER's
  measures and decisions are those of the authors' own MATLAB functions. They end in clean data, so *Compare* does not
  offer them.
- **New block: Line noise.** Subtracts 50 or 60 Hz and every harmonic below Nyquist as sinusoids, without cutting out
  the EEG beside them as a notch does. It gives MNE-Python's `spectrum_fit` numbers.
- **Bad channels can find them.** *Find* is *by hand* (as before), *PREP criteria* or *FASTER criteria*; channels you
  name are always added. PREP's criteria were made for dense caps: with 8 or 16 channels spread over the head they find
  healthy channels too (on nine Cho2017 recordings, 42% and 22% of the channels that pass among all 64), so below 32
  channels the result warns. With fewer than 14 channels, PREP's prediction from the other channels is left out and the
  result says so; FASTER's criteria need at least 11 channels, and a recording referenced to one channel (such as Fz)
  for their correction for the distance to the reference.
- **Re-reference: robust average.** The bad channels are found and interpolated before the average is taken, so they do
  not spread into every other channel.
- **ICA: Find by FASTER criteria**, beside the EOG correlation, which stays the default.
- **New blocks: Clean trials and Re-reference trials.** *Clean trials* leaves out trials unlike the others and, if asked,
  interpolates a channel only in the trials where it is bad. Its z-scores are taken over all trials, without their
  conditions; the report says so.
- **What a rule decided is never hidden.** Every channel, component and trial found by a rule is listed with its reason
  in the block's result and in the report's *Data handling*.
- **MDRM works after an average reference.** The *Barachant 2012 · MDRM* pipeline, and any model with
  *Covariance* on *scm*, stopped with "Matrices must be positive definite" when the recording was average-referenced
  or had interpolated channels: the channels then depend on each other and a covariance has a zero eigenvalue. The
  directions that carry no signal are now found on the training trials and left out, as CSP already did. Recordings
  without such channels give the same results as before; *oas* and *lwf* are unchanged. When only some trials have
  dependent channels, or a trial has fewer samples than channels, the message says to use *oas* or *lwf*.

## 1.0.3 (2026-12-15)

- **An accelerometer typed as EEG stays motion.** Some EDF writers (LiveAmp exports among them) type every
  channel as EEG, so x_dir, y_dir and z_dir were read twice: as the motion sensor and as three more EEG channels,
  drawn at ±5e+06 µV in the player, swamping its spectrum and going into Epochs, filters and averages. They are
  now only the recording's motion; the reading notes name them. Results from such files can change: they have
  three channels fewer.
- **The motion sensor sweeps with the traces.** With *Sweep* chosen, the motion plot under the traces writes
  each sample at the same place and with the same cursor and gap as the EEG above it, instead of scrolling on
  its own. After a jump while paused it shows the motion of the window too.
- **Motion in a unit GIOVA does not know is not called rotation.** An accelerometer stored in a.u. or mg was
  drawn as *Gyro* and summed up as "rotation °/s"; it is now drawn as *Motion*, and only °/s counts as a
  gyroscope.
- **Blocks say why trials are left out.** "39 trials · 2 rejected" read as if the trials were too large even
  with no amplitude limit set; it now reads "39 trials · 2 left out: outside" (the window ran past the end of
  the recording), or "amplitude", "motion", "marked bad", "by hand", with a count for each when there are
  several reasons.
- **Feature tables share their width.** In a features result (Band power and others), every condition's column
  gets the same width instead of the last one taking all that is left, and a short table is only as tall as its
  rows.
- **FBCSP library pipeline: shorter lead-in.** *Ang 2012 · FBCSP-MIBIF-NBPW* starts each trial 2.5 s before the
  analysed window instead of 4 s. The 4 s came from the filter bank before 1.0.1; the pass-band filters settle
  within about 2.2 s. Fewer trials near the start of a recording are left out, so its results can change slightly.

## 1.0.2 (2026-11-08)

- **The recording player shows the EEG, not the drift.** *Remove drift* (on by default) high-passes what is shown
  at 1 Hz, zero-phase; the recording itself is not changed. The spectrum of the moment is a Welch average of 1 s
  Hann pieces over the chosen span (4 s by default) instead of one FFT, with a Linear (default) or Log amplitude
  axis. The spectrogram uses 2 s segments every 0.5 s, each column averaged with its four neighbours, so rhythms
  such as eyes-closed alpha stand out instead of the speckle of single segments; the event markers carry their
  names. *Show* picks 2, 5 or 10 s of signal: a fast rhythm that fills 10 s as a solid band shows its single waves
  at 2 s.
- **Compare shows bars.** Each pipeline is a bar at its mean, with the mean's 95% confidence interval as a whisker
  and every recording as a point on it; the axis starts at 0, so bars keep their real height. *Show pairs* joins
  each recording's points across the pipelines, as the chart did before.
- **No chance lines in the plots.** The ROC curve no longer draws the dashed diagonal; how a result stands against
  chance stays in the text beside it.
- Tests: the BNCI 2014-001 test finds its file through `GIOVA_DATA_DIR` too, like the other real-data tests.

## 1.0.1 (2026-11-05)

- **Filter bank bands are pass bands.** Each band of the Filter bank (FBCSP) now passes the limits it lists, -3 dB
  at both edges, as the bands of Ang et al. (2012) do. Before, the Chebyshev II design took the limits as the
  edges where the 40 dB stop band is reached, so a "8–12 Hz" band passed only 8.9–10.8 Hz and the nine bands
  left gaps between them. The bands now meet, settle in about 2 s instead of about 4 s, and FBCSP results change.
  The Filter block's own Chebyshev II option keeps its documented stop-band edges.

## 1.0.0 (2026-11-05)

The first public release.

- **Live monitor** for OpenBCI Cyton / Cyton+Daisy and g.tec Unicorn: signal quality, impedance, events, recording.
  Line noise is measured at the mains chosen in the filters (50 or 60 Hz).
- **Workbench**: analyses built from about 40 blocks, computed as you go, saved as `.pipeline.json`; ready-made
  pipelines and three from the literature (MDRM, TRCSP + LDA, FBCSP-MIBIF-NBPW). Each block shows only the settings
  that apply (an STFT's window with STFT, a Chebyshev's ripple with that design); hidden ones keep their values.
- **A sheet that moves freely**: no edge and no scroll bars, zoom from 5 % to 400 % easing toward the mouse, a zoom
  bar in the lower left (50-200 %, the whole pipeline, the selected blocks; keys 0, 1, 2), the sheet carried along
  when a block or a wire is dragged to its edge, and each tab opening where it was left. Settings → Interface
  chooses what a plain drag on empty sheet does: move the sheet, or select.
- **Re-reference** to the average, chosen channels or a **Laplacian** (each channel minus the mean of its four
  nearest electrodes, standard 10-05 positions), for local rhythms such as mu over C3 and C4.
- **Time-frequency**: STFT, or complex Morlet wavelets whose width is given as cycles per Hz or as one cmorB-C for
  every frequency. Each trial is transformed with the recording around it, so the edges of its map hold no
  artefact. The head map and the statistics take their window means from a separate STFT of each electrode (the
  default) or from the maps' own transform; methods, captions and Help say which, how many electrodes a head map
  is drawn from, and that their positions are the standard 10-05 template.
- **Classification** with every step fitted inside the training folds, and nested tuning whose values, inner folds
  and score (accuracy or balanced accuracy) are yours to set. Accuracy is judged against the exact binomial limit
  of a random classifier for the number of tested trials (Combrisson & Jerbi, 2015), said to be approximate under
  cross-validation, whose test trials are not independent (Noirhomme et al., 2014); a **permutation test** runs
  from under any result, with as many shuffles as you choose.
- **CSP and FBCSP after an average reference**: the filters are found in the channels' true rank.
- **Compare** pipelines over many recordings, or train on the others and test on each.
- **Reports** as PDF, Word, HTML or figures, their tables laid out as in papers (APA: blank where a value does not
  apply, a dash where it could not be computed); **Python export** that runs without GIOVA.
- **Files**: MATLAB (v7 and v7.3), EEGLAB, EDF / BDF / GDF, BrainVision, FIF and CSV recordings; events from the
  file, a marker CSV beside it (as a spreadsheet saves it too) or a paradigm written down; MNE's bad annotations
  in either case.
- **Help** with a page and a picture for every block; Help → Send feedback.
- Light and dark themes.
- **Tested**: about 650 automated tests, including ones drawn from the literature: no learning step learns from
  the test trials (Kapoor & Narayanan, 2023), the permutation test's false positive rate on noise, metamorphic
  relations (amplitude, channel order, time shift, condition names, units) and property-based round trips of
  every text field and pipeline file. They run on Windows and Linux for every change.
