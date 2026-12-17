"""Replay manual particle edits on a verified label map, leaving source pixels untouched."""
from dataclasses import dataclass, asdict
import hashlib
import json
from math import dist, isfinite

import cv2
import numpy as np

from roi_analysis import raster


@dataclass(frozen=True)
class Edit:
    kind: str
    target: int
    points: tuple
    other: int = 0


def digest(labels):
    return hashlib.sha256(np.ascontiguousarray(labels, dtype="<i4")).hexdigest()


def describe(edits):
    return json.dumps([asdict(edit) for edit in edits], separators=(",", ":"), allow_nan=False)


def _connected(mask):
    return cv2.connectedComponents(mask.astype(np.uint8), connectivity=8)[0] == 2


def _split(labels, target, segment):
    if len(segment) != 2 or dist(*segment) < 1:
        raise ValueError("请标记切线的两个端点 / Mark both ends of the cut")
    (x, y), (u, v) = segment
    dx, dy = u - x, v - y
    rr, cc = np.nonzero(labels == target)
    # Canonical direction assigns centres exactly on the line to the same side
    # even if the operator reverses the clicks.
    if (u, v) < (x, y):
        x, y, dx, dy = u, v, -dx, -dy
    side = dx * (rr + 0.5 - y) - dy * (cc + 0.5 - x) >= 0
    if not side.any() or side.all():
        raise ValueError("切线没有穿过颗粒 / The line misses the particle")
    r, c = rr - rr.min(), cc - cc.min()
    shape = (r.max() + 1, c.max() + 1)
    first, second = np.zeros(shape, bool), np.zeros(shape, bool)
    first[r[side], c[side]] = True
    second[r[~side], c[~side]] = True
    if not _connected(first) or not _connected(second):
        raise ValueError("切线产生了碎片，请重选 / The cut would create disconnected fragments")
    # Only accept a finite segment covering the interface, not its infinite extension.
    kernel = np.ones((3, 3), np.uint8)
    near = cv2.dilate(first.astype(np.uint8), kernel) & cv2.dilate(second.astype(np.uint8), kernel)
    seam = near[r, c].astype(bool)
    projection = dx * (cc[seam] + 0.5 - x) + dy * (rr[seam] + 0.5 - y)
    if not projection.size or projection.min() < 0 or projection.max() > dx * dx + dy * dy:
        raise ValueError("切线两端需延伸至颗粒外 / Extend both ends past the boundary")
    labels[rr[side], cc[side]] = int(labels.max()) + 1


def replay(base, edits, expected, blocked=None):
    """Exclusions affect the retained IDs only. Shape changes use a private copy."""
    if not edits:
        return base
    if not expected or digest(base) != expected:
        raise ValueError("分割结果已改变，无法套用修正 / Segmentation changed. Review the edits.")
    labels = base.copy()
    excluded = set()
    h, w = labels.shape
    for edit in edits:
        op, target, pts = edit.kind, edit.target, edit.points
        if not pts or any(not (isfinite(x) and isfinite(y) and 0 <= x <= w and 0 <= y <= h) for x, y in pts):
            raise ValueError("取点越界 / Point outside image")
        if op != "add":
            x, y = pts[0]
            if (target <= 0 or target in excluded or x >= w or y >= h
                    or labels[int(y), int(x)] != target):
                raise ValueError("请先点选有效颗粒 / Select a visible particle first")
        if op == "exclude":
            excluded.add(target)
        elif op == "split":
            _split(labels, target, pts[1:])
        elif op == "merge":
            other = edit.other
            x, y = pts[-1]
            if (other <= 0 or other == target or other in excluded or x >= w or y >= h
                    or labels[int(y), int(x)] != other):
                raise ValueError("请点选另一颗粒 / Select a different particle")
            # Allow a single empty watershed ridge. Never invent bridge pixels.
            a, b = labels == target, labels == other
            kernel = np.ones((3, 3), np.uint8)
            near_a = cv2.dilate(a.astype(np.uint8), kernel).astype(bool)
            near_b = cv2.dilate(b.astype(np.uint8), kernel).astype(bool)
            if not np.any(near_a & near_b & ((labels == 0) | a | b)):
                raise ValueError("只可合并相邻颗粒 / Only adjacent particles can be merged")
            labels[b] = target
        elif op in ("redraw", "add"):
            vertices = pts if op == "add" else pts[1:]
            if len(vertices) < 3:
                raise ValueError("至少需要三个顶点 / Mark at least three vertices")
            mask = raster(labels.shape, vertices)
            if not _connected(mask):
                raise ValueError("轮廓不连通 / Outline has disconnected parts")
            if blocked is not None and np.any(mask & blocked):
                raise ValueError("轮廓进入标注区 / Outline crosses an annotation")
            occupied = labels[mask]
            if op == "redraw":
                if not np.any(occupied == target):
                    raise ValueError("新轮廓须与原颗粒重叠 / Keep part of the original particle")
                labels[labels == target] = 0
            else:
                target = int(labels.max()) + 1
            if np.any((occupied != 0) & (occupied != target)):
                raise ValueError("轮廓与其他颗粒重叠 / Outline overlaps another particle")
            labels[mask] = target
        else:
            raise ValueError("Unknown edit")
    return labels
