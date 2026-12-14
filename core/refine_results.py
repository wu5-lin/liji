# -*- coding: utf-8 -*-
"""
交互式精修分割结果：
在窗口中点击误识别的颗粒（标签、文字、标尺、污渍等）即可剔除，
或按住左键框选一个区域批量剔除其中的颗粒。
关闭窗口后自动生成剔除后的叠加图、粒径直方图和统计。

用法: python refine_results.py <图片路径> [--results 目录]
"""
import argparse
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.widgets import RectangleSelector
import numpy as np

from PIL import Image
from provenance import build_meta, read_result_csv, write_csv_with_meta
from particle_analysis_cv import print_stats
from result_masks import load_particle_map
from sci_figures import setup_cjk_font, save_report_plots

setup_cjk_font()


def load_index_map(npz_path, **kwargs):
    """返回二维索引图和颗粒数，保留原有精修入口。"""
    idx_map, rows = load_particle_map(npz_path, **kwargs)
    return idx_map, len(rows)


def save_refined_results(results_dir, stem, img_shape, df, masks, keep_idx,
                         image_path=None, n_removed=0):
    """保存精修结果：紧凑 NPZ（labels+keep_ids）+ 带溯源头部的 CSV。

    masks 支持 2D 索引图（1..N）或 3D 布尔栈（N, H, W）。
    保留颗粒沿用原标签 id（mask_index+1），使 refined CSV 的 mask_index
    与 refined NPZ 的 labels 仍一一对应，可继续用 load_masks_npz 读取。"""
    h, w = img_shape
    orig_ids = (df["mask_index"].to_numpy() + 1).astype(np.int32)
    kept_ids = orig_ids[keep_idx]
    if np.ndim(masks) == 2:
        lut = np.zeros(len(df) + 1, dtype=np.int32)
        if len(keep_idx):
            lut[np.asarray(keep_idx, dtype=np.int32) + 1] = kept_ids
        labels = lut[masks]
    else:
        labels = np.zeros((h, w), dtype=np.int32)
        for i, lbl in zip(keep_idx, kept_ids):
            labels[masks[i]] = lbl

    data_dir = Path(results_dir) / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    npz_path = data_dir / f"{stem}_refined.npz"
    np.savez_compressed(npz_path, labels=labels, keep_ids=kept_ids)

    df_keep = df.iloc[keep_idx].reset_index(drop=True)
    scaling = None
    if len(df_keep) and "scaling [unit/px]" in df_keep.columns:
        scaling = float(df_keep["scaling [unit/px]"].iloc[0])
    meta = build_meta(image_path=image_path, scaling=scaling, params={
        "mode": "refined",
        "parent_result": f"data/{stem}.csv",
        "n_removed": n_removed,
        "n_kept": len(df_keep),
    })
    csv_path = data_dir / f"{stem}_refined.csv"
    write_csv_with_meta(df_keep, csv_path, meta)
    return df_keep, csv_path, npz_path


