"""Analysis tasks used by the desktop application. No UI access from this module."""
from dataclasses import dataclass, field, replace
import csv
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import cv2
from PIL import Image

import particle_analysis_cv as cv
from batch_analyze import collect_entries
from batch_pipeline import BatchSettings, run_batch
from figure_panels import detect_panels
from sci_figures import annotate_overlay
from select_scalebar import detect_scalebar_auto
from liji_version import __version__
from provenance import get_git_commit, sha1_of_file
import roi_analysis


@dataclass
class Dataset:
    entries: list
    bars: list
    fingerprints: dict
    native_gray: dict = field(default_factory=dict)
    bounds: dict = field(default_factory=dict)

    def validate(self):
        for path, fingerprint in self.fingerprints.items():
            if fingerprint != file_state(path):
                raise ValueError(f"文件已改变，请重新打开 / File changed, reopen it: {path.name}")

    def settings(self, index, common, removals):
        extra = {}
        if self.bars:
            bar, bounds = self.bars[index]
            extra = dict(scaling=bar[0] / bar[1], panel_bar=bar, panel_bbox=bounds)
        return BatchSettings(**{**common, **extra}, removed=tuple(removals.get(index, ())))

    def scale_for(self, index, fallback):
        if not self.bars:
            return fallback
        bar, _ = self.bars[index]
        return bar[0] / bar[1]

    def gray_for(self, index):
        """Use native 16-bit measurements even when the viewport is stretched."""
        if index in self.native_gray:
            return self.native_gray[index]
        return cv.to_grayscale(self.entries[index][1])


def file_state(path):
    st = path.stat()
    return st.st_size, st.st_mtime_ns


def open_data(path, panel_length=None):
    path = Path(path)
    bars = []
    originals, bounds = {}, {}

    def read_image(source):
        with Image.open(source) as im:
            if im.mode.startswith("I;16"):
                gray = originals[source] = np.array(im, dtype=np.uint16)
                display = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX, cv2.CV_8U)
                return cv2.cvtColor(display, cv2.COLOR_GRAY2RGB)
            if im.mode in ("I", "F"):
                raise ValueError("请使用无符号 8 或 16 位灰度图 / Use unsigned 8-bit or 16-bit grayscale")
            return np.array(im.convert("RGB"))

    if path.is_dir():
        snapshots = {p: file_state(p) for p in path.iterdir() if p.is_file()}
        entries = collect_entries(path, reader=read_image, bounds=bounds)
        if not entries:
            raise ValueError("文件夹内没有支持的图片 / No supported images in this folder")
    else:
        snapshots = {path: file_state(path)}
        rgb = read_image(path)
        entries = [(path.stem, rgb, path, None)]
        if panel_length is not None:
            gray = cv.to_grayscale(rgb)
            entries = []
            for i, box in enumerate(detect_panels(gray), 1):
                r0, r1, c0, c1 = box
                bar = detect_scalebar_auto(gray[r0:r1, c0:c1])
                if not bar or bar["width_px"] <= 0:
                    raise ValueError(f"子图 {i} 未找到标尺，请单独标定 / No scale bar in panel {i}")
                bars.append(((panel_length, bar["width_px"], bar["row"], bar["left"], bar["right"]), box))
                bounds[len(entries)] = box
                entries.append((f"{path.stem}_p{i}", rgb[r0:r1, c0:c1].copy(), path, i))
    data = Dataset(entries, bars, {entry[2]: snapshots[entry[2]] for entry in entries}, bounds=bounds)
    for i, (_, _, source, _) in enumerate(entries):
        if source in originals:
            gray = originals[source]
            if i in bounds:
                r0, r1, c0, c1 = bounds[i]
                gray = gray[r0:r1, c0:c1]
            data.native_gray[i] = gray
    data.validate()
    return data


def detect_bar(rgb):
    bar = detect_scalebar_auto(cv.to_grayscale(rgb))
    if not bar or bar["width_px"] <= 0:
        raise ValueError("未找到标尺，请手动标记两端 / No scale bar found. Mark the endpoints manually.")
    return bar


@dataclass
class Preview:
    gray: np.ndarray
    labels: np.ndarray
    candidates: object
    settings: BatchSettings
    base: np.ndarray

    def revised(self, edits, base_digest):
        settings = replace(self.settings, edits=edits, base_digest=base_digest)
        def structural(history):
            return tuple(e for e in history if e.kind != "exclude")

        if structural(edits) == structural(self.settings.edits):
            return replace(self, settings=settings)
        _, labels, candidates = settings.preview_data(self.gray, self.base)
        return Preview(self.gray, labels, candidates, settings, self.base)

    def filtered(self, points):
        df, keep, removed = replace(self.settings, removed=tuple(points)).select(self.candidates, self.labels)
        ann = annotate_overlay(self.gray, self.labels, np.flatnonzero(keep) + 1)
        stats = None
        if not df.empty:
            stats = (len(df), *np.percentile(df["equivalent_diameter_area"], [10, 50, 90]))
        return df, ann, stats, removed


