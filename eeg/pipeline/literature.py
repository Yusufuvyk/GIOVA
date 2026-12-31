"""Pipelines from published papers, kept ready to compare a method against: a library.

Each profile is an ordinary pipeline built from the Workbench's blocks, with a `source`
that says which paper it comes from, how far it has been checked, and every way it
differs from the paper - the dataset, the trial window, the evaluation. A profile is
not the paper's result: its accuracy on your recordings is what Compare measures.

The profiles are set up for Cho et al. (2017), the motor imagery dataset this project
validates on (cue 2 s after each trial's event). On another dataset, set the Epochs
window to 0.5-2.5 s after that dataset's cue. See docs/LITERATURE_PIPELINES_MI.md.

Status, from least to most: "design" (built from the paper, not yet compared with
anything), "checked against its formula", "matches a reference implementation" (same
predictions as an independent implementation on the same folds). None of them says the
paper's accuracy was reproduced.
"""
from .graph import Graph
from .templates import CHO2017_IMAGERY

#: Cho2017: the cue comes 2 s after each trial's event; the papers analyse 0.5-2.5 s after the cue.
CUE = 2.0
WINDOW = (0.5, 2.5)


def _trials(graph, path, condition):
    """Recording → 8-30 Hz 5th-order Butterworth → trials 0.5-2.5 s after the cue: both papers' signal path."""
    *_, epochs = graph.chain(("load", {"path": path, "condition": condition}),
                             ("filter", {"low": 8.0, "high": 30.0, "notch": 0.0, "order": 5, "phase": "causal"}),
                             ("epochs", {"tmin": CUE + WINDOW[0], "tmax": CUE + WINDOW[1]}))
    return epochs


def _finish(graph, epochs, model):
    cv = graph.add("cross_validate")
    graph.connect(epochs, "epochs", cv, "data")
    graph.connect(model, "model", cv, "model")
    graph.arrange()
    graph.source["fingerprint"] = graph.method_fingerprint()
    return graph


COMMON = ["Data: Cho et al. (2017) left vs right hand imagery, all EEG channels, instead of the paper's "
          "BCI Competition datasets.",
          "Trials 0.5-2.5 s after the cue (2.5-4.5 s from Cho2017's trial event).",
          "Filter: 5th-order Butterworth band-pass 8-30 Hz as in the paper, applied forward only (causal).",
          "Evaluation: stratified 5-fold cross-validation within each recording, not the paper's "
          "separate training and test sessions."]


def mdrm(path="", condition=CHO2017_IMAGERY):
    graph = Graph("Barachant 2012 · MDRM",
                  "Minimum distance to the Riemannian mean of each condition's trial covariances.",
                  dict(id="MI/Barachant2012/MDRM",
                       citation="Barachant A, Bonnet S, Congedo M, Jutten C (2012). Multiclass brain-computer "
                                "interface classification by Riemannian geometry. IEEE Trans Biomed Eng "
                                "59(4):920-928.",
                       doi="10.1109/TBME.2011.2172210",
                       status="matches a reference implementation: pyRiemann Covariances('scm') → MDM gives the "
                              "same predictions on the same folds (tests/test_literature.py)",
                       adaptations=COMMON + ["Two conditions; the paper classifies four.",
                                             "Sample covariance (SCM) of each trial, as in the paper; the "
                                             "Riemann + logistic regression template uses OAS instead."]))
    epochs = _trials(graph, path, condition)
    *_, model = graph.chain(("covariance", {"estimator": "scm"}), "mdm")
    return _finish(graph, epochs, model)


