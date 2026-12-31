"""MARA: which independent components are artifacts, as two experts would have called them (Winkler, Haufe &
Tangermann, 2011).

Six features of each component - how much current inside the head its map needs, the map's range, how lopsided its
signal is within 15 s, two that say how far its spectrum is from 1/f, and its power from 8 to 13 Hz - are compared by
linear discriminant analysis with those of 1290 components the experts judged (`mara_data`). The two features of the
map are computed anew for the channels a recording shares with those, as MARA.m does.

Written here from the authors' MATLAB code; tests/test_matlab.py compares it with what that code gives in MATLAB.
Pure numpy / SciPy - no Qt.
"""
from base64 import b85decode
from functools import lru_cache
import lzma

import numpy as np
from scipy import signal

from .mara_data import HEAD_CHANNELS, MAP_CHANNELS, PACKED

#: older names of four electrodes -> today's
OLD_NAMES = {"T3": "T7", "T4": "T8", "T5": "P7", "T6": "P8"}
#: Fewer channels than this in common with MARA's say too little about a map.
FEWEST_CHANNELS = 4
#: Its signals are judged in stretches this long (s).
STRETCH = 15
#: What the inverse of the head model is smoothed with, as in MARA.m.
SMOOTHING = 100.0


@lru_cache(maxsize=1)
def _learnt():
    """(maps: channels × components, four features × components, artifact 0 / brain 1, products of head channels)."""
    raw = lzma.decompress(b85decode(PACKED))
    n_maps, n_head = len(MAP_CHANNELS), len(HEAD_CHANNELS)
    lower = np.tril_indices(n_head)
    count = (len(raw) - lower[0].size * 8) // (n_maps * 2 + 4 * 4 + 1)
    edges = np.cumsum([0, n_maps * count * 2, 4 * count * 4, count, lower[0].size * 8])
    maps, features, kind, products = (np.frombuffer(raw[a:b], dtype) for a, b, dtype in
                                      zip(edges[:-1], edges[1:], ("<i2", "<f4", "u1", "<f8")))
    head = np.zeros((n_head, n_head))
    head[lower] = products
    head += np.tril(head, -1).T
    return maps.reshape(n_maps, count).astype(float), features.reshape(4, count).astype(float), kind, head


def _known(name):
    name = str(name).strip().upper()
    return OLD_NAMES.get(name, name)


def _map_features(maps, names):
    """(2 × components): log norm of the current each map needs, log range; `names`: the channels of its rows."""
    maps = maps / np.maximum(maps.std(axis=0, ddof=1), 1e-300)
    head = {n.upper(): k for k, n in enumerate(HEAD_CHANNELS)}
    rows = [k for k, n in enumerate(names) if _known(n) in head]
    places = [head[_known(names[k])] for k in rows]
    centre = np.eye(len(rows)) - 1.0 / len(rows)
    products = centre @ _learnt()[3][np.ix_(places, places)] @ centre
    values, vectors = np.linalg.eigh((products + products.T) / 2)
    # |L' inv(L L' + s) p| from L L' alone: its eigenvalues v give v / (v + s)² for each part of p
    weights = np.where(values < 1e-10, 0.0, values / (values + SMOOTHING) ** 2)
    parts = vectors.T @ (centre @ maps[rows])
    current = np.sqrt(np.sum(weights[:, None] * parts ** 2, axis=0))
    return np.log(np.maximum(np.stack([current, np.ptp(maps, axis=0)]), 1e-12))


def _curve(p, f):
    """MARA's 1/f curve (dB)."""
    with np.errstate(all="ignore"):                                   # a trial step can leave what numbers can hold
        return np.exp(p[0]) / f ** np.exp(p[1]) - p[2]


def _slopes(p, f, value):
    """How the curve moves with each parameter, by a small step forward in it."""
    out = np.empty((f.size, 3))
    for k in range(3):
        moved = p.copy()
        moved[k] += np.copysign(np.sqrt(np.finfo(float).eps) * max(abs(p[k]), 1.0), p[k])
        out[:, k] = (_curve(moved, f) - value) / (moved[k] - p[k])
    return out


def _within(hessian, gradient, radius):
    """The step of at most `radius` that lowers a quadratic most."""
    values, vectors = np.linalg.eigh(hessian)
    along = vectors.T @ gradient
    if values[0] > 0:
        step = -along / values
        if np.linalg.norm(step) <= 1.2 * radius:                      # a little past the edge is let through
            return vectors @ step
    low = max(0.0, -values[0])
    high = low + np.linalg.norm(along) / radius + 1e-12
    for _ in range(60):
        middle = (low + high) / 2
        if np.linalg.norm(along / (values + middle)) > radius:
            low = middle
        else:
            high = middle
    return vectors @ (-along / (values + high))


