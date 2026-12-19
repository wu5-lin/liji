"""Local intensity segmentation on pixel centres, with separately auditable edge rules."""
from dataclasses import dataclass
from math import ceil, isfinite
import csv
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np
from PIL import Image

from measurements import Measurement
from liji_version import __version__
from provenance import get_git_commit, sha1_of_file


def rectangle(a, b):
    x0, x1 = sorted((a[0], b[0]))
    y0, y1 = sorted((a[1], b[1]))
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def raster(shape, points):
    """Even-odd scanlines at y + 0.5. Include left/top, exclude right/bottom."""
    h, w = shape
    if not points:
        return np.ones(shape, dtype=bool)
    try:
        polygon = Measurement.make("area", points).points
    except ValueError:
        raise ValueError("选区无效，请避免交叉、重叠或共线 / Invalid polygon") from None
    if any(not (0 <= x <= w and 0 <= y <= h) for x, y in polygon):
        raise ValueError("选区越界 / ROI outside image")
    cuts = [[] for _ in range(h)]
    for a, b in zip(polygon, polygon[1:] + polygon[:1]):
        (x0, y0), (x1, y1) = sorted((a, b), key=lambda pt: pt[1])
        for row in range(ceil(y0 - 0.5), ceil(y1 - 0.5)):
            x = x0 + (row + 0.5 - y0) * (x1 - x0) / (y1 - y0)
            cuts[row].append(ceil(x - 0.5))
    mask = np.zeros(shape, dtype=bool)
    for row, xs in enumerate(cuts):
        xs.sort()
        for start, stop in zip(xs[::2], xs[1::2]):
            mask[row, start:stop] = True
    if not mask.any():
        raise ValueError("选区未覆盖像素中心 / No pixel centres in selection")
    return mask


@dataclass(frozen=True)
class Region:
    points: tuple = ()  # empty means full field
    exclusions: tuple = ()
    dark: bool = False
    threshold: int | None = None
    mask_panel: bool = False


@dataclass
class RoiResult:
    region: Region
    threshold: int
    bits: int
    valid: np.ndarray
    target: np.ndarray
    overlay: np.ndarray
    selected_px: int
    valid_px: int
    target_px: int
    sizes: np.ndarray
    edge: np.ndarray
    adjacent_counts: tuple
    scale: float | None

    @property
    def percent(self):
        return 100 * self.target_px / self.valid_px

    @property
    def diameters(self):
        return 2 * np.sqrt(self.sizes[~self.edge] / np.pi) * (self.scale or 1.0)


def analyze(gray, region, scale=None, annotation=None, rgb=None):
    if gray.ndim != 2 or gray.dtype not in (np.uint8, np.uint16):
        raise ValueError("ROI requires unsigned 8-bit or 16-bit grayscale")
    if scale is not None and (not isfinite(scale) or scale <= 0 or not 0 < scale * scale * gray.size < float("inf")):
        raise ValueError("比例尺超出范围 / Invalid scale")
    valid = raster(gray.shape, region.points)
    selected = int(valid.sum())
    if region.mask_panel:
        if annotation is None or annotation.shape != gray.shape:
            raise ValueError("缺少标注掩膜 / Missing panel mask")
        valid[annotation] = False
    for exclusion in region.exclusions:
        valid[raster(gray.shape, exclusion)] = False
    valid_px = int(valid.sum())
    if not valid_px:
        raise ValueError("排除后没有有效像素 / No valid pixels remain")
    upper = np.iinfo(gray.dtype).max
    threshold = region.threshold
    if threshold is None:
        samples = gray[valid]
        if samples.min() == samples.max():
            raise ValueError("选区灰度单一，请手动设定阈值 / Uniform ROI. Set a manual threshold.")
        threshold = int(cv2.threshold(samples.reshape(-1, 1), 0, upper,
                                      cv2.THRESH_BINARY | cv2.THRESH_OTSU)[0])
    elif not isinstance(threshold, int) or not 0 <= threshold <= upper:
        raise ValueError(f"阈值范围 / Threshold range 0–{upper}")

    # No hole filling, smoothing or watershed gaps in the area numerator.
    def classify(level):
        return valid & ((gray <= level) if region.dark else (gray > level))

    target = classify(threshold)
    target_px = int(target.sum())
    adjacent = tuple(int(classify(t).sum()) for t in (max(0, threshold-1), min(upper, threshold+1)))
    n, labels = cv2.connectedComponents(target.astype(np.uint8), connectivity=8)
    inside = cv2.erode(valid.astype(np.uint8), np.ones((3, 3), np.uint8),
                       borderType=cv2.BORDER_CONSTANT, borderValue=0)
    edge = np.zeros(n, dtype=bool)
    edge[labels[target & (inside == 0)]] = True
    sizes = np.bincount(labels.ravel(), minlength=n)[1:]
    if rgb is None:
        display = gray if gray.dtype == np.uint8 else cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX, cv2.CV_8U)
        rgb = cv2.cvtColor(display, cv2.COLOR_GRAY2RGB)
    overlay = rgb.copy()
    overlay[~valid] //= 4
    overlay[target] = (overlay[target].astype(np.uint16) + 2 * np.array([34, 226, 185], np.uint16)) // 3
    return RoiResult(region, threshold, gray.itemsize * 8, valid, target, overlay,
                     selected, valid_px, target_px, sizes, edge[1:], adjacent, scale)