def trcsp_lda(path="", condition=CHO2017_IMAGERY):
    graph = Graph("Lotte & Guan 2011 · TRCSP + LDA",
                  "Tikhonov-regularised CSP, 3 filters per condition, alpha tuned inside each fold, plain LDA.",
                  dict(id="MI/Lotte2011/TRCSP-LDA",
                       citation="Lotte F, Guan C (2011). Regularizing common spatial patterns to improve BCI "
                                "designs: unified theory and new algorithms. IEEE Trans Biomed Eng "
                                "58(2):355-362.",
                       doi="10.1109/TBME.2010.2082539",
                       status="checked against its formula: the filters solve the paper's penalised ratio, and "
                              "with a vanishing alpha they span plain CSP's (tests/test_literature.py)",
                       adaptations=COMMON + ["Trial covariances normalised by their trace, so alpha (10^-10 to "
                                             "10^-1, chosen by 10-fold cross-validation inside each training "
                                             "fold, as in the paper) does not depend on the µV scale.",
                                             "LDA without shrinkage, as in the paper."]))
    epochs = _trials(graph, path, condition)
    *_, model = graph.chain(("trcsp", {"n_filters": 3}), ("lda", {"shrinkage": "none"}))
    return _finish(graph, epochs, model)


#: FBCSP's trials start this long before the analysed window: the filter bank's filters settle in it.
#: Since the bands became pass bands (1.0.1) their impulse responses fall below 0.1% of their peak within
#: about 2.2 s (the 4-8 Hz band; 1.7-1.9 s for the others, at 128 and 512 Hz); 2.5 s leaves a margin and keeps
#: the analysed part within 1% of filtering the continuous recording (tests/test_literature.py).
SETTLE = 2.5
#: Cho2017 is recorded at 512 Hz; nine bands of 64 channels at that rate would hold over 900 MB of trials.
FBCSP_RATE = 128.0


def fbcsp(path="", condition=CHO2017_IMAGERY):
    graph = Graph("Ang 2012 · FBCSP-MIBIF-NBPW",
                  "Nine 4 Hz Chebyshev II bands from 4 to 40 Hz, CSP in each, the most informative features by "
                  "mutual information, a naive Bayesian Parzen window classifier.",
                  dict(id="MI/Ang2012/FBCSP-MIBIF-NBPW",
                       citation="Ang KK, Chin ZY, Wang C, Guan C, Zhang H (2012). Filter bank common spatial "
                                "pattern algorithm on BCI Competition IV datasets 2a and 2b. Front Neurosci 6:39.",
                       doi="10.3389/fnins.2012.00039",
                       status="checked against its formulas: mutual information and the Parzen densities match "
                              "independent computations (SciPy gaussian_kde), the filter bank inside each trial "
                              "matches filtering the continuous recording once its filters have settled "
                              "(tests/test_literature.py); not compared with the FBCSP Toolbox",
                       adaptations=[COMMON[0], COMMON[1], COMMON[3],
                                    "Filter bank: Chebyshev II, causal, order 4 and 40 dB stop band, each listed "
                                    "band as its pass band (-3 dB at its limits); the paper names the filter type "
                                    "and the bands, not these values.",
                                    "Each trial is filtered from {:g} s before the analysed window, which is then "
                                    "kept, instead of filtering the continuous recording (within 1% of it); a trial "
                                    "whose lead-in would start before the recording is left out.".format(SETTLE),
                                    "Downsampled to {:g} Hz first (the bands end at 40 Hz).".format(FBCSP_RATE),
                                    "Two conditions; the paper's four-class version combines one-versus-rest "
                                    "classifiers, which is not built.",
                                    "Mutual information's conditional entropy averaged over trials, not summed: "
                                    "the same ranking."]))
    start, end = CUE + WINDOW[0], CUE + WINDOW[1]
    *_, bank = graph.chain(("load", {"path": path, "condition": condition}),
                           ("resample", {"target": FBCSP_RATE}),
                           ("epochs", {"tmin": start - SETTLE, "tmax": end}),
                           ("filter_bank", {"start": start, "end": end}))
    *_, model = graph.chain(("fbcsp", {"n_bands": 9, "n_pairs": 2}), ("mibif", {"k": 4, "pair_size": 4}), "nbpw")
    return _finish(graph, bank, model)


def _cleaning(graph):
    graph.arrange()
    graph.source["fingerprint"] = graph.method_fingerprint()
    return graph


