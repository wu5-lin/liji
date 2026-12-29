"""文件夹批处理的公共计算与导出逻辑，不依赖 GUI 控件。"""
from dataclasses import dataclass
import csv
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

import particle_analysis_cv as cv
from batch_output import prepare_results_dir
from provenance import build_meta
from sci_figures import (annotate_overlay, make_combined_annotated,
                         make_combined_histograms, make_summary_table)


@dataclass(frozen=True)
class BatchSettings:
    """一张图的生效参数。手动剔除点使用 (row, col) 像素坐标。"""
    scaling: float
    min_d: float = 0.5
    max_d: float = 20.0
    offset: int = 0
    invert: bool = False
    adaptive: bool = False
    watershed: bool = True
    drop_border: bool = True
    cal_rel_unc: float | None = None
    removed: tuple = ()
    panel_bar: tuple | None = None  # physical length, pixel width, row, left, right
    panel_bbox: tuple | None = None
    edits: tuple = ()
    base_digest: str = ""
    cal_k: float = 1.0
    sensitivity: bool = False

    def __post_init__(self):
        if not isfinite(self.scaling) or self.scaling <= 0:
            raise ValueError("比例尺必须是大于 0 的有限数值")
        if not (0 <= self.min_d <= self.max_d and self.max_d > 0 and isfinite(self.max_d)):
            raise ValueError("请检查粒径范围，要求 0 ≤ 最小粒径 ≤ 最大粒径，且最大粒径为正的有限数值")
        if self.cal_rel_unc is not None and (not isfinite(self.cal_rel_unc) or self.cal_rel_unc < 0):
            raise ValueError("标定相对不确定度必须是非负有限数值")
        if not isfinite(self.cal_k) or self.cal_k <= 0:
            raise ValueError("Invalid coverage factor")

    @property
    def segmentation_key(self):
        return self.offset, self.invert, self.adaptive, self.watershed

    def segment(self, prep):
        mask = cv.binary_mask(prep, offset=self.offset, invert=self.invert,
                              use_adaptive=self.adaptive)
        return cv.split_connected(mask, use_watershed=self.watershed,
                                  fill_holes=not self.adaptive)

    def prepare(self, gray):
        blocked = None
        if self.panel_bar:
            from figure_panels import apply_valid_mask, build_valid_mask
            _, width, row, left, right = self.panel_bar
            bar = dict(row=row, left=left, right=right, width_px=width)
            blocked = build_valid_mask(*gray.shape, bar)
            gray = apply_valid_mask(gray, blocked)
        return gray, blocked

    def analyze_image(self, gray):
        _, labels, candidates = self.preview_data(gray)
        return labels, candidates

    def preview_data(self, gray, base=None):
        """Share panel masking, segmentation and manual edits between preview and export."""
        prepared, blocked = self.prepare(gray)
        if base is None:
            base = self.segment(cv.preprocess(prepared))
        labels = base
        if self.edits:
            from particle_edits import replay
            labels = replay(base, self.edits, self.base_digest, blocked)
        return base, labels, self.measure(prepared, labels)

    def measure(self, gray, labels):
        # 在昂贵的形状测量前跳过过小颗粒，保留其余候选，供预览重复筛选。
        df, _ = cv.analyze(gray, labels, self.scaling, self.min_d, float("inf"),
                           drop_border=False, gray=gray)
        return df

    def select(self, candidates, labels):
        df, keep = cv.filter_analyzed(candidates, labels, self.max_d,
                                      drop_border=self.drop_border, min_d=self.min_d)
        before = len(df)
        df, keep = apply_point_removals(df, keep, self.removed)
        excluded = [e.target - 1 for e in self.edits if e.kind == "exclude"]
        if excluded and not df.empty:
            keep[excluded] = False
            df = df[~df["mask_index"].isin(excluded)].reset_index(drop=True)
        return df, keep, before - len(df)


def apply_point_removals(df, keep, pts):
    """按质心位置剔除手动点击的颗粒（点击点落在质心附近，半径按粒径自适应）。
    预览与导出共用同一匹配规则。"""
    if not pts or len(df) == 0:
        return df, keep
    cy = df["centroid-0"].values
    cx = df["centroid-1"].values
    dpx = df["equivalent_diameter_area_px"].values.astype(float)
    drop = np.zeros(len(df), dtype=bool)
    r = np.maximum(10.0, 0.6 * dpx)
    for ry, rx in pts:
        dist = np.hypot(cy - ry, cx - rx)
        hit = np.where(dist <= r)[0]
        if len(hit):
            drop[hit[np.argmin(dist[hit])]] = True  # 只剔除最近的一个
    if drop.any():
        keep = keep.copy()
        keep[df["mask_index"].values[drop].astype(int)] = False
        df = df[~drop].reset_index(drop=True)
    return df, keep


