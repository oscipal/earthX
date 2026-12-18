"""Classes of a measure for the map: quantiles, natural breaks, equal intervals (A21b, plan §6.1).

The core computes the classes, the browser only paints them (plan §6.1, §6.6). One :class:`ClassSet` per measure and
method, over **all periods together**, so that the legend does not change when the period does. Five classes by default.

* **Quantiles** (the default): about as many areas in each class.
* **Natural breaks** (Fisher-Jenks): breaks in the gaps of the data. Exact up to :data:`JENKS_EXACT` distinct values; above
  that the distinct values are cut into that many groups of equal weight first and the breaks lie at their edges
  (``exact`` is then ``False``). Eleven thousand areas over fifty periods would otherwise cost ``n²`` steps.
* **Equal intervals:** the range divided evenly.

**Few values:** fewer distinct values than classes give one class per value. **Diverging** measures (negative and positive
values) get classes symmetric around 0: the method runs on the absolute values and its breaks are mirrored, an even
number of classes gets a break at 0, an odd one a middle class around it. The class of a value is the number of inner
breaks that are not above it (a value on a break belongs to the upper class). :func:`rounded_bounds` rounds the bounds
for display only; the assignment uses the exact ones.

Pure functions, no I/O (B9).
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

__all__ = ["JENKS_EXACT", "METHODS", "ClassSet", "classify", "rounded_bounds"]

METHODS = ("quantile", "natural", "equal")
JENKS_EXACT = 3000


@dataclass(frozen=True, slots=True)
class ClassSet:
    """``bounds`` are the lowest value, the inner breaks and the highest value; class ``i`` is
    ``bounds[i] <= value < bounds[i + 1]``, the last one closed. ``counts`` is the number of values in each class."""

    method: str
    bounds: tuple[float, ...]
    counts: tuple[int, ...]
    diverging: bool = False
    exact: bool = True

    @property
    def inner(self) -> tuple[float, ...]:
        return self.bounds[1:-1]

    def index(self, value: float) -> int:
        """The class of a value (a value on a break is in the upper class; one outside the bounds in the nearest)."""
        return int(np.searchsorted(np.asarray(self.inner), value, side="right"))


def _jenks(values: np.ndarray, weights: np.ndarray, classes: int) -> list[int]:
    """The start index of each class but the first, by Fisher's exact dynamic program over weighted distinct values."""
    count = len(values)
    centred = values - values.mean()
    weight = np.concatenate(([0.0], np.cumsum(weights)))
    total = np.concatenate(([0.0], np.cumsum(weights * centred)))
    squares = np.concatenate(([0.0], np.cumsum(weights * centred * centred)))
    best = np.full((classes + 1, count + 1), np.inf)
    cut = np.zeros((classes + 1, count + 1), dtype=np.int64)
    best[0, 0] = 0.0
    for group in range(1, classes + 1):
        for end in range(group, count + 1):
            start = np.arange(group - 1, end)
            mass = weight[end] - weight[start]
            spread = squares[end] - squares[start] - (total[end] - total[start]) ** 2 / mass
            candidate = best[group - 1, start] + spread
            where = int(np.argmin(candidate))
            best[group, end], cut[group, end] = candidate[where], start[where]
    starts: list[int] = []
    end = count
    for group in range(classes, 1, -1):
        end = int(cut[group, end])
        starts.append(end)
    return sorted(starts)


def _breaks(data: np.ndarray, method: str, classes: int) -> tuple[list[float], bool]:
    """The inner breaks of sorted data with more distinct values than classes, and whether they are exact."""
    low, high = float(data[0]), float(data[-1])
    if method == "equal":
        inner = list(np.linspace(low, high, classes + 1)[1:-1])
        exact = True
    elif method == "quantile":
        inner = list(np.quantile(data, [i / classes for i in range(1, classes)]))
        exact = True
    else:
        distinct, counts = np.unique(data, return_counts=True)
        exact = len(distinct) <= JENKS_EXACT
        if not exact:
            edges = np.searchsorted(np.cumsum(counts) / counts.sum(), np.linspace(0, 1, JENKS_EXACT + 1)[1:-1])
            starts = np.unique(np.concatenate(([0], edges)))
            groups = np.split(np.arange(len(distinct)), starts[1:])
            weights = np.array([counts[g].sum() for g in groups], dtype=float)
            values = np.array([np.average(distinct[g], weights=counts[g]) for g in groups])
            first = [distinct[g[0]] for g in groups]
            inner = [first[i] for i in _jenks(values, weights, classes)]
        else:
            inner = [float(distinct[i]) for i in _jenks(distinct, counts.astype(float), classes)]
    cleaned = sorted({float(value) for value in inner if low < value <= high})
    return cleaned, exact


def classify(values: Iterable[float], method: str = "quantile", classes: int = 5, *, diverging: bool | None = None) -> ClassSet:
    """The classes of the values (see the module text). ``diverging`` defaults to *negative and positive values*."""
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}")
    if classes < 2:
        raise ValueError("at least two classes")
    data = np.sort(np.asarray([float(value) for value in values], dtype=float))
    if len(data) == 0 or not np.isfinite(data).all():
        raise ValueError("values must be finite and not empty")
    distinct = np.unique(data)
    split = bool(data[0] < 0 < data[-1]) if diverging is None else diverging
    if len(distinct) <= classes:
        inner = [float(value) for value in distinct[1:]]
        bounds = (float(data[0]), *inner, float(data[-1]))
        return ClassSet(method, bounds, _counts(data, inner), diverging=split and len(distinct) > 1)
    exact = True
    if split and data[0] < 0 < data[-1]:
        half, exact = _breaks(np.sort(np.abs(data)), method, (classes + 1) // 2)
        mirrored = [-value for value in half] + ([0.0] if classes % 2 == 0 else []) + half
        inner = sorted({value for value in mirrored if data[0] < value <= data[-1]})
    else:
        split = False
        inner, exact = _breaks(data, method, classes)
    return ClassSet(method, (float(data[0]), *inner, float(data[-1])), _counts(data, inner), diverging=split, exact=exact)


def _counts(data: np.ndarray, inner: list[float]) -> tuple[int, ...]:
    return tuple(int(n) for n in np.bincount(np.searchsorted(np.asarray(inner), data, side="right"), minlength=len(inner) + 1))


def rounded_bounds(bounds: tuple[float, ...]) -> tuple[float, ...]:
    """The bounds for display: two significant digits of the range (plan §6.1), finer where two breaks would meet; the
    lowest rounds down, the highest up. The assignment of a value never uses them."""
    low, high = bounds[0], bounds[-1]
    if high <= low or len(bounds) < 3:
        return bounds
    base = math.floor(math.log10(high - low)) - 1
    for extra in range(4):
        step = 10.0 ** (base - extra)
        digits = max(0, -(base - extra))
        inner = [round(round(value / step) * step, digits) for value in bounds[1:-1]]
        if all(a < b for a, b in zip(inner, inner[1:], strict=False)) and inner[0] > low - step:
            return (round(math.floor(low / step) * step, digits), *inner, round(math.ceil(high / step) * step, digits))
    return bounds