def main():
    parser = argparse.ArgumentParser(description="交互式剔除误识别的颗粒")
    parser.add_argument("image", help="原图路径")
    parser.add_argument("--results", default=None, help="结果目录（默认: 图片同目录 NP-SAM_results）")
    args = parser.parse_args()

    image_path = Path(args.image)
    if args.results is None or args.results == "NP-SAM_results":
        results_dir = image_path.parent / "NP-SAM_results"
    else:
        results_dir = Path(args.results)
    stem = image_path.stem

    with Image.open(image_path) as im:
        img = np.array(im.convert("L"))
    h, w = img.shape
    # 紧凑 2D 索引图（0=背景，1..n=颗粒行号+1），O(1) 点击命中与查表重绘
    df = read_result_csv(results_dir / "data" / f"{stem}.csv").reset_index(drop=True)
    idx_map, n = load_index_map(results_dir / "data" / f"{stem}.npz",
                                image_shape=img.shape, mask_indices=df["mask_index"])

    if n == 0:
        print("没有可精修的颗粒")
        return
    removed = set()
    last_removed = []  # 用于右键撤销

    rng = np.random.RandomState(42)
    colors = rng.rand(n, 3).astype(np.float32)

    def _build_overlay():
        lut_rgb = np.zeros((n + 1, 3), dtype=np.float32)
        lut_rgb[1:] = colors
        if removed:
            lut_rgb[np.fromiter(removed, dtype=np.int32) + 1] = 0.0
        return lut_rgb[idx_map]

    plt.switch_backend("QtAgg")  # 交互式精修需要 GUI 后端
    fig, (axL, axR) = plt.subplots(1, 2, figsize=(14, 7))
    axL.imshow(img, cmap="gray")
    axL.set_title("原始 SEM 图像", fontsize=13)
    axL.axis("off")

    axR.imshow(img, cmap="gray", alpha=0.6)
    img_ov = axR.imshow(_build_overlay(), alpha=0.5)
    axR.set_title(f"左键点击颗粒剔除 / 拖拽框选批量剔除 / 右键撤销 ({n} 个)", fontsize=12)
    axR.axis("off")

    def redraw():
        img_ov.set_array(_build_overlay())
        axR.set_title(
            f"左键剔除 / 框选批量剔除 / 右键撤销（保留 {n - len(removed)}/{n} 个，关闭窗口完成）",
            fontsize=12,
        )
        fig.canvas.draw_idle()

    def find_at(cx, cy, tol=8):
        hit = int(idx_map[cy, cx]) - 1
        if hit >= 0 and hit not in removed:
            return hit
        ya, yb = max(0, cy - tol), min(h, cy + tol + 1)
        xa, xb = max(0, cx - tol), min(w, cx + tol + 1)
        patch = idx_map[ya:yb, xa:xb]
        ys, xs = np.where(patch > 0)
        if len(xs) == 0:
            return -1
        best, best_d = -1, tol * tol
        for py, px in zip(ys, xs):
            idx = int(patch[py, px]) - 1
            if idx in removed:
                continue
            d2 = (xa + px - cx) ** 2 + (ya + py - cy) ** 2
            if d2 < best_d:
                best_d, best = d2, idx
        return best

    def onclick(event):
        if event.inaxes is not axR or event.xdata is None:
            return
        cx, cy = int(event.xdata), int(event.ydata)
        if cx < 0 or cy < 0 or cx >= w or cy >= h:
            return
        if event.button == 1:
            hit = find_at(cx, cy)
            if hit >= 0:
                removed.add(hit)
                last_removed.append(hit)
                redraw()
        elif event.button == 3 and last_removed:
            hit = last_removed.pop()
            removed.discard(hit)
            redraw()

    def onselect(eclick, erelease):
        x0, x1 = sorted([int(np.floor(eclick.xdata)), int(np.ceil(erelease.xdata))])
        y0, y1 = sorted([int(np.floor(eclick.ydata)), int(np.ceil(erelease.ydata))])
        x0, x1 = max(0, x0), min(w, x1 + 1)
        y0, y1 = max(0, y0), min(h, y1 + 1)
        hits = np.unique(idx_map[y0:y1, x0:x1])
        batch = [int(v) - 1 for v in hits if v > 0 and (int(v) - 1) not in removed]
        if batch:
            removed.update(batch)
            last_removed.extend(batch)
            redraw()

    fig.canvas.mpl_connect("button_press_event", onclick)
    RectangleSelector(
        axR, onselect, useblit=True, button=[1],
        minspanx=5, minspany=5, spancoords="data", interactive=False,
    )
    plt.tight_layout()
    plt.show()

    if not removed:
        print("未剔除任何颗粒，结果保持不变")
        return

    keep_idx = [i for i in range(n) if i not in removed]
    df_keep, refined_csv, refined_npz = save_refined_results(
        results_dir, stem, (h, w), df, idx_map, keep_idx,
        image_path=image_path, n_removed=len(removed))

    # 生成精修后的叠加图与直方图
    keep_ids = np.asarray(keep_idx, dtype=np.int32) + 1
    overlay_path = results_dir / f"{stem}_refined_overlay.png"
    hist_path = results_dir / f"{stem}_refined_histogram.png"
    d = df_keep["equivalent_diameter_area"]
    save_report_plots(img, idx_map, keep_ids, d.values, overlay_path, hist_path)

    print(f"剔除 {len(removed)} 个，保留 {len(keep_idx)} 个")
    print(f"数据已保存: {refined_csv}")
    print(f"掩膜已保存: {refined_npz}")
    print(f"叠加图: {overlay_path}")
    print(f"直方图: {hist_path}")
    if len(d) > 0:
        print_stats(df_keep)


if __name__ == "__main__":
    main()