def prep(path="", condition=CHO2017_IMAGERY):
    graph = Graph("Bigdely-Shamlo 2015 · PREP",
                  "Cleans a recording for any analysis: mains subtracted as sinusoids, bad channels found and "
                  "interpolated, a robust average reference. No filter is left on the signal.",
                  dict(id="Cleaning/BigdelyShamlo2015/PREP",
                       citation="Bigdely-Shamlo N, Mullen T, Kothe C, Su KM, Robbins KA (2015). The PREP pipeline: "
                                "standardized preprocessing for large-scale EEG analysis. Front Neuroinform 9:16.",
                       doi="10.3389/fninf.2015.00016",
                       status="gives PyPREP 0.10.0's numbers: on four Cho2017 recordings (150 s of 64 channels) every "
                              "check had the same value for every channel, and with the same random draws the bad "
                              "channels and the cleaned signal were the same (within 0.000001 µV); its answer to "
                              "a synthetic recording is kept as a test (tests/test_clean.py). Line noise gives "
                              "MNE-Python's numbers. Not compared with the MATLAB program",
                       adaptations=["Mains is set to 60 Hz, as in the paper; set 50 Hz for Europe.",
                                    "Line noise is fitted at mains and its harmonics as PyPREP does, whether or not it "
                                    "is significant; the paper's CleanLine tests each line (p < 0.01), searches 2 Hz "
                                    "around it, uses 4 s windows and repeats up to ten times.",
                                    "Dropouts are looked for in the signal as recorded, where they are flat; "
                                    "PyPREP looks after its high-pass, where a frozen channel still drifts and "
                                    "passes.",
                                    "Mains is fitted on the signal as recorded, not on a high-passed copy (0.02 µV "
                                    "rms apart or less, in three recordings).",
                                    "Samples every channel misses (lost by the amplifier) are skipped; the paper "
                                    "calls a channel with any missing sample bad.",
                                    "The random draws are the same in every round, so a run repeats exactly; PyPREP "
                                    "draws anew, which can change a borderline channel, as another seed does.",
                                    "PyPREP's extra check of the spectrum is not in the paper and not used.",
                                    "Every channel read is judged as EEG: put Channels before Line noise when the "
                                    "file has others (EOG, EMG).",
                                    "Made for dense caps: below 32 channels healthy ones are found bad too, and the "
                                    "result warns.",
                                    "With fewer than 14 channels the prediction from the other channels is left out, "
                                    "and the result says so."]))
    graph.chain(("load", {"path": path, "condition": condition}), ("line_noise", {"mains": 60.0}),
                ("reference", {"mode": "robust average"}))
    return _cleaning(graph)