def _fitted(x, y):
    """The three parameters of `_curve` for the points (x, y), found as MATLAB's `lsqcurvefit` finds them in MARA.

    A spectrum that is no 1/f curve has no best fit: the squares go on falling, slower and slower, while the curve
    bends without end. Where the search stops is then part of the feature MARA learnt from, so another solver, however
    good, gives another component another probability (up to 0.3 apart). This is the subspace trust-region method of
    Branch, Coleman and Li (1999): steps in the plane of the Gauss-Newton step and the gradient, no longer than a
    radius that starts at 10, doubles after a good step and shrinks to a quarter after a bad one; 75 steps at most.
    """
    p, radius = np.array([4.0, -2.0, 54.0]), 10.0
    value = _curve(p, x)
    slopes, error = _slopes(p, x, value), value - y
    loss = error @ error
    for _ in range(75):
        gradient, hessian = slopes.T @ error, slopes.T @ slopes
        if np.abs(gradient).max() < 1e-4:
            break
        try:
            newton = np.linalg.solve(hessian, -gradient)
        except np.linalg.LinAlgError:
            newton = -gradient
        if not np.isfinite(newton).all() or not newton.any():
            newton = -gradient
        plane = (newton / np.linalg.norm(newton))[:, None]
        rest = gradient - plane[:, 0] * (plane[:, 0] @ gradient)
        if np.linalg.norm(rest) > 1e-12 * np.linalg.norm(gradient):
            plane = np.c_[plane, rest / np.linalg.norm(rest)]
        step = plane @ _within(plane.T @ hessian @ plane, plane.T @ gradient, radius)
        length = np.linalg.norm(step)
        value = _curve(p + step, x)
        new_error = value - y
        new_loss = new_error @ new_error
        promised = 2 * gradient @ step + step @ hessian @ step
        kept = (new_loss - loss) / promised if np.isfinite(new_loss) and promised < 0 else -1.0
        if kept >= 0.75 and length >= 0.9 * radius:
            radius *= 2
        elif kept <= 0.25:
            radius = min(length, radius) / 4
        change = loss - new_loss
        if np.isfinite(new_loss) and change > 0:
            p, error, loss = p + step, new_error, new_loss
            slopes = _slopes(p, x, value)
        if length < 1e-6 or (kept > 0.25 and abs(change) < 1e-6 * (1 + loss)):
            break
    return p


def _one_over_f(freqs, power):
    """(how fast the 1/f curve through six points of a spectrum in dB falls, log squared error of it at 8-15 Hz)."""
    def at(hz):
        return int(np.argmin(np.abs(freqs - hz)))
    low = at(5) + int(np.argmin(power[at(5):at(13) + 1]))
    high = at(33) + int(np.argmin(power[at(33):at(39) + 1]))
    points = [at(2), at(3), low, at(freqs[low] - 1), high, at(freqs[high] + 1)]
    p = _fitted(freqs[points], power[points])
    band = slice(at(8), at(15) + 1)
    return p[1], np.log(max(np.sum((_curve(p, freqs[band]) - power[band]) ** 2), 1e-12))


def _signal_features(sources, fs):
    """(4 × components): log mean |skewness| of 15 s stretches, 1/f's fall, mean dB at 8-13 Hz, 1/f's error."""
    from scipy.stats import skew
    # every nth sample, to 100-200 Hz, without a filter: as the components MARA learnt from were
    step = max(int(fs // 100), 1)
    rate = int(round(fs / step))
    x = sources[:, ::step]
    if rate < 80:
        raise ValueError("MARA reads the spectrum up to 40 Hz and needs a recording of 80 Hz or more")
    starts = range(1, x.shape[1] // rate - STRETCH + 1, STRETCH)
    if not len(starts):
        raise ValueError("MARA needs at least {} s of samples without gaps".format(STRETCH + 1))
    x = x / np.maximum(x.std(axis=1, ddof=1, keepdims=True), 1e-300)
    freqs, power = signal.welch(x, fs=rate, window=np.ones(rate), noverlap=rate // 2, detrend=False)
    power = 10 * np.log10(np.maximum(power * rate / 2, 1e-20))
    skewness = np.mean([np.abs(skew(x[:, s * rate - 1:(s + STRETCH) * rate], axis=1)) for s in starts], axis=0)
    alpha = power[:, [int(np.argmin(np.abs(freqs - hz))) for hz in range(8, 14)]].mean(axis=1)
    fall, error = np.array([_one_over_f(freqs, row) for row in power]).T
    return np.stack([np.log(np.maximum(skewness, 1e-12)), fall, alpha, error])


def artifact_probability(maps, sources, fs, names):
    """(each component's probability of being an artifact, the channels MARA knows). maps: (channels × components);
    sources: (components × samples)."""
    learnt, features, kind, _ = _learnt()
    rows = {n.upper(): k for k, n in enumerate(MAP_CHANNELS)}
    shared = [k for k, n in enumerate(names) if _known(n) in rows]
    if len(shared) < FEWEST_CHANNELS:
        raise ValueError("MARA judges a component by its map and needs at least {} channels with 10-20 names (Fz, C3, "
                         "...); it knows {} of these {}".format(FEWEST_CHANNELS, len(shared), len(names)))
    used = [_known(names[k]) for k in shared]
    # MARA.m puts the maps it learnt from in the order of the names in capitals, and the head's channels in the order of
    # the names as written (FC1, FCz, FT7, Fp1, Fz), and does not line the two up. Its verdicts are made with that.
    in_capitals = sorted(used)
    as_written = sorted(MAP_CHANNELS[rows[n]] for n in used)
    known = np.vstack([_map_features(learnt[[rows[n] for n in in_capitals]], as_written), features])
    new = np.vstack([_map_features(np.asarray(maps, dtype=float)[shared], used), _signal_features(sources, fs)])
    # linear discriminant analysis with a pooled covariance, both kinds as likely beforehand (MATLAB's `classify`)
    groups = [known[:, kind == k] for k in (0, 1)]
    means = [g.mean(axis=1) for g in groups]
    spread = sum((g - m[:, None]) @ (g - m[:, None]).T for g, m in zip(groups, means)) / (known.shape[1] - 2)
    weights = np.linalg.solve(spread, means[0] - means[1])
    score = weights @ (new - (means[0] + means[1])[:, None] / 2)
    return 1 / (1 + np.exp(-np.clip(score, -500, 500))), [names[k] for k in shared]
