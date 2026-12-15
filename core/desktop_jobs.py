"""Analysis tasks used by the desktop application. No UI access from this module."""
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

import particle_analysis_cv as cv
from batch_analyze import collect_entries
from batch_pipeline import BatchSettings, run_batch
from figure_panels import detect_panels
from sci_figures import annotate_overlay
from select_scalebar import detect_scalebar_auto


@dataclass
class Dataset:
    entries: list
    bars: list
    fingerprints: dict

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


def file_state(path):
    st = path.stat()
    return st.st_size, st.st_mtime_ns


def open_data(path, panel_length=None):
    path = Path(path)
    bars = []
    if path.is_dir():
        snapshots = {p: file_state(p) for p in path.iterdir() if p.is_file()}
        entries = collect_entries(path)
        if not entries:
            raise ValueError("文件夹内没有支持的图片 / No supported images in this folder")
    else:
        snapshots = {path: file_state(path)}
        with Image.open(path) as im:
            rgb = np.array(im.convert("RGB"))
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
                entries.append((f"{path.stem}_p{i}", rgb[r0:r1, c0:c1].copy(), path, i))
    data = Dataset(entries, bars, {entry[2]: snapshots[entry[2]] for entry in entries})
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

    def filtered(self, points):
        df, keep, removed = replace(self.settings, removed=tuple(points)).select(self.candidates, self.labels)
        ann = annotate_overlay(self.gray, self.labels, np.flatnonzero(keep) + 1)
        stats = None
        if not df.empty:
            stats = (len(df), *np.percentile(df["equivalent_diameter_area"], [10, 50, 90]))
        return df, ann, stats, removed


def preview(rgb, settings):
    gray = cv.to_grayscale(rgb)
    labels, candidates = settings.analyze_image(gray)
    return Preview(gray, labels, candidates, settings)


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