def faster(path="", condition=CHO2017_IMAGERY):
    graph = Graph("Nolan 2010 · FASTER",
                  "Cleans trials by what stands apart (|z| > 3) at every level: channels, components, trials, and "
                  "channels inside a trial; then the average reference.",
                  dict(id="Cleaning/Nolan2010/FASTER",
                       citation="Nolan H, Whelan R, Reilly RB (2010). FASTER: Fully Automated Statistical Thresholding "
                                "for EEG artifact Rejection. J Neurosci Methods 192(1):152-162.",
                       doi="10.1016/j.jneumeth.2010.07.015",
                       status="gives the numbers of the authors' own MATLAB functions: on four Cho2017 recordings "
                              "(150 s of 64 channels) and the same ICA components, all fifteen measures were the same "
                              "for every channel, component and trial, and so was everything left out or rebuilt; "
                              "their answer to a synthetic recording is kept as a test (tests/test_clean.py). The "
                              "steps are chained by GIOVA, not by their program",
                       adaptations=["The notch is at 60 Hz, mains where Cho et al. (2017) recorded; FASTER's default "
                                    "is 50 Hz: set your own.",
                                    "ICA is fitted on the whole recording and comes before the trials are cut; FASTER "
                                    "fits it on the trials, after leaving out bad ones.",
                                    "Bad channels are interpolated before ICA; FASTER leaves them out of it and "
                                    "interpolates them after it.",
                                    "The first reference is Fz, FASTER's default for its cap: name another channel "
                                    "when the recording has no Fz.",
                                    "The average reference is taken after ICA; FASTER takes it before.",
                                    "ICA: FastICA with the components that explain 99% of the variance, or all of them "
                                    "when those are fewer than 11; FASTER uses extended Infomax and a number of "
                                    "components set by the length of the data.",
                                    "The frontal electrodes Fp1 and Fp2 stand in for EOG channels when there are none.",
                                    "The spectral slope is taken within 5 Hz of the low-pass, as FASTER does for a "
                                    "signal filtered before it; for its own filter the band is narrower.",
                                    "Interpolation is MNE-Python's; FASTER's copy of EEGLAB's uses the distance "
                                    "between electrodes where the method has the cosine of the angle (1 to 6 µV rms "
                                    "apart in four recordings).",
                                    "Trials from 0.5 s before to 3 s after Cho et al. (2017)'s cue, with the 0.5 s "
                                    "before it as baseline: set your own."]))
    graph.chain(
        ("load", {"path": path, "condition": condition}), ("reference", {"mode": "channels", "channels": ["Fz"]}),
        ("filter", {"low": 1.0, "high": FASTER_LOWPASS, "notch": 60.0, "design": "fir"}),
        ("bad_channels", {"find": "FASTER criteria"}),
        ("ica", {"find": "FASTER criteria", "lowpass": FASTER_LOWPASS}),
        ("epochs", {"tmin": CUE - 0.5, "tmax": CUE + 3.0}), ("baseline", {"start": CUE - 0.5, "end": CUE}),
        ("clean_trials", {"reject": True, "repair": False}), "trial_reference",
        ("clean_trials", {"reject": False, "repair": True}))
    return _cleaning(graph)


#: The high cut FASTER filters at unless told otherwise (Hz).
FASTER_LOWPASS = 95.0

#: MARA and wavelet ICA in HAPPE and BEAPP: every independent channel its component, on the signal as it comes
MARA_ICA = {"find": "MARA", "components": 0.0, "method": "extended infomax", "fit_highpass": 0.0}


def happe(path="", condition=CHO2017_IMAGERY):
    graph = Graph("Gabard-Durnam 2018 · HAPPE",
                  "HAPPE 1.0. Cleans recordings full of artifacts: bad channels out, what stands out of independent "
                  "components subtracted (wavelet ICA), components MARA calls artifacts removed; then trials, and the "
                  "channels back in.",
                  dict(id="Cleaning/GabardDurnam2018/HAPPE",
                       citation="Gabard-Durnam LJ, Mendez Leal AS, Wilkinson CL, Levin AR (2018). The Harvard "
                                "Automated Processing Pipeline for Electroencephalography (HAPPE): standardized "
                                "processing software for developmental and high-artifact data. Front Neurosci 12:97.",
                       doi="10.3389/fnins.2018.00097",
                       status="compared step by step with HAPPE 1.0's own functions in MATLAB, on recordings of "
                              "Dreyer et al. (2023) and Cho et al. (2017), each step given the same input: the same "
                              "bad channels, the same wavelet part of a component (within 0.001%), MARA's "
                              "probabilities within 0.002 and the same components out, the same channels in the same "
                              "trials. ICA finds its own solution, so a borderline component can be judged "
                              "differently from one run to another",
                       adaptations=["This is version 1.0, the one of the 2018 paper. HAPPE 4 is another method: "
                                    "by default it thresholds wavelets on the channels, without ICA or MARA, and "
                                    "it finds bad channels by other rules. Name the version when you report results.",
                                    "Mains is set to 60 Hz, as in the paper; set 50 Hz for Europe.",
                                    "The high-pass is 1 Hz; HAPPE also cuts above 249 Hz when the recording has 500 Hz "
                                    "or more, which leaves what every step here reads as it is.",
                                    "Mains is fitted at every harmonic, whether or not it is significant; HAPPE's "
                                    "CleanLine tests mains and its second harmonic (p < 0.01).",
                                    "Extended infomax is solved by a quasi-Newton method (Ablin et al., 2018), not by "
                                    "EEGLAB's runica: the same likelihood, minutes faster.",
                                    "Channels are put back by spherical splines as in MNE-Python. EEGLAB 14 takes "
                                    "fewer terms and another distance, so a rebuilt channel differs from its (r 0.91 "
                                    "to 0.97); neither is nearer to the true signal by much.",
                                    "Every channel read takes part; HAPPE keeps a list of 10-20 channels chosen for "
                                    "the recording.",
                                    "At least 11 channels: nothing stands 3 standard deviations apart among fewer.",
                                    "Segments are not rejected by amplitude or joint probability, which HAPPE offers "
                                    "as a choice: add Clean trials, or a limit in Epochs.",
                                    "Trials from 0.5 s before to 3 s after Cho et al. (2017)'s cue: set your own."]))
    graph.chain(("load", {"path": path, "condition": condition}),
                ("filter", {"low": 1.0, "high": 0.0, "notch": 0.0, "design": "fir"}), ("line_noise", {"mains": 60.0}),
                ("bad_channels", {"find": "HAPPE criteria", "action": "drop"}), "wavelet_ica", ("ica", dict(MARA_ICA)),
                ("epochs", {"tmin": CUE - 0.5, "tmax": CUE + 3.0}), ("clean_trials", {"reject": False, "repair": True}),
                "rebuild_channels", "trial_reference")
    return _cleaning(graph)