def _export_entry(staged, entry, settings, mode, log, reports, group=""):
    stem, rgb, source, panel = entry
    gray = cv.to_grayscale(rgb)
    labels, candidates = settings.analyze_image(gray)
    df, keep, n_removed = settings.select(candidates, labels)
    if df.empty:
        if n_removed:
            reason = "候选颗粒已全部手动剔除"
        elif len(candidates):
            reason = f"{len(candidates)} 个候选颗粒均被粒径上限或边缘规则过滤"
        else:
            reason = "没有满足最小粒径的颗粒，请检查反转、阈值偏移及比例尺"
        log(f"[警告] {stem}: {reason}，跳过。")
        return None

    params = dict(mode=mode, offset=settings.offset, min_d_um=settings.min_d,
                  max_d_um=settings.max_d, watershed=settings.watershed,
                  invert=settings.invert, adaptive=settings.adaptive,
                  drop_border=settings.drop_border, cal_rel_unc=settings.cal_rel_unc or "",
                  entry=stem)
    if settings.cal_rel_unc:
        params["cal_input_k"] = settings.cal_k
    if group:
        from batch_plan import csv_text
        params["sample_group"] = csv_text(group)
    if mode == "desktop":
        from quality import particle_report
        reports.append(particle_report(stem, gray, df, settings))
    if panel is not None:
        params["panel_index"] = panel
    if settings.panel_bar:
        params.update(bar_length_um=settings.panel_bar[0], bar_width_px=settings.panel_bar[1],
                      panel_bbox=settings.panel_bbox)
    if mode in ("batch_gui", "desktop"):
        params["n_manual_removals"] = n_removed
        if settings.removed:
            params["removal_points_rc"] = settings.removed
        if settings.edits:
            from particle_edits import describe, digest
            params.update(particle_edits_xy=describe(settings.edits),
                          base_labels_sha256=settings.base_digest, edited_labels_sha256=digest(labels))
    meta = build_meta(image_path=source, scaling=settings.scaling, params=params)
    ann = annotate_overlay(gray, labels, np.flatnonzero(keep) + 1)
    cv.export_results(staged, stem, gray, labels, df, keep, meta=meta, ann=ann)
    if mode == "batch_folder":
        cv.print_stats(df, labels, settings.scaling, keep, cal_rel_unc=settings.cal_rel_unc)
    return df["equivalent_diameter_area"].to_numpy(dtype=float), ann


def run_batch(folder, jobs, *, mode, cols=2, single=False, progress=print, log=print,
              new_output=None, groups=()):
    """jobs 为 (图片条目, BatchSettings) 的序列。无有效颗粒时保留上次结果。"""
    if cols < 1:
        raise ValueError("组合图列数必须大于 0")
    if single and len(jobs) != 1:
        raise ValueError("单图导出只能指定一个对象")
    from batch_plan import groups_for
    names = groups_for(groups, len(jobs))
    datas, anns, reports, samples = [], [], [], []
    with TemporaryDirectory(dir=folder, prefix=".liji-export-") as tmp:
        staged = Path(tmp)
        for i, (entry, settings) in enumerate(jobs, 1):
            stem = entry[0]
            progress(f"处理中 {i}/{len(jobs)}: {stem}")
            try:
                group = names[i - 1] if names else ""
                result = _export_entry(staged, entry, settings, mode, log, reports, group)
            except Exception as exc:
                raise RuntimeError(f"{stem} 导出失败: {exc}") from exc
            if names:
                samples.append((stem, group, settings.scaling, result[0] if result else np.empty(0)))
            if result is None:
                continue
            d, ann = result
            datas.append((stem, d))
            if not single:
                anns.append((stem, ann))

        if not datas:
            return 0
        if samples:
            from sample_compare import export_comparison
            if not export_comparison(staged, samples):
                log("[警告] 有效组不足两组，仅导出表格 / Fewer than two populated groups. Tables only.")
        if reports:
            with (staged / "measurement_quality.csv").open("x", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=list(reports[0]))
                writer.writeheader()
                writer.writerows(reports)
        if not single:
            summary = make_summary_table(datas, staged / "summary_stats.csv")
            make_combined_histograms(datas, staged / "combined_figure.png", cols=cols)
            make_combined_annotated(anns, staged / "combined_sem_figure.png", cols=cols)
            log("\n========== 批量汇总 ==========\n" + summary.to_string(index=False))
            log(f"平均 D50: {summary['D50 (um)'].mean():.3f} um")
            cv_values = summary["CV (%)"].dropna()
            if len(cv_values):
                log(f"平均 CV : {cv_values.mean():.1f} %")
        if new_output is None:
            prepare_results_dir(folder, staged=staged, full_batch=not single)
        else:
            # Desktop exports always go to a new run directory on the same volume.
            if new_output.parent != Path(folder) or new_output.exists():
                raise FileExistsError(new_output)
            staged.rename(new_output)
    return len(datas)