def preview(rgb, settings):
    gray = cv.to_grayscale(rgb)
    base, labels, candidates = settings.preview_data(gray)
    return Preview(gray, labels, candidates, settings, base)


def export(data, settings, output, report):
    data.validate()
    base = Path(output) / "Liji-results"
    base.mkdir(parents=True, exist_ok=True)
    destination = base / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    jobs = list(zip(data.entries, settings, strict=True))
    warnings = []
    count = run_batch(base, jobs, mode="desktop", new_output=destination, progress=report,
                      log=lambda line: warnings.append(line) if line.startswith("[警告]") else None)
    if not count:
        raise ValueError("没有符合条件的颗粒，请检查参数 / No particles passed the filters.")
    return destination, count, warnings


def _write_sections(staged, groups):
    with (staged / "width_profiles.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("source", "source_sha1", "panel_index", "id", "offset_px",
                         "search_xy_px", "edges_xy_px", "gray_bits", "start_gray", "center_gray",
                         "end_gray", "start_threshold", "end_threshold", "rejection",
                         "width_px", "um_per_px", "width_um"))
        for name, digest, panel, n, item, factor in groups:
            for line in item.sections:
                width = line.width
                writer.writerow((name, digest, panel, n, line.offset, json.dumps(line.search),
                                 json.dumps(line.edges) if line.edges else "", item.bit_depth,
                                 *(line.levels or (None,) * 3), *(line.thresholds or (None,) * 2),
                                 line.reason, width, factor, width * factor if width and factor else None))


def export_measurements(data, records, scale, output, calibration=None):
    """Export completed geometry only. Pixel coordinates are local to the panel."""
    from quality import Reference, component, relative
    data.validate()
    base = Path(output) / "Liji-results"
    base.mkdir(parents=True, exist_ok=True)
    destination = base / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    hashes = {}
    groups = []
    count = 0
    with TemporaryDirectory(dir=base, prefix=".liji-export-") as tmp:
        staged = Path(tmp)
        with (staged / "measurements.csv").open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("source", "source_sha1", "panel_index", "panel_bbox_r0_r1_c0_c1",
                             "width_px", "height_px", "id", "kind", "points_xy_px", "raw_value",
                             "raw_unit", "um_per_px", "value", "unit", "liji_version", "git_commit",
                             "sections_valid", "sections_total", "sample_sd_px", "sample_sd_um",
                             "cal_u_relative", "cal_k", "cal_u_in_unit", "reference_um",
                             "signed_error_um", "signed_error_percent"))
            for i in sorted(records):
                if not records[i]:
                    continue
                _, rgb, path, panel = data.entries[i]
                if path not in hashes:
                    hashes[path] = sha1_of_file(path)
                    if hashes[path] == "n/a":
                        raise OSError(path.name)
                box = data.bars[i][1] if data.bars else data.bounds.get(i)
                bounds = json.dumps(list(map(int, box))) if box is not None else ""
                factor = data.scale_for(i, scale)
                percent, k = (calibration or {}).get(i, (None, 1))
                fraction = relative(percent, k) if factor else None
                name = path.name
                if name.lstrip().startswith(("=", "+", "-", "@")):
                    name = "'" + name
                for n, item in enumerate(records[i], 1):
                    stats = (None,) * 4
                    if item.kind == "width":
                        groups.append((name, hashes[path], panel, n, item, factor))
                        sd_um = item.sd * factor if factor and item.sd is not None else None
                        stats = item.accepted, len(item.sections), item.sd, sd_um
                    value, unit = item.reading(factor)
                    u = fraction if item.kind != "angle" else None
                    reference = ((item.expected_um, *item.deviations(factor))
                                 if isinstance(item, Reference) else (None,) * 3)
                    writer.writerow((name, hashes[path], panel, bounds, rgb.shape[1], rgb.shape[0],
                                     n, item.kind, json.dumps(item.points), *item.reading(),
                                     factor, value, unit, __version__, get_git_commit(), *stats,
                                     u, k if u else None, component(value, u, 2 if item.kind == "area" else 1),
                                     *reference))
                    count += 1
        if not count:
            raise ValueError("没有测量记录 / No measurements")
        if groups:
            _write_sections(staged, groups)
        data.validate()
        staged.rename(destination)
    return destination, count
