"""Extended infomax ICA, solved fast.

Extended infomax (Lee, Girolami & Sejnowski, 1999) looks for the unmixing under which the sources, each peaked or
flat, are most likely. Its usual solver walks there in small random steps and takes minutes for a recording; this one
goes down the same likelihood with a quasi-Newton method, an approximate Hessian preconditioning L-BFGS (Ablin,
Cardoso & Gramfort, 2018: "Picard"), written here from the paper.

Pure numpy - no Qt.
"""
from concurrent.futures import ThreadPoolExecutor
from os import cpu_count

import numpy as np

#: directions remembered by L-BFGS, the smallest curvature an approximate Hessian may have, steps tried on a line
MEMORY, LEAST_CURVATURE, TRIES = 7, 0.01, 10
#: a gradient below this: the sources stand still enough to say which are flat
SETTLED = 1e-2
#: samples it finds its way on
THINNED = 20000
#: samples measured at once
PIECE = 4096


def _part(x, w):
    """Sums over some samples of the sources w @ x: log cosh of each but for a constant, tanh² and (tanh y)², and
    tanh @ sources."""
    y = w @ x
    size = np.abs(y)
    small = np.exp(-2 * size)
    peaks = size.sum(axis=1) + np.log1p(small).sum(axis=1)
    tanh = np.copysign((1 - small) / (1 + small), y)
    cross = tanh @ y.T
    y *= tanh
    return peaks, np.einsum("ij,ij->i", tanh, tanh), np.einsum("ij,ij->i", y, y), cross


class _Sources:
    """What the likelihood of the sources w @ x and its slope are made of, summed over pieces small enough for the
    processor's cache, a few at a time."""

    def __init__(self, x, pool):
        self.pieces = [x[:, k:k + PIECE] for k in range(0, x.shape[1], PIECE)]
        self.count, self.spread, self.pool = x.shape[1], x @ x.T / x.shape[1], pool

    def at(self, w):
        parts = list(self.pool.map(_part, self.pieces, [w] * len(self.pieces)))
        peaks, tanh2, both2, cross = (sum(p) / self.count for p in zip(*parts))
        return peaks, tanh2, both2, cross, w @ self.spread @ w.T


def _loss(measured, kinds, w):
    """Minus the log likelihood per sample: peaked sources (kind 1) and flat ones (-1)."""
    sign, volume = np.linalg.slogdet(w)
    return float(np.sum(kinds * measured[0]) + np.trace(measured[4]) / 2) - volume if sign else np.inf


def _direction(gradient, curvature, memory):
    """The L-BFGS step, the approximate Hessian (`curvature`, two by two) solved in its middle. Its
    diagonal holds what is left after the 1."""
    q, used = gradient.copy(), []
    for step, change, rho in reversed(memory):
        a = rho * np.sum(step * q)
        q -= a * change
        used.append(a)
    # each pair (i, j), (j, i) of the approximate Hessian is [[h_ij, 1], [1, h_ji]]
    z = (curvature.T * q - q.T) / (curvature * curvature.T - 1)
    for (step, change, rho), a in zip(memory, reversed(used)):
        z += step * (a - rho * np.sum(change * z))
    return -z


def _descend(sources, w, tolerance, iterations):
    """The most likely unmixing, looked for from `w` on."""
    n = len(w)
    measured = sources.at(w)
    kinds, memory, before, loss = np.ones(n), [], None, None
    for _ in range(iterations):
        _peaks, tanh2, both2, cross, spread = measured
        power, flatter = np.diag(spread), 1 - tanh2
        gradient = kinds[:, None] * cross + spread - np.eye(n)
        if loss is None or np.abs(gradient).max() < SETTLED:
            # peaked or flat: which of the two densities makes this solution a stable one. Asked once the sources
            # stand still: on the way every one of them looks flat now and then, and would stay so
            now = kinds if loss is None else np.where(flatter * power - np.diag(cross) > 0, 1.0, -1.0)
            if loss is None or (now != kinds).any():
                kinds, memory, before = now, [], None
                loss = _loss(measured, kinds, w)
                gradient = kinds[:, None] * cross + spread - np.eye(n)
        if np.abs(gradient).max() < tolerance:
            break
        curvature = (kinds * flatter + 1)[:, None] * power[None, :]
        np.fill_diagonal(curvature, power + kinds * (power - both2))
        # keep every 2 × 2 block well above singular
        half, apart = (curvature + curvature.T) / 2, (curvature - curvature.T) / 2
        curvature += np.maximum(LEAST_CURVATURE - (half - np.sqrt(apart ** 2 + 1)), 0)
        if before is not None:
            step, old = before
            change = gradient - old
            along = np.sum(step * change)
            if along > 0:
                memory = (memory + [(step, change, 1 / along)])[-MEMORY:]
        found = False
        for steps in (memory, []):                  # when the remembered direction leads nowhere: the plain one
            direction, length = _direction(gradient, curvature, steps), 1.0
            for _try in range(TRIES):
                w_new = w + length * direction @ w
                measured_new = sources.at(w_new)
                loss_new = _loss(measured_new, kinds, w_new)
                found = loss_new < loss
                if found:
                    break
                length /= 2
            if found or not steps:
                break
            memory = []
        if not found:
            break                                   # as far down as rounding lets it see
        before = (length * direction, gradient)
        w, loss, measured = w_new, loss_new, measured_new
    return w


def extended_infomax(x, tolerance=1e-6, iterations=500, seed=42):
    """W, so that W @ x are the independent sources; `x`: whitened (rows × samples), one source per row.

    It starts from a rotation drawn with `seed` and finds its way on every nth sample (sources mixed at every moment
    alike are mixed alike in those), then goes the rest of it on all of them."""
    x = np.asarray(x, dtype=float)
    n, count = x.shape
    w = np.linalg.qr(np.random.default_rng(seed).normal(size=(n, n)))[0]
    thin = count // max(THINNED, 50 * n * n)
    with ThreadPoolExecutor(min(8, cpu_count() or 1)) as pool:
        if thin > 1:
            w = _descend(_Sources(np.ascontiguousarray(x[:, ::thin]), pool), w, 1e-4, iterations)
        return _descend(_Sources(x, pool), w, tolerance, iterations)
