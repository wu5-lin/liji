"""Two-dimensional geometry in the original image or panel coordinate system."""
from dataclasses import dataclass
from math import atan2, degrees, dist, fsum, isfinite


def _cross(a, b, c):
    return (b[0]-a[0]) * (c[1]-a[1]) - (b[1]-a[1]) * (c[0]-a[0])


def _intersects(a, b, c, d):
    for i in (0, 1):
        if max(min(a[i], b[i]), min(c[i], d[i])) > min(max(a[i], b[i]), max(c[i], d[i])):
            return False
    return (_cross(a, b, c) * _cross(a, b, d) <= 0 and
            _cross(c, d, a) * _cross(c, d, b) <= 0)


def _area(points):
    # Reject crossings, non-adjacent touches and backtracking along the same edge.
    edges = list(zip(points, points[1:] + points[:1]))
    for i, (a, b) in enumerate(edges):
        prev = points[i-1]
        if _cross(prev, a, b) == 0 and sum((prev[k]-a[k]) * (b[k]-a[k]) for k in (0, 1)) > 0:
            raise ValueError("overlap")
        for j in range(i + 2, len(edges)):
            if i == 0 and j == len(edges)-1:
                continue
            if _intersects(a, b, *edges[j]):
                raise ValueError("crossing")
    area = abs(fsum(_cross(points[0], a, b) for a, b in edges)) / 2
    if not area:
        raise ValueError("zero area")
    return area


@dataclass(frozen=True)
class Measurement:
    kind: str
    points: tuple
    raw: float  # px, px² or degrees

    @classmethod
    def make(cls, kind, points):
        pts = tuple((float(x), float(y)) for x, y in points)
        if len(set(pts)) != len(pts) or not all(isfinite(v) for p in pts for v in p):
            raise ValueError("invalid or duplicate points")
        if kind == "length" and len(pts) == 2:
            value = dist(*pts)
        elif kind == "angle" and len(pts) == 3:
            a, vertex, b = pts
            dot = sum((a[k]-vertex[k]) * (b[k]-vertex[k]) for k in (0, 1))
            value = degrees(atan2(abs(_cross(vertex, a, b)), dot))
        elif kind == "area" and len(pts) >= 3:
            value = _area(pts)
        else:
            raise ValueError("invalid measurement")
        return cls(kind, pts, value)

    def reading(self, scale=None):
        if self.kind == "angle":
            return self.raw, "°"
        squared = self.kind == "area"
        if scale is None:
            return self.raw, "px²" if squared else "px"
        if not isfinite(scale) or scale <= 0:
            raise ValueError("invalid calibration")
        value = self.raw * scale
        if squared:
            value *= scale
        if not isfinite(value) or value <= 0:
            raise ValueError("out of range")
        return value, "µm²" if squared else "µm"
