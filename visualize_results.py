# -*- coding: utf-8 -*-
"""生成 SEM 粒径分析可视化报告"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image
from provenance import read_result_csv

plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "Arial"]
plt.rcParams["axes.unicode_minus"] = False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("image", help="原图路径")
    parser.add_argument("--results", default="NP-SAM_results", help="结果目录")
    parser.add_argument("--scale-bbox", default=None,
                        help="比例尺区域 bbox (r0,c0,r1,c1)，逗号分隔，用于排除（可选）")
    args = parser.parse_args()

    image_path = Path(args.image)
    if args.results in (None, "NP-SAM_results"):
        results_dir = image_path.parent / "NP-SAM_results"
    else:
        results_dir = Path(args.results)
    stem = image_path.stem

    # 读取原图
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

    # 读取 CSV（自动跳过溯源头部，兼容新旧格式）
    df = read_result_csv(results_dir / "data" / f"{stem}.csv")

    # 过滤比例尺区域
    if args.scale_bbox:
        r0, c0, r1, c1 = [int(x) for x in args.scale_bbox.split(",")]
        scale_region = np.zeros((h, w), dtype=bool)
        scale_region[r0:r1, c0:c1] = True
        keep = []
        for i, m in enumerate(masks):
            if not (m & scale_region).any():
                keep.append(i)
        masks = masks[keep]
        df = df.iloc[keep].reset_index(drop=True)
        print(f"排除比例尺区域后保留 {len(masks)} 个颗粒")

    # 生成分割叠加图
    fig, ax = plt.subplots(1, 2, figsize=(14, 7))
    ax[0].imshow(img, cmap="gray")
    ax[0].set_title("原始 SEM 图像", fontsize=14)
    ax[0].axis("off")

    overlay = np.zeros((h, w, 3), dtype=np.float32)
    rng = np.random.RandomState(42)
    colors = rng.rand(len(masks), 3)
    for i, m in enumerate(masks):
        overlay[m > 0] = colors[i]
    ax[1].imshow(img, cmap="gray", alpha=0.6)
    ax[1].imshow(overlay, alpha=0.5)
    ax[1].set_title(f"AI 分割结果（{len(masks)} 个颗粒）", fontsize=14)
    ax[1].axis("off")
    plt.tight_layout()
    overlay_path = results_dir / f"{stem}_segmentation_overlay.png"
    plt.savefig(overlay_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"分割叠加图: {overlay_path}")

    # 粒径分布直方图
    d = df["equivalent_diameter_area"]
    fig, ax = plt.subplots(figsize=(9, 6))
    ax.hist(d, bins=20, edgecolor="k", color="#0081C6", alpha=0.8)
    ax.axvline(d.mean(), color="red", linestyle="--", linewidth=1.5,
               label=f"均值 {d.mean():.2f} um")
    ax.axvline(d.median(), color="green", linestyle="--", linewidth=1.5,
               label=f"中位数 {d.median():.2f} um")
    ax.set_xlabel("等效直径 D_eq (um)", fontsize=13)
    ax.set_ylabel("颗粒数量", fontsize=13)
    ax.set_title("粒径分布直方图", fontsize=15)
    ax.legend(fontsize=11)
    ax.grid(axis="y", alpha=0.3)
    plt.tight_layout()
    hist_path = results_dir / f"{stem}_size_histogram.png"
    plt.savefig(hist_path, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"粒径分布图: {hist_path}")

    # 输出统计
    print("\n========== 粒径统计（已排除比例尺） ==========")
    print(f"颗粒数: {len(d)}")
    print(f"平均粒径: {d.mean():.3f} +- {d.std():.3f} um")
    print(f"中位粒径 D50: {d.median():.3f} um")
    print(f"D10: {d.quantile(0.10):.3f} um")
    print(f"D90: {d.quantile(0.90):.3f} um")
    print(f"最小: {d.min():.3f} um  最大: {d.max():.3f} um")
    print(f"变异系数 CV: {d.std()/d.mean()*100:.1f}%")
    if "solidity" in df.columns:
        print(f"平均圆形度 solidity: {df['solidity'].mean():.3f}")
    if "eccentricity" in df.columns:
        print(f"平均偏心率: {df['eccentricity'].mean():.3f}")
    if "axis_major_length" in df.columns:
        print(f"平均长轴: {df['axis_major_length'].mean():.3f} um")
        print(f"平均短轴: {df['axis_minor_length'].mean():.3f} um")
    print("=============================================")


if __name__ == "__main__":
    main()
