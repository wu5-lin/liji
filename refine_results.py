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

import matplotlib
matplotlib.use("QtAgg")
import matplotlib.pyplot as plt
from matplotlib.widgets import RectangleSelector
import numpy as np
import pandas as pd
from PIL import Image
from provenance import read_result_csv

plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "Arial"]
plt.rcParams["axes.unicode_minus"] = False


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

    img = np.array(Image.open(image_path).convert("L"))
    h, w = img.shape
    # 读取 masks（兼容旧版密集格式与新版 labels+keep_ids 紧凑格式）
    try:
        from particle_analysis_cv import load_masks_npz
    except ImportError:
        def load_masks_npz(p):
            d = np.load(str(p))
            if "array" in getattr(d, "files", []):
                arr = d["array"]
                if arr.ndim == 3 and arr.shape[-1] < max(arr.shape[0], arr.shape[1]):
                    arr = np.moveaxis(arr, -1, 0)
                return arr
            lab, ids = d["labels"], d["keep_ids"]
            if len(ids) == 0:
                return np.zeros((0,) + lab.shape, dtype=bool)
            return np.stack([lab == int(i) for i in ids], axis=0)
    masks = load_masks_npz(results_dir / "data" / f"{stem}.npz")
    df = read_result_csv(results_dir / "data" / f"{stem}.csv").reset_index(drop=True)

    n = len(masks)
    if n == 0:
        print("没有可精修的颗粒")
        return
    removed = set()
    last_removed = []  # 用于右键撤销

    rng = np.random.RandomState(42)
    colors = rng.rand(n, 3)

    fig, (axL, axR) = plt.subplots(1, 2, figsize=(14, 7))
    axL.imshow(img, cmap="gray")
    axL.set_title("原始 SEM 图像", fontsize=13)
    axL.axis("off")

    overlay = np.zeros((h, w, 3), dtype=np.float32)
    for i, m in enumerate(masks):
        overlay[m > 0] = colors[i]
    axR.imshow(img, cmap="gray", alpha=0.6)
    img_ov = axR.imshow(overlay, alpha=0.5)
    axR.set_title(f"左键点击颗粒剔除 / 拖拽框选批量剔除 / 右键撤销 ({n} 个)", fontsize=12)
    axR.axis("off")

    def redraw():
        ov = np.zeros((h, w, 3), dtype=np.float32)
        for i, m in enumerate(masks):
            if i in removed:
                continue
            ov[m > 0] = colors[i]
        img_ov.set_array(ov)
        axR.set_title(
            f"左键剔除 / 框选批量剔除 / 右键撤销（保留 {n - len(removed)}/{n} 个，关闭窗口完成）",
            fontsize=12,
        )
        fig.canvas.draw_idle()

    def find_at(cx, cy, tol=8):
        best, best_d = -1, tol * tol
        for i, m in enumerate(masks):
            if i in removed:
                continue
            ys, xs = np.where(m)
            if len(xs) == 0:
                continue
            d2 = (xs - cx) ** 2 + (ys - cy) ** 2
            d = d2.min()
            if d < best_d:
                best_d, best = d, i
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
        x0, x1 = sorted([eclick.xdata, erelease.xdata])
        y0, y1 = sorted([eclick.ydata, erelease.ydata])
        batch = []
        for i, m in enumerate(masks):
            if i in removed:
                continue
            ys, xs = np.where(m)
            if len(xs) == 0:
                continue
            inside = (xs >= x0) & (xs <= x1) & (ys >= y0) & (ys <= y1)
            if inside.sum() > 0:
                removed.add(i)
                batch.append(i)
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
    masks_keep = masks[keep_idx]
    df_keep = df.iloc[keep_idx].reset_index(drop=True)

    # 保存精修后的数据
    np.savez(results_dir / "data" / f"{stem}_refined.npz", array=masks_keep)
    df_keep.to_csv(results_dir / "data" / f"{stem}_refined.csv", index=False)

    # 生成精修后的叠加图
    ov2 = np.zeros((h, w, 3), dtype=np.float32)
    rng2 = np.random.RandomState(42)
    colors2 = rng2.rand(len(masks_keep), 3)
    for i, m in enumerate(masks_keep):
        ov2[m > 0] = colors2[i]
    fig2, ax2 = plt.subplots(1, 2, figsize=(14, 7))
    ax2[0].imshow(img, cmap="gray")
    ax2[0].set_title("原始 SEM 图像", fontsize=13)
    ax2[0].axis("off")
    ax2[1].imshow(img, cmap="gray", alpha=0.6)
    ax2[1].imshow(ov2, alpha=0.5)
    ax2[1].set_title(f"精修后分割结果（{len(masks_keep)} 个颗粒）", fontsize=13)
    ax2[1].axis("off")
    plt.tight_layout()
    overlay_path = results_dir / f"{stem}_refined_overlay.png"
    plt.savefig(overlay_path, dpi=150, bbox_inches="tight")
    plt.close(fig2)

    # 生成精修后的直方图
    d = df_keep["equivalent_diameter_area"]
    fig3, ax3 = plt.subplots(figsize=(9, 6))
    ax3.hist(d, bins=20, edgecolor="k", color="#0081C6", alpha=0.8)
    if len(d) > 0:
        ax3.axvline(d.mean(), color="red", linestyle="--", linewidth=1.5,
                    label=f"均值 {d.mean():.2f} um")
        ax3.axvline(d.median(), color="green", linestyle="--", linewidth=1.5,
                    label=f"中位数 {d.median():.2f} um")
    ax3.set_xlabel("等效直径 D_eq (um)", fontsize=13)
    ax3.set_ylabel("颗粒数量", fontsize=13)
    ax3.set_title("粒径分布直方图（精修后）", fontsize=15)
    ax3.legend(fontsize=11)
    ax3.grid(axis="y", alpha=0.3)
    plt.tight_layout()
    hist_path = results_dir / f"{stem}_refined_histogram.png"
    plt.savefig(hist_path, dpi=150, bbox_inches="tight")
    plt.close(fig3)

    print(f"剔除 {len(removed)} 个，保留 {len(keep_idx)} 个")
    print(f"数据已保存: {results_dir / (stem + '_refined.csv')}")
    print(f"叠加图: {overlay_path}")
    print(f"直方图: {hist_path}")
    print("\n========== 精修后粒径统计 ==========")
    print(f"颗粒数: {len(d)}")
    if len(d) > 0:
        print(f"平均粒径: {d.mean():.3f} ± {d.std():.3f} um")
        print(f"中位粒径 D50: {d.median():.3f} um")
        print(f"D10: {d.quantile(0.10):.3f} um")
        print(f"D90: {d.quantile(0.90):.3f} um")
        print(f"最小: {d.min():.3f} um  最大: {d.max():.3f} um")
        print(f"变异系数 CV: {d.std() / d.mean() * 100:.1f}%")
        if "solidity" in df_keep.columns:
            print(f"平均圆形度 solidity: {df_keep['solidity'].mean():.3f}")
        if "eccentricity" in df_keep.columns:
            print(f"平均偏心率: {df_keep['eccentricity'].mean():.3f}")
    print("=====================================")


if __name__ == "__main__":
    main()