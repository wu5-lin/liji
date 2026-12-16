"""Local transverse widths from the native pixel grid. Coordinates are image edges."""
from dataclasses import dataclass, replace
from math import ceil, dist, isfinite

import numpy as np

from measurements import Measurement


@dataclass(frozen=True)
class Section:
    offset: float
    search: tuple
    edges: tuple = ()
    levels: tuple = ()  # start background, centre, end background
    thresholds: tuple = ()
    reason: str = ""

    @property
    def width(self):
        return dist(*self.edges) if self.edges else None


@dataclass(frozen=True)
class Width(Measurement):
    sections: tuple
    bit_depth: int
    trace: tuple
    accepted: int
    sd: float | None

    @property
    def center(self):
        return self.sections[len(self.sections) // 2]


def _sample(gray, x, y):
    # The centre of pixel [0, 0] is scene position (0.5, 0.5).
    x, y = x - 0.5, y - 0.5
    i, j = x.astype(np.intp), y.astype(np.intp)
    right = np.minimum(i + 1, gray.shape[1] - 1)
    below = np.minimum(j + 1, gray.shape[0] - 1)
    fx, fy = x - i, y - j
    top = (1 - fx) * gray[j, i] + fx * gray[j, right]
    bottom = (1 - fx) * gray[below, i] + fx * gray[below, right]
    return (1 - fy) * top + fy * bottom


def _crossing(values, level):
    """Distance in sample intervals, from a background end toward the centre."""
    inside = values > level if values[-1] > level else values < level
    if inside[0] or not inside[-1] or np.count_nonzero(inside[1:] != inside[:-1]) != 1:
        return None
    k = int(np.argmax(inside))
    # A flat segment at exactly half contrast has no unique crossing.
    if k > 1 and values[k - 1] == values[k - 2] == level:
        return None
    return k - 1 + (level - values[k - 1]) / (values[k] - values[k - 1])


def _section(gray, section, polarity):
    (x, y), (u, v) = section.search
    h, w = gray.shape
    if not all(0.5 <= a <= w - 0.5 and 0.5 <= b <= h - 0.5 for a, b in section.search):
        return replace(section, reason="outside"), ()
    length = dist(*section.search)
    half = ceil(length * 2)
    n = 2 * half
    signal = _sample(gray, np.linspace(x, u, n + 1), np.linspace(y, v, n + 1))
    margin = int(2 * n / length) + 1
    radius = int(0.5 * n / length)
    windows = signal[:margin], signal[half-radius:half+radius+1], signal[-margin:]
    a, middle, b = (float(np.median(window)) for window in windows)
    cuts = (a + middle) / 2, (b + middle) / 2
    section = replace(section, levels=(a, middle, b), thresholds=cuts)
    if (middle - a) * (middle - b) <= 0:
        return replace(section, reason="no_band"), ()
    if polarity and (middle - a) * polarity < 0:
        return replace(section, reason="polarity"), ()
    for window, background in ((windows[0], a), (windows[2], b)):
        if abs(middle - background) < max(4.0, 4 * float(np.std(window))):
            return replace(section, reason="contrast"), ()
        if (signal[half] - (middle + background) / 2) * (middle - background) <= 0:
            return replace(section, reason="ambiguous"), ()
    left = _crossing(signal[:half+1], cuts[0])
    right = _crossing(signal[half:][::-1], cuts[1])
    if left is None or right is None:
        return replace(section, reason="ambiguous"), ()
    if min(left, right) * length / n <= 2 or (n - left - right) * length / n < 2:
        return replace(section, reason="unresolved"), ()

    def point(k):
        return float(x + (u - x) * k / n), float(y + (v - y) * k / n)

    edges = point(left), point(n - right)
    return replace(section, edges=edges), signal


def measure_width(gray, start, end, count=5, spacing=4):
    """Use the middle section as the anchor. Never substitute a rejected width."""
    if gray.ndim != 2 or gray.dtype not in (np.uint8, np.uint16):
        raise ValueError("gray")
    if count not in (1, 3, 5, 7, 9) or not isinstance(count, int) or not isfinite(spacing) or spacing <= 0:
        raise ValueError("settings")
    points = tuple((float(x), float(y)) for x, y in (start, end))
    length = dist(*points)
    if not isfinite(length) or length < 8:
        raise ValueError("short")
    center, signal = _section(gray, Section(0, points), None)
    if center.reason:
        raise ValueError(center.reason)
    polarity = center.levels[1] - center.levels[0]
    (x, y), (u, v) = points
    nx, ny = (y - v) / length, (u - x) / length
    sections = []
    for k in range(-(count // 2), count // 2 + 1):
        if k == 0:
            sections.append(center)
            continue
        offset = k * spacing
        search = tuple((a + nx * offset, b + ny * offset) for a, b in points)
        section, _ = _section(gray, Section(offset, search), polarity)
        sections.append(section)
    values = [s.width for s in sections if s.edges]
    sd = float(np.std(values, ddof=1)) if len(values) > 1 else None
    return Width("width", points, float(np.mean(values)), tuple(sections),
                 8 * gray.itemsize, tuple(map(float, signal)), len(values), sd)