def beapp(path="", condition=CHO2017_IMAGERY):
    graph = Graph("Levin 2018 · BEAPP",
                  "Cleans with ICA and MARA, takes the average reference, cuts trials, and gives their power spectrum "
                  "and phase locking.",
                  dict(id="Cleaning/Levin2018/BEAPP",
                       citation="Levin AR, Mendez Leal AS, Gabard-Durnam LJ, O'Leary HM (2018). BEAPP: The Batch "
                                "Electroencephalography Automated Processing Platform. Front Neurosci 12:513.",
                       doi="10.3389/fnins.2018.00513",
                       status="compared with BEAPP's own functions in MATLAB, on recordings of Dreyer et al. (2023) "
                              "and Cho et al. (2017), from the same trials: phase locking follows BEAPP's (r 0.99, "
                              "the same mean), and the spectrum is MATLAB's multitaper spectrum for the same tapers "
                              "and weights. MARA's probabilities are within 0.002 for the same components",
                       adaptations=["BEAPP is a platform whose steps the user switches on: these are band-pass, mains, "
                                    "ICA with MARA, average reference, segments, spectrum and phase locking. PREP is "
                                    "in GIOVA's library on its own; FOOOF, phase-amplitude coupling, bycycle, REST "
                                    "and the Kalman detrending are not in GIOVA.",
                                    "Mains is set to 60 Hz, as in the paper; set 50 Hz for Europe.",
                                    "Mains is fitted at every harmonic, whether or not it is significant; CleanLine "
                                    "tests it first.",
                                    "Extended infomax is solved by a quasi-Newton method (Ablin et al., 2018), not by "
                                    "EEGLAB's runica: the same likelihood, minutes faster.",
                                    "The spectrum takes 7 tapers weighted by how little they leak; BEAPP takes 3 and "
                                    "weights them anew at every frequency. Band power agrees within 6% at the "
                                    "median; one channel in one trial can differ up to 1.8 times.",
                                    "BEAPP's change of power over time (ERSP, dB) is the Time-frequency / ERD block, "
                                    "in %: add it after Epochs.",
                                    "Trials from 1 s before to 4 s after Cho et al. (2017)'s cue: set your own."]))
    *_, epochs, _spectrum = graph.chain(
        ("load", {"path": path, "condition": condition}),
        ("filter", {"low": 1.0, "high": 100.0, "notch": 0.0, "design": "fir"}), ("line_noise", {"mains": 60.0}),
        ("ica", dict(MARA_ICA)), "reference", ("epochs", {"tmin": CUE - 1.0, "tmax": CUE + 4.0}), "multitaper")
    phase = graph.add("itpc", {"channels": []})
    graph.connect(epochs, "epochs", phase, "epochs")
    return _cleaning(graph)