def preview(data, index, region, scale):
    data.validate()
    _, rgb, _, _ = data.entries[index]
    gray = data.gray_for(index)
    mask = None
    if region.mask_panel and data.bars:
        from figure_panels import build_valid_mask
        bar = data.bars[index][0]
        mask = build_valid_mask(*gray.shape, dict(row=bar[2], left=bar[3], right=bar[4]))
    return analyze(gray, region, data.scale_for(index, scale), mask, rgb)


def export(data, index, result, folder, calibration=None):
    """Write the exact preview, never a second segmentation using mutable UI state."""
    from quality import component, relative
    data.validate()
    _, rgb, path, panel = data.entries[index]
    digest = sha1_of_file(path)
    if digest == "n/a":
        raise OSError(path.name)
    region = result.region
    scale = result.scale
    percent, k = calibration or (None, 1)
    u = relative(percent, k) if scale else None
    bounds = list(map(int, data.bounds[index])) if index in data.bounds else None
    complete = result.diameters
    percentiles = np.percentile(complete, [10, 50, 90]) if complete.size else ("", "", "")
    meta = dict(source=("'" if path.name.lstrip().startswith(("=", "+", "-", "@")) else "") + path.name,
                source_sha1=digest, panel_index=panel, panel_bbox_r0_r1_c0_c1=json.dumps(bounds),
                width_px=rgb.shape[1], height_px=rgb.shape[0],
                roi_xy_px=json.dumps(region.points), exclude_xy_px=json.dumps(region.exclusions),
                panel_mask=region.mask_panel, gray_bits=result.bits,
                threshold_mode="otsu" if region.threshold is None else "manual",
                threshold=result.threshold, target_rule="<=" if region.dark else ">",
                roi_px=result.selected_px, excluded_px=result.selected_px-result.valid_px,
                valid_px=result.valid_px, target_px=result.target_px, area_percent=result.percent,
                target_px_at_threshold_minus_1=result.adjacent_counts[0],
                target_px_at_threshold_plus_1=result.adjacent_counts[1],
                um_per_px=scale, valid_um2=result.valid_px * scale**2 if scale else None,
                target_um2=result.target_px * scale**2 if scale else None,
                complete_count=len(complete), edge_count=int(result.edge.sum()),
                diameter_unit="um" if scale else "px",
                d10=percentiles[0], d50=percentiles[1], d90=percentiles[2],
                liji_version=__version__, git_commit=get_git_commit())
    meta.update(cal_u_relative=u, cal_k=k if u else None,
                target_area_cal_u_um2=component(meta["target_um2"], u, 2),
                valid_area_cal_u_um2=component(meta["valid_um2"], u, 2),
                area_percent_at_threshold_minus_1=100 * result.adjacent_counts[0] / result.valid_px,
                area_percent_at_threshold_plus_1=100 * result.adjacent_counts[1] / result.valid_px)
    base = Path(folder) / "Liji-results"
    base.mkdir(parents=True, exist_ok=True)
    destination = base / datetime.now().strftime("%Y%m%d-%H%M%S-%f-ROI")
    with TemporaryDirectory(dir=base, prefix=".liji-export-") as tmp:
        staged = Path(tmp)
        with (staged / "roi.csv").open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=meta)
            writer.writeheader()
            writer.writerow(meta)
        with (staged / "components.csv").open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(("label", "area_px_in_roi", "touches_boundary", "diameter_px", "diameter_um"))
            for i, (area, edge) in enumerate(zip(result.sizes, result.edge), 1):
                diameter = None if edge else 2 * (area / np.pi)**0.5
                writer.writerow((i, area, bool(edge), diameter, diameter * scale if scale and not edge else None))
        for name, mask in (("valid", result.valid), ("target", result.target)):
            Image.fromarray(mask.astype(np.uint8) * 255).save(staged / (name + ".png"))
        Image.fromarray(result.overlay).save(staged / "overlay.png")
        data.validate()
        staged.rename(destination)
    return destination
