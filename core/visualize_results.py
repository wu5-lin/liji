# -*- coding: utf-8 -*-
"""生成 SEM 粒径分析可视化报告"""
import argparse
from pathlib import Path

import numpy as np
from PIL import Image
from provenance import read_result_csv
from particle_analysis_cv import print_stats
from result_masks import load_particle_map
from sci_figures import save_report_plots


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
    with Image.open(image_path) as im:
        img = np.array(im.convert("L"))
    h, w = img.shape

    df = read_result_csv(results_dir / "data" / f"{stem}.csv")
    bbox = None
    if args.scale_bbox:
        try:
            r0, c0, r1, c1 = map(int, args.scale_bbox.split(","))
        except ValueError:
            parser.error("--scale-bbox 应为四个整数 r0,c0,r1,c1")
        if not (0 <= r0 < r1 <= h and 0 <= c0 < c1 <= w):
            parser.error("标尺框应落在图像范围内，且起点坐标小于终点坐标")
        bbox = (r0, c0, r1, c1)

    labels, rows = load_particle_map(
        results_dir / "data" / f"{stem}.npz", image_shape=img.shape,
        mask_indices=df["mask_index"], exclude_bbox=bbox)
    df = df.iloc[rows]
    if bbox is not None:
        print(f"排除比例尺区域后保留 {len(df)} 个颗粒")

    overlay_path = results_dir / f"{stem}_segmentation_overlay.png"
    hist_path = results_dir / f"{stem}_size_histogram.png"
    d = df["equivalent_diameter_area"]
    save_report_plots(img, labels, np.arange(1, len(df) + 1),
                      d.values, overlay_path, hist_path)
    print(f"分割叠加图: {overlay_path}")
    print(f"粒径分布图: {hist_path}")

    # 输出统计
    if len(d) > 0:
        print_stats(df)


if __name__ == "__main__":
    main()
