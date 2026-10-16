# -*- coding: utf-8 -*-
"""
SEM 图像 AI 粒径分析脚本（基于 NP-SAM）
用法: python particle_analysis.py <图片路径> [--scaling 0.187] [--unit um] [--model fast]
"""
import argparse
import os
import re
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # 无界面后端，避免 GUI 依赖

import numpy as np
import pandas as pd


def parse_scaling(value):
    """解析比例尺，支持 '0.187'、'20μm'、'50 nm' 等带单位格式，统一换算为 um/px"""
    s = str(value).strip().lower()
    m = re.match(r"^([+-]?\d+(?:\.\d+)?(?:e[+-]?\d+)?)\s*(um|µm|μm|nm|mm)?$", s)
    if not m:
        raise argparse.ArgumentTypeError(f"无效的比例尺: '{value}'（应为数字，可带 um/nm/mm 单位）")
    val = float(m.group(1))
    unit = m.group(2)
    if unit == "nm":
        val /= 1000.0
    elif unit == "mm":
        val *= 1000.0
    return val


def main():
    parser = argparse.ArgumentParser(description="SEM 图像 AI 粒径分析")
    parser.add_argument("image", help="SEM 图像路径")
    parser.add_argument("--scaling", type=parse_scaling, default=None,
                        help="每像素对应的物理长度（如 0.187 表示 0.187 um/px，支持 20μm、50 nm 等格式）")
    parser.add_argument("--unit", default="um",
                        help="物理单位（um/nm/mm），默认 um")
    parser.add_argument("--model", default="fast",
                        help="分割模型: fast(FastSAM) / base / large / huge，默认 fast")
    parser.add_argument("--pps", type=int, default=64,
                        help="SAM 采样点数/边（PPS），越高越能发现小颗粒但更慢，默认 64")
    parser.add_argument("--crop", action="store_true",
                        help="启用 crop_and_enlarge（四象限放大分割，更慢但更准）")
    parser.add_argument("--min-area", type=parse_scaling, default=None,
                        help="最小粒径过滤（等效直径，物理单位 um，可带单位）")
    parser.add_argument("--max-area", type=parse_scaling, default=None,
                        help="最大粒径过滤（等效直径，物理单位 um，可带单位）")
    parser.add_argument("--output", default=None,
                        help="输出目录，默认与图片同目录")
    args = parser.parse_args()

    image_path = Path(args.image)
    if not image_path.exists():
        print(f"错误: 图片不存在 {image_path}")
        sys.exit(1)

    out_dir = Path(args.output) if args.output else image_path.parent / "NP-SAM_results"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 导入 npsam
    from npsam import NPSAMImage

    print(f"[1/5] 加载图片: {image_path.name}")
    img = NPSAMImage(filepath=str(image_path))

    # 设置比例尺
    if args.scaling:
        scaling_str = f"{args.scaling} {args.unit}"
        print(f"[2/5] 设置比例尺: {scaling_str}/px")
        img.set_scaling(scaling_str)
    else:
        print("[2/5] 未指定比例尺，使用像素单位（结果以 px 计）")

    # 分割
    print(f"[3/5] 使用 {args.model} 模型进行分割（CPU，可能需要几分钟）...")
    img.segment(device="cpu", SAM_model=args.model, PPS=args.pps,
                crop_and_enlarge=args.crop, verbose=True)

    if img.seg is None or len(img.seg.data) == 0:
        print("错误: 未找到任何颗粒掩膜")
        sys.exit(1)

    n_masks = len(img.seg.data)
    print(f"    分割出 {n_masks} 个候选颗粒")

    # 过滤（--min-area/--max-area 按等效直径过滤，物理单位）
    print("[4/5] 过滤颗粒...")
    df = img.cha
    if args.min_area is not None or args.max_area is not None:
        dmin = args.min_area if args.min_area is not None else -np.inf
        dmax = args.max_area if args.max_area is not None else np.inf
        df["passed_filter"] = df["equivalent_diameter_area"].between(dmin, dmax)
        print(f"    按等效直径过滤: {dmin} ~ {dmax} um")
    passed = df[df["passed_filter"]]
    print(f"    过滤后保留 {len(passed)} 个颗粒")

    # 导出
    print("[5/5] 导出结果...")
    img.export_all(save_as=str(out_dir / image_path.stem))

    # 统计摘要
    unit = df["unit"].iloc[0] if "unit" in df.columns else "px"
    diam_col = "equivalent_diameter_area"
    print("\n========== 粒径分析结果 ==========")
    print(f"图片: {image_path.name}")
    print(f"颗粒总数: {len(passed)}")
    if len(passed) > 0:
        d = passed[diam_col]
        print(f"等效直径 (D_eq, {unit}):")
        print(f"  平均值: {d.mean():.3f}")
        print(f"  标准差: {d.std():.3f}")
        print(f"  中位数: {d.median():.3f}")
        print(f"  最小值: {d.min():.3f}")
        print(f"  最大值: {d.max():.3f}")
        print(f"  D10: {d.quantile(0.10):.3f}")
        print(f"  D50: {d.quantile(0.50):.3f}")
        print(f"  D90: {d.quantile(0.90):.3f}")
        print(f"  变异系数 CV: {d.std()/d.mean()*100:.1f}%")
        if "solidity" in passed.columns:
            print(f"圆形度 solidity: {passed['solidity'].mean():.3f}")
        if "eccentricity" in passed.columns:
            print(f"偏心率 eccentricity: {passed['eccentricity'].mean():.3f}")
    print("==================================")
    print(f"结果已保存到: {out_dir}")


if __name__ == "__main__":
    main()