#: title -> builder(path="", condition=...): recordings or trials cleaned, for any analysis after them.
#: They end in clean data, not in a score, so Compare does not offer them.
CLEANING = {"Bigdely-Shamlo 2015 · PREP": prep, "Nolan 2010 · FASTER": faster,
            "Gabard-Durnam 2018 · HAPPE": happe, "Levin 2018 · BEAPP": beapp}

#: title -> builder(path="", condition=...), as templates.TEMPLATES
LIBRARY = {"Barachant 2012 · MDRM (Riemannian MDM)": mdrm,
           "Lotte & Guan 2011 · TRCSP + LDA": trcsp_lda,
           "Ang 2012 · FBCSP-MIBIF-NBPW": fbcsp}


NO_CLEANING = "No cleaning"
#: Trials are cut this much longer on each side (s), band-passed on their own, and cut back: a filter's edge falls
#: outside what is analysed.
MARGIN = 0.5


def judged(title, like=None, mains=60.0):
    """A cleaning pipeline of CLEANING (or NO_CLEANING) followed by one and the same decoder, for Compare: each trial
    band-passed 8-30 Hz, CSP (6 filters), shrinkage LDA, 5 folds. Which cleaning serves decoding is then all that
    differs. like: a pipeline whose file, events, trial window and CSP filters to use, instead of Cho et al. (2017)'s
    and six filters."""
    csp = {"n_components": 6}
    load, cut, units = {}, {"tmin": CUE + WINDOW[0], "tmax": CUE + WINDOW[1]}, []
    if like is not None:
        csp = next((like.params(n) for n in like.sources("csp")), csp)
        for name in like.order():
            kind = like.nodes[name].type
            if kind == "load" and not load:
                load = like.params(name)
            elif kind == "units" and not units:
                units = [like.params(name)]
            elif kind == "epochs":
                cut = like.params(name)
                break
    start, end = cut["tmin"], cut["tmax"]
    cut = {**cut, "tmin": start - MARGIN, "tmax": end + MARGIN, "reject_uv": 0.0}
    if title == NO_CLEANING:
        graph = Graph(NO_CLEANING)
        last = graph.add("load")
    else:
        graph = CLEANING[title]()
        for name in [n for n in graph.nodes if graph.nodes[n].type in ("multitaper", "itpc")]:
            graph.remove(name)
        last = graph.order()[-1]
    first = graph.sources("load")[0]
    graph.set(first, **(load or {"condition": CHO2017_IMAGERY}))
    if units:
        unit = graph.add("units", units[0])
        wires = [w for w in graph.wires if w.source == first]
        for wire in wires:
            graph.connect(unit, "raw", wire.target, wire.input)
        graph.connect(first, "raw", unit, "raw")
        last = unit if last == first else last
    for name, node in list(graph.nodes.items()):
        if node.type == "line_noise":
            graph.set(name, mains=mains)
        elif node.type == "filter" and graph.params(name)["notch"]:
            graph.set(name, notch=mains)
        elif node.type == "epochs":
            graph.set(name, **cut)
        elif node.type == "baseline":
            graph.set(name, start=start - MARGIN, end=start)
    if not graph.sources("epochs"):
        trials = graph.add("epochs", cut)
        graph.connect(last, "raw", trials, "raw")
        last = trials
    band, window = graph.chain(("trial_filter", {"low": 8.0, "high": 30.0, "notch": 0.0}),
                               ("window", {"start": start, "end": end}))
    graph.connect(last, "epochs", band, "epochs")
    _, model = graph.chain(("csp", csp), "lda")
    cv = graph.add("cross_validate")
    graph.connect(window, "epochs", cv, "data")
    graph.connect(model, "model", cv, "model")
    graph.name = title.split(" · ")[-1]          # short: it heads a column in Compare
    graph.description = "{}, then for every method the same: trials band-passed 8-30 Hz, CSP, LDA.".format(
        "The recording as it is" if title == NO_CLEANING else "Cleaned as " + title)
    return graph.arrange()
