"""Cleaning a recording by rule: what the Line noise, Bad channels, Re-reference, ICA and Clean trials blocks
compute when a rule, not the user, says what is bad.

The rules are two published ones, written here from the papers' authors' code and checked in
tests/test_clean.py: PREP (Bigdely-Shamlo et al., 2015) and FASTER (Nolan et al., 2010).
Every decision comes back with its reason, for the result and the report.

Pure numpy / SciPy - no Qt.
"""
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import numpy as np
from scipy import signal
from scipy.interpolate import PchipInterpolator

from ..core.processing import finite_runs

# ----------------------------------------------------------------------
# mains
# ----------------------------------------------------------------------

#: The tapers' bandwidth (Hz) mains is fitted with, as CleanLine, PREP and PyPREP use.
TAPER_BANDWIDTH = 2.0
#: A run of samples shorter than this (s) is too short to tell mains from the signal around it: left as it is.
SHORTEST_FIT = 1.0


def remove_lines(x, fs, lines, width=0.0, window=10.0):
    """`x` (channels × samples, no gaps) minus sinusoids fitted at `lines` Hz.

    In windows of `window` s, half overlapping, the amplitude and phase at every frequency within `width` / 2
    of a line (`width` 0: 1/200 of the line's frequency; always the one nearest to it) are estimated with
    multitaper regression (Thomson, 1982), and the sinusoids are subtracted; Hann weights join the windows.
    MNE-Python's `notch_filter(method="spectrum_fit")` with the frequencies given, in one product per window
    instead of one transform per channel and taper.
    """
    x = np.asarray(x, dtype=float)
    n = x.shape[1]
    size = min(int(np.ceil(window * fs)), n)
    step = max(size - (size + 1) // 2, 1)
    starts = np.arange(0, n - size + 1, step)
    ramp = signal.get_window("hann", size, fftbins=size % 2 == 0)
    out = np.zeros_like(x)
    basis = {}
    for k, start in enumerate(starts):
        last = k == len(starts) - 1
        end = n if last else start + size
        length = end - start
        if length not in basis:
            basis[length] = _line_basis(length, fs, lines, width)
        project, waves = basis[length]
        part = x[:, start:end]
        fit = 2 * np.real(((part - part.mean(axis=1, keepdims=True)) @ project) @ waves)
        weight = np.ones(length)
        if k > 0:
            weight[:step] = ramp[:step]
        if not last:
            weight[step:] = ramp[step:]
        out[:, start:end] += weight * (part - fit)
    return out


def _line_basis(n, fs, lines, width):
    """(samples × frequencies, frequencies × samples): the products that give and draw the fitted sinusoids."""
    half = TAPER_BANDWIDTH * n / (2 * fs)
    count = max(int(2 * half), 1)
    tapers = signal.windows.dpss(n, half, count, sym=False, norm=2)[::2]        # the odd ones sum to nothing
    sums = tapers.sum(axis=1)
    taper = sums @ tapers / np.sum(sums ** 2)
    freqs = np.fft.rfftfreq(n, 1 / fs)[:-1]
    wanted = set()
    for line in lines:
        spread = (width or line / 200) / 2
        wanted.add(int(np.argmin(np.abs(freqs - line))))
        wanted.update(np.flatnonzero((freqs > line - spread) & (freqs < line + spread)).tolist())
    waves = np.exp(2j * np.pi * freqs[sorted(wanted)][:, None] * np.arange(n) / fs)
    return (taper * waves.conj()).T, waves


def subtract_mains(data, fs, mains=50.0, width=0.0, window=10.0):
    """`data` (channels × samples) without mains and its harmonics below Nyquist. Each run of samples without
    gaps is fitted on its own; missing samples stay missing, and runs under SHORTEST_FIT s stay as they are."""
    data = np.array(data, dtype=float)
    lines = np.arange(mains, fs / 2, mains) if mains > 0 else np.zeros(0)
    if not lines.size:
        return data
    finite = np.isfinite(data)
    masks, groups = np.unique(finite, axis=0, return_inverse=True)
    for g, mask in enumerate(masks):
        rows = np.flatnonzero(np.ravel(groups) == g)
        for start, end in finite_runs(mask):
            if end - start >= SHORTEST_FIT * fs:
                data[rows, start:end] = remove_lines(data[rows, start:end], fs, lines, width, window)
    return data


#: Mains stands out of the spectrum: its peak is this many times the power beside it, or more; it does not: less
#: than the second. Between the two nothing is said.
MAINS_CLEAR, MAINS_ABSENT = 10.0, 3.0


def mains_peak(data, fs, line):
    """How many times the power beside it a peak at `line` Hz has (median over at most 32 channels, in the middle
    minute of the longest stretch without gaps); nan when it cannot be told."""
    data = np.asarray(data, dtype=float)
    runs = list(finite_runs(np.isfinite(data).all(axis=0)))
    if not runs or line + 6 >= fs / 2:
        return np.nan
    start, end = max(runs, key=lambda run: run[1] - run[0])
    if end - start < 8 * fs:
        return np.nan
    start = max(start, (start + end) // 2 - int(30 * fs))
    rows = np.unique(np.linspace(0, len(data) - 1, min(len(data), 32)).astype(int))
    freqs, power = signal.welch(data[rows, start:min(end, start + int(60 * fs))], fs=fs, nperseg=int(2 * fs))
    away = np.abs(freqs - line)
    beside = np.median(power[:, (away >= 2) & (away <= 6)], axis=1)
    alive = beside > 0
    return float(np.median(power[alive][:, away <= 0.6].max(axis=1) / beside[alive])) if alive.any() else np.nan


def mains_elsewhere(data, fs, mains):
    """50 or 60 when the recording has mains there and none at `mains`, the other of the two; else 0."""
    other = {50.0: 60.0, 60.0: 50.0}.get(float(mains), 0.0)
    if other and mains_peak(data, fs, other) >= MAINS_CLEAR and mains_peak(data, fs, float(mains)) < MAINS_ABSENT:
        return other
    return 0.0


# ----------------------------------------------------------------------
# electrodes: what one channel would be, from the others
# ----------------------------------------------------------------------


@lru_cache(maxsize=8)
def _places(names, fitted=True):
    """(channels × 3): the channels `names` on a sphere of radius 1, from their standard 10-05 positions: on the
    sphere that fits them, or (not `fitted`) seen from the middle of the head's coordinates."""
    import mne
    montage = mne.channels.make_standard_montage("standard_1005")
    known = {n.casefold() for n in montage.ch_names}
    unplaced = [n for n in names if n.casefold() not in known]
    if unplaced:
        raise ValueError("Every channel's position is needed here, and {} {} not a 10-20/10-05 name; "
                         "drop the bad channels instead".format(", ".join(unplaced[:6]),
                                                                "is" if len(unplaced) == 1 else "are"))
    info = mne.create_info(list(names), 1000.0, "eeg")
    info.set_montage(montage, match_case=False, verbose="error")
    centre = mne.bem.fit_sphere_to_headshape(info, units="m", verbose="error")[1] if fitted else np.zeros(3)
    places = np.array([ch["loc"][:3] for ch in info["chs"]]) - centre
    return places / np.linalg.norm(places, axis=1, keepdims=True)


@lru_cache(maxsize=8)
def _splines(names, fitted=True):
    """The spherical splines' values between every two channels of `names` (Perrin et al., 1989; stiffness 4, 50
    Legendre terms), as MNE-Python computes them on the sphere that fits the channels, or (not `fitted`) as PyPREP
    predicts channels, from the middle of the head's coordinates."""
    from numpy.polynomial.legendre import legval
    places = _places(names, fitted)
    terms = [0.0] + [(2 * n + 1) / (n ** 4 * (n + 1) ** 4 * 4 * np.pi) for n in range(1, 51)]
    return legval(places @ places.T, terms)


def _from(sources, targets, g):
    """(targets × sources): what predicts each channel at `targets` from those at `sources`; `g`: `_splines`. A
    source predicted from itself and the rest comes out smoothed, not as it was."""
    system = np.ones((len(sources) + 1, len(sources) + 1))
    system[:-1, :-1] = g[np.ix_(sources, sources)] + 1e-5 * np.eye(len(sources))
    system[-1, -1] = 0.0
    return (np.hstack([g[np.ix_(targets, sources)], np.ones((len(targets), 1))]) @ np.linalg.pinv(system))[:, :-1]


def spline_weights(names, targets):
    """(targets × channels): each channel at the rows `targets` as a weighted sum of the others, what
    MNE-Python's `interpolate_bads` puts in its place. The weights of a target sum to 1."""
    targets = np.asarray(targets, dtype=int)
    sources = np.setdiff1d(np.arange(len(names)), targets)
    if sources.size < 3:
        raise ValueError("Interpolating needs at least three good channels around the bad ones")
    weights = np.zeros((targets.size, len(names)))
    weights[:, sources] = _from(sources, targets, _splines(tuple(names)))
    return weights


def rebuilt(x, names, bad):
    """`x` (channels × samples) with the channels `bad` interpolated from the others; the rest untouched."""
    names = list(names)
    rows = [k for k, n in enumerate(names) if n in set(bad)]
    if not rows:
        return x
    weights = spline_weights(names, rows)
    sources = np.setdiff1d(np.arange(len(names)), rows)
    out = np.array(x, dtype=float)
    out[rows] = weights[:, sources] @ out[sources]
    return out


# ----------------------------------------------------------------------
# bad channels: PREP's criteria
# ----------------------------------------------------------------------

#: Robust spreads read as standard deviations of normal data: 0.7413 × the interquartile range, 1.4826 × the
#: median absolute deviation.
IQR_TO_SD, MAD_TO_SD = 0.7413, 1.4826
#: A signal that moves less than this (µV) is flat.
FLAT_UV = 1e-9
#: PREP's defaults: robust z of amplitude and of high-frequency noise; correlation with the other channels and the
#: share of 1 s windows it may fail in; RANSAC's samples, share of channels in each, correlation, share of 5 s
#: windows it may fail in.
PREP_Z = 5.0
CORRELATION, CORRELATION_WINDOW, CORRELATION_BAD = 0.4, 1.0, 0.01
RANSAC_SAMPLES, RANSAC_SHARE, RANSAC_CORRELATION, RANSAC_WINDOW, RANSAC_BAD = 50, 0.25, 0.75, 5.0, 0.4
#: With fewer channels than this a healthy one far from the rest often fails the correlation criterion. On nine people
#: of Cho2017, channels that pass among all 64 were found bad 42% of the time among 8, 22% among 16, 4% among 32.
DENSE = 32
#: The robust reference looks for bad channels at most this many times more.
REFERENCE_ROUNDS = 4


def _mad(x, axis=None):
    return np.median(np.abs(x - np.median(x, axis=axis, keepdims=True)), axis=axis)


def _quantile(x, q, axis):
    """MATLAB's quantile (Hyndman & Fan's fifth kind), which PREP's thresholds were set with."""
    return np.quantile(x, q, axis=axis, method="hazen")


def _iqr(x, axis):
    low, high = _quantile(x, [0.25, 0.75], axis)
    return high - low


def _robust_z(values, spread):
    """How many `spread`s from the median; 0 at the median even when nothing spreads."""
    away = values - np.median(values)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(away == 0, 0.0, away / spread)


def present(data):
    """(samples any channel has, channels missing or flat in them: {row: reason}): gaps every channel shares
    (samples the amplifier lost) are nobody's fault, a channel missing where others are not is bad."""
    there = np.isfinite(data).any(axis=0)
    x = data[:, there]
    reasons = {}
    for row, values in enumerate(x):
        if not np.isfinite(values).all():
            reasons[row] = "missing samples"
        elif not values.size or _mad(values) < FLAT_UV or np.std(values) < FLAT_UV:
            reasons[row] = "flat"
    return there, reasons


def drift_free(data, there, fs):
    """`data` at the samples `there`, high-passed at 1 Hz run by run (only to judge channels by: PREP decides
    on such a copy and gives the recording back with its drift). A run too short for the filter: its mean off."""
    import mne
    parts = []
    for start, end in finite_runs(there):
        run = data[:, start:end] - data[:, start:end].mean(axis=1, keepdims=True)
        if end - start > 3.5 * fs:
            run = mne.filter.filter_data(run, fs, 1.0, None, verbose="error")
        parts.append(run)
    return np.hstack(parts)


#: PREP's low-pass has this many samples on each side; it runs forwards and backwards.
LOWPASS_HALF = 50


def _below_50(x, fs):
    """`x` without what lies above 45-50 Hz: what channels are compared by. At 100 Hz or less, `x`.

    PREP's own filter (order 100, by frequency sampling with a Hamming window, zero phase), not a steeper one: the
    high-frequency noise it lets through is what its threshold was set with."""
    if fs <= 100:
        return x
    edges = np.round(512 * np.array([0, 90 / fs, 100 / fs, 1]))
    gains = PchipInterpolator(edges, [1.0, 1.0, 0.0, 0.0])(np.arange(513))
    taps = np.roll(np.fft.irfft(gains), LOWPASS_HALF)[:2 * LOWPASS_HALF + 1] * np.hamming(2 * LOWPASS_HALF + 1)
    twice = np.convolve(taps, taps[::-1])
    pad = min(6 * LOWPASS_HALF + 3, x.shape[1] - 1)
    out = np.empty_like(x)
    for row, values in enumerate(x):
        # continued at both ends by its own mirror image through the end point, as `filtfilt` does
        longer = np.r_[2 * values[0] - values[pad:0:-1], values, 2 * values[-1] - values[-2:-pad - 2:-1]]
        out[row] = signal.oaconvolve(longer, twice, "same")[pad:pad + values.size]
    return out


class PrepJudge:
    """PREP's bad channel criteria (Bigdely-Shamlo et al., 2015) on one recording: PyPREP's numbers, except that a
    dropout is looked for in the signal as recorded.

    `x`: the usable channels, drift-free, without gaps; `still`: the same samples as recorded, where a dropout
    is still flat; `seed`: of the random draws, the same at every `judge`, so a run repeats. `judge(minus)` gives
    {channel: [reasons]} for the signal with `minus` subtracted: the robust reference asks again for every
    reference it tries, and the filters, being linear, run once.
    """

    def __init__(self, x, still, fs, names, seed=42):
        self.x, self.fs, self.names, self.seed = x, fs, list(names), seed
        self.low = _below_50(x, fs)
        size = int(CORRELATION_WINDOW * fs)
        self.windows = [(k - 1, k - 1 + size) for k in range(1, x.shape[1] - size, size)]
        self.flat = np.array([_mad(still[:, a:b], axis=1) < FLAT_UV for a, b in self.windows]).reshape(-1, len(x))
        #: why a check was not made, in words
        self.skipped = []
        #: {check: one number per channel}: what the last `judge` compared with its thresholds
        self.measures = {}
        # whole-factor thinning for RANSAC, above twice the highest frequency the low-pass leaves in `low` (its
        # slope widens with the rate), so the correlations stay
        self.thin = max(int(fs // (95 + 0.04 * fs)), 1) if fs > 100 else 1

    def _low_reference(self, minus):
        return _below_50(minus[None, :], self.fs)[0] if np.any(minus) else minus

    def judge(self, minus=None, rows=None):
        """{channel: [reasons]}; `minus` is taken from the channels `rows` (None: all)."""
        x, low = self.x, self.low
        if minus is not None:
            rows = np.arange(len(x)) if rows is None else np.asarray(rows, dtype=int)
            x, low = x.copy(), low.copy()
            x[rows] -= minus
            low[rows] -= self._low_reference(minus)
        reasons = {}

        def blame(row, reason):
            reasons.setdefault(self.names[row], []).append(reason)

        amplitude = _iqr(x, 1) * IQR_TO_SD
        deviation = _robust_z(amplitude, _iqr(amplitude, 0) * IQR_TO_SD)
        for row in np.flatnonzero(np.abs(deviation) > PREP_Z):
            blame(row, "amplitude too {} (z {:.1f})".format("high" if deviation[row] > 0 else "low", deviation[row]))
        apart = set(np.flatnonzero(np.abs(deviation) > PREP_Z).tolist())
        self.measures = {"deviation": deviation}
        noisy = set()
        if self.fs > 100:
            with np.errstate(divide="ignore", invalid="ignore"):
                noise = _mad(x - low, axis=1) / _mad(low, axis=1)
            z = _robust_z(noise, _mad(noise) * MAD_TO_SD)
            self.measures["noise"] = z
            for row in np.flatnonzero(z > PREP_Z):
                blame(row, "high-frequency noise (z {:.1f})".format(z[row]))
                noisy.add(int(row))
        if self.windows:
            best = np.array([self._best_correlation(low[:, a:b], flat)
                             for (a, b), flat in zip(self.windows, self.flat)])
            alone = (best < CORRELATION).mean(axis=0)
            gone = self.flat.mean(axis=0)
            self.measures.update(correlation=alone, dropout=gone)
            for row in range(len(x)):
                if gone[row] > CORRELATION_BAD:
                    blame(row, "drops out ({:.0%} of the time)".format(gone[row]))
                    apart.add(row)
                elif alone[row] > CORRELATION_BAD:
                    blame(row, "low correlation with the others ({:.0%} of the time)".format(alone[row]))
                    apart.add(row)
                if alone[row] > CORRELATION_BAD and row in noisy:
                    reasons[self.names[row]].append(LOW_SNR)
        for row, share in self._unpredicted(low, sorted(apart)):
            blame(row, "not predicted by the others ({:.0%} of the time)".format(share))
        return reasons

    @staticmethod
    def _best_correlation(window, flat):
        """Each channel's 98th percentile of |r| with the channels of a window (its own counted 0, as PREP
        does); 0 where it is flat, 1 (not judged) when there is nothing to compare with."""
        best = np.ones(len(window))
        best[flat] = 0.0
        live = np.flatnonzero(~flat & (_mad(window, axis=1) > 0))
        if live.size > 1:
            r = np.abs(np.corrcoef(window[live]))
            np.fill_diagonal(r, 0.0)
            best[live] = _quantile(r, 0.98, 0)
        return best

    def _unpredicted(self, low, apart):
        """[(row, share of windows)] of channels the others do not predict (RANSAC): in each 5 s window the
        median of 50 predictions, each from a random quarter of the channels, must follow the channel."""
        self.skipped = []
        count = int(np.around(RANSAC_SHARE * len(low)))
        good = [k for k in range(len(low)) if k not in set(apart)]
        size = int(RANSAC_WINDOW * self.fs)
        starts = [a // self.thin for a in range(0, low.shape[1] - size, size)]
        low, size = low[:, ::self.thin], size // self.thin
        if count <= 3:
            self.skipped = ["prediction from the other channels needs 14 channels, there are {}".format(len(low))]
        elif len(good) < count + 1:
            self.skipped = ["prediction from the other channels: too few good channels ({})".format(len(good))]
        elif not len(starts):
            self.skipped = ["prediction from the other channels needs more than {:g} s".format(RANSAC_WINDOW)]
        if self.skipped:
            return []
        rng = np.random.RandomState(self.seed)
        try:
            g = _splines(tuple(self.names), fitted=False)[np.ix_(good, good)]
        except ValueError as exc:
            self.skipped = ["prediction from the other channels: {}".format(str(exc).split(";")[0])]
            return []
        predict = np.zeros((RANSAC_SAMPLES, len(good), len(good)))
        for sample in predict:
            left = list(range(len(good)))
            chosen = [left.pop(round((len(left) - 1) * draw)) for draw in rng.rand(count)]
            sample[:, chosen] = _from(chosen, range(len(good)), g)

        def unlike(a):
            """Which channels the prediction does not follow in the window from sample `a`."""
            window = low[good, a:a + size]
            predicted = np.median(predict @ window, axis=0)
            here, there = (v - v.mean(axis=1, keepdims=True) for v in (window, predicted))
            with np.errstate(divide="ignore", invalid="ignore"):
                r = (here * there).sum(axis=1) / np.sqrt((here ** 2).sum(axis=1) * (there ** 2).sum(axis=1))
            return ~(r >= RANSAC_CORRELATION)

        # the medians take the time, and NumPy lets other threads run meanwhile
        with ThreadPoolExecutor(max_workers=4) as pool:
            share = np.mean(list(pool.map(unlike, starts)), axis=0)
        self.measures["prediction"] = np.zeros(len(low))
        self.measures["prediction"][good] = share
        return [(good[k], share[k]) for k in np.flatnonzero(share > RANSAC_BAD)]


#: Noisy and unlike every other channel: nothing of the brain is left in it.
LOW_SNR = "nothing but noise"


def _prep(data, fs, names, seed):
    """(reasons of the channels that cannot be used at all, the judge of the rest, their rows)."""
    there, reasons = present(data)
    reasons = {names[row]: [reason] for row, reason in reasons.items()}
    rows = [k for k, n in enumerate(names) if n not in reasons]
    if len(rows) < 3:
        raise ValueError("Only {} channels have a signal: too few to judge channels by each other".format(len(rows)))
    judge = PrepJudge(drift_free(data[rows], there, fs), data[rows][:, there], fs, [names[k] for k in rows], seed)
    return reasons, judge, rows


def prep_bad_channels(data, fs, names, seed=42):
    """({channel: [reasons]}, [checks not made]) by PREP's criteria, on the recording's own reference."""
    names = list(names)
    reasons, judge, _ = _prep(data, fs, names, seed)
    reasons.update(judge.judge())
    return {n: reasons[n] for n in names if n in reasons}, judge.skipped


def robust_average(data, fs, names, seed=42):
    """(data average-referenced with its bad channels interpolated, {channel: [reasons]}, [checks not made]).

    One bad channel in a common average spoils every channel, and which channels are bad depends on the
    reference. PREP's way out (Bigdely-Shamlo et al., 2015): start from the median of the channels, find the bad
    ones, average again with them interpolated, until no new one is found; then find them once more on the
    referenced signal, interpolate those, and take the average of the result.
    """
    names = list(names)
    unusable, judge, rows = _prep(data, fs, names, seed)
    first = judge.judge()
    noise = [n for n, why in first.items() if LOW_SNR in why]
    base = [k for k, n in enumerate(judge.names) if n not in noise]
    if len(base) < 3:
        raise ValueError("Only {} channels look like EEG: too few for a robust average".format(len(base)))

    def average(bad, over):
        """The mean of the channels `over` once `bad` (and what has no signal) is interpolated from the rest."""
        rows_bad = [k for k, n in enumerate(names) if n in bad or n in unusable]
        whole = np.eye(len(names))
        if rows_bad:
            whole[rows_bad] = spline_weights(names, rows_bad)
        return whole[over].mean(axis=0)[rows] @ judge.x

    reference = np.median(judge.x[base], axis=0)
    bad, before = set(), None
    for turn in range(REFERENCE_ROUNDS + 2):
        bad |= set(judge.judge(reference, base))
        _enough(names, bad | set(unusable))
        if turn > 0 and (bad == before or not bad) or turn > REFERENCE_ROUNDS:
            break
        before = set(bad)
        reference = average(bad, [rows[k] for k in base])
    reference = average(bad, np.arange(len(names)))
    reasons = {**unusable, **{n: first[n] for n in noise}}
    for name, why in judge.judge(reference).items():
        reasons.setdefault(name, why)
    _enough(names, reasons)
    out = rebuilt(data, names, reasons)
    # splines keep a constant a constant, so the references tried above are gone from the average below
    return out - out.mean(axis=0), {n: reasons[n] for n in names if n in reasons}, judge.skipped


def _enough(names, bad):
    if len(names) - len(bad) < 3:
        raise ValueError("{} of {} channels look bad: too few are left to rebuild them from".format(
            len(bad), len(names)))


# ----------------------------------------------------------------------
# FASTER: whatever stands apart from the rest by |z| > 3
# ----------------------------------------------------------------------

#: FASTER's threshold, and the fewest values one of them can pass it among: no z exceeds (n - 1) / sqrt(n).
FASTER_Z = 3.0


def fewest(threshold):
    """The smallest n for which one value among n can lie more than `threshold` standard deviations out."""
    n = 2
    while (n - 1) / np.sqrt(n) <= threshold:
        n += 1
    return n


def outliers(measures, threshold=FASTER_Z):
    """{row: [reasons]} of the rows whose z passes `threshold` in any of `measures` {name: one value per row}."""
    reasons = {}
    for name, values in measures.items():
        values = np.asarray(values, dtype=float)
        spread = values.std(ddof=1) if values.size > 1 else 0.0
        if not spread > 0:
            continue
        z = (values - values.mean()) / spread
        for row in np.flatnonzero(np.abs(z) > threshold):
            reasons.setdefault(int(row), []).append("{} (z {:.1f})".format(name, z[row]))
    return reasons


def hurst(x):
    """Each row's Hurst exponent by dispersional analysis, as FASTER computes it: how the spread of the signal
    falls as neighbouring samples are averaged in pairs, again and again. White noise: 0.5."""
    x = np.atleast_2d(np.asarray(x, dtype=float))
    sizes, spreads, size = [], [], 1
    while x.shape[1] > 4:
        sizes.append(size)
        spreads.append(size * x.std(axis=1, ddof=1))
        half = x.shape[1] // 2
        x = (x[:, 0:2 * half:2] + x[:, 1:2 * half:2]) / 2
        size *= 2
    if len(sizes) < 2:
        raise ValueError("Too few samples for a Hurst exponent")
    with np.errstate(divide="ignore"):
        spreads = np.log(np.array(spreads))
    return np.polyfit(np.log(sizes), np.where(np.isfinite(spreads), spreads, 0.0), 1)[0]


def _without_distance(values, distance):
    """`values` (one per channel) minus the parabola that best says them from the channels' `distance`."""
    return values - np.polyval(np.polyfit(distance, values, 2), distance)


def faster_bad_channels(data, fs, names, threshold=FASTER_Z, reference=""):
    """({channel: [reasons]}, [checks that could not be made]) by FASTER's first step: mean |r| with the channels,
    variance, Hurst exponent.

    `reference`: the channel the recording is referenced to. Near it signals are small and unlike the rest, so |r|
    and variance are compared after what the distance to it explains is taken out; it is itself zero, and not bad.
    """
    names = list(names)
    there, missing = present(data)
    near = names.index(reference) if reference in names else None
    if near is not None and not np.any(np.nan_to_num(data[near])):
        missing.pop(near, None)
    else:
        near = None
    skipped = []
    distance = None
    if near is None:
        skipped.append("distance to the reference (it needs Re-reference to one channel, such as Fz, before this)")
    else:
        try:
            x, y, up = _places(tuple(names)).T
            # as a map of the head seen from above shows it: angle from the top, and direction
            angle, turn = np.arccos(np.clip(up, -1, 1)), np.arctan2(y, x)
            distance = np.sqrt(np.maximum(angle ** 2 + angle[near] ** 2
                                          - 2 * angle * angle[near] * np.cos(turn - turn[near]), 0))
        except ValueError as exc:
            skipped.append("distance to the reference: {}".format(str(exc).split(";")[0]))
    reasons = {names[row]: [reason] for row, reason in missing.items()}
    rows = [k for k in range(len(names)) if k not in missing]
    if len(rows) < fewest(threshold):
        raise ValueError("FASTER's rule compares each channel with the rest and needs at least {} channels with a "
                         "signal; there are {}. Use PREP criteria, or name the bad channels".format(
                             fewest(threshold), len(rows)))
    x = data[rows][:, there]
    alive = np.array([row != near for row in rows])
    # the reference has no correlation and no Hurst exponent of its own: the channels' mean stands in for both
    alike, rough = np.empty(len(rows)), np.empty(len(rows))
    alike[alive], rough[alive] = np.abs(np.corrcoef(x[alive])).mean(axis=1), hurst(x[alive])
    alike[~alive], rough[~alive] = alike[alive].mean(), rough[alive].mean()
    spread = x.var(axis=1, ddof=1)
    if distance is not None:
        alike, spread = (_without_distance(v, distance[rows]) for v in (alike, spread))
    found = outliers({"correlation with the others": alike, "variance": spread, "Hurst exponent": rough}, threshold)
    reasons.update({names[rows[k]]: why for k, why in found.items() if rows[k] != near})
    return {n: reasons[n] for n in names if n in reasons}, skipped


def spectrum_bad_channels(data, fs, names, band=(1.0, 125.0), threshold=FASTER_Z, passes=2):
    """({channel: [reasons]}, [checks that could not be made]) by HAPPE's step: a channel whose power spectrum (dB)
    lies beyond `threshold` standard deviations from the other channels' at any frequency of `band`; looked for
    `passes` times, each time among the channels still good. As EEGLAB 14's `pop_rejchan` measures it, on which the
    channels found depend: windows of 1 s side by side (Hamming, MATLAB's `pwelch`), and no frequencies past the
    point where a low-pass has left nothing (a mean below -20 dB)."""
    names = list(names)
    there, missing = present(data)
    reasons = {names[row]: [reason] for row, reason in missing.items()}
    rows = [k for k in range(len(names)) if k not in missing]
    if len(rows) < fewest(threshold):
        raise ValueError("HAPPE's rule compares each channel with the rest and needs at least {} channels with a "
                         "signal; there are {}. Use PREP criteria, or name the bad channels".format(
                             fewest(threshold), len(rows)))
    x = data[rows][:, there]
    size = min(int(round(fs)), x.shape[1])
    freqs, power = signal.welch(x, fs=fs, window=signal.get_window("hamming", size, fftbins=False), noverlap=0,
                                detrend=False)
    first, last = (int(np.abs(freqs - edge).argmin()) for edge in band)
    freqs, power = freqs[first:last + 1], power[:, first:last + 1]
    decibels = 10 * np.log10(np.maximum(power, 1e-20))
    good = np.arange(len(rows))
    for _ in range(passes):
        if len(good) < fewest(threshold):
            break
        levels = decibels[good]
        faded = np.flatnonzero(levels.mean(axis=0) < -20)
        if faded.size and faded[0] > 10:
            levels = levels[:, :faded[0] - 10]
        spread = levels.std(axis=0, ddof=1)
        z = (levels - levels.mean(axis=0)) / np.where(spread > 1e-12, spread, np.inf)
        far = np.abs(z).max(axis=1) > threshold
        for k in np.flatnonzero(far):
            worst = int(np.abs(z[k]).argmax())
            reasons[names[rows[good[k]]]] = ["power at {:g} Hz (z {:.1f})".format(freqs[worst], z[k, worst])]
        good = good[~far]
    return {n: reasons[n] for n in names if n in reasons}, []


def _slope(x, fs, low, high):
    """Mean step (dB per Hz) of each row's power spectrum from `low` to `high` Hz, or None when they hold fewer
    than two bins of 1 Hz. The spectrum is the one MATLAB's `pwelch` gives FASTER: eight half-overlapping Hamming
    windows over the whole signal, read at every 1 Hz."""
    bins = int(round(fs))
    freqs = np.arange(bins // 2 + 1) * fs / bins
    inside = np.flatnonzero((freqs >= low) & (freqs <= high))
    size = int(x.shape[1] / 4.5)
    if inside.size < 2 or size < 2:
        return None
    first, last = inside[0], inside[-1]
    wave = np.exp(-2j * np.pi * np.outer(np.arange(size), [first, last]) / bins) * np.hamming(size)[:, None]
    power = sum(np.abs(x[:, start:start + size] @ wave) ** 2
                for start in range(0, x.shape[1] - size + 1, size - size // 2))
    decibels = 10 * np.log10(power + 1e-300)
    return (decibels[:, 1] - decibels[:, 0]) / (last - first)


def faster_components(sources, maps, fs, lowpass=40.0, eog=None, threshold=FASTER_Z):
    """{component: [reasons]} by FASTER's third step.

    sources: (components × samples); maps: (channels × components). Median gradient, the spectrum's slope within
    5 Hz of the low-pass (white noise is cut off there, the brain's rhythms have already faded; `lowpass` 0: not
    used), the map's kurtosis (one electrode alone), the Hurst exponent, and the largest |r| with the EOG channels.
    """
    from scipy.stats import kurtosis
    count = len(sources)
    if count < fewest(threshold):
        raise ValueError("FASTER's rule compares each component with the rest and needs at least {} components; "
                         "there are {}. Remove by the EOG channels, or name the components".format(
                             fewest(threshold), count))
    measures = {"median gradient": np.median(np.diff(sources, axis=1), axis=1)}
    if lowpass > 0:
        slope = _slope(sources, fs, lowpass - 5, lowpass + 5)
        if slope is not None:
            measures["spectral slope"] = slope
    measures["map of few electrodes"] = kurtosis(maps, axis=0)
    measures["Hurst exponent"] = hurst(sources)
    if eog is not None and len(eog):
        r = np.corrcoef(np.vstack([sources, eog]))[:count, count:]
        measures["correlation with EOG"] = np.abs(r).max(axis=1)
    return outliers(measures, threshold)


def faster_trials(data, threshold=FASTER_Z):
    """{trial: [reasons]} by FASTER's second step, over `data` (trials × channels × samples): the channels' mean
    |distance| from their averages over all trials, mean variance, mean amplitude range."""
    means = data.mean(axis=2)
    return outliers({"deviation": np.abs(means - means.mean(axis=0)).mean(axis=1),
                     "variance": data.var(axis=2, ddof=1).mean(axis=1),
                     "amplitude range": np.ptp(data, axis=2).mean(axis=1)}, threshold)


def faster_channels_in_trials(data, threshold=FASTER_Z):
    """[{channel row: [reasons]}] per trial by FASTER's fourth step: channels unlike the others in that trial by
    median gradient, variance, amplitude range or distance from their own average over all trials."""
    average = data.mean(axis=(0, 2))
    return [outliers({"median gradient": np.median(np.diff(trial, axis=1), axis=1),
                      "variance": trial.var(axis=1, ddof=1), "amplitude range": np.ptp(trial, axis=1),
                      "deviation": np.abs(trial.mean(axis=1) - average)}, threshold) for trial in data]
