# -*- coding: utf-8 -*-
"""
批量结果汇总 + 论文级组合图生成

读取某个 NP-SAM_results 目录下的所有 CSV，生成:
  - summary_stats.csv : 每张图的 D10/D50/D90/平均/CV/最大直径/颗粒数
  - combined_figure.png : 多图并列的粒径分布直方图（含 log-normal 拟合曲线与统计框），
                          网格自适应（例如 4 张图自动排成 2x2）

用法:
    python make_summary.py <NP-SAM_results目录> [--cols 2]
"""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # 仅生成图片并保存，无需 GUI 后端
import numpy as np
import pandas as pd
from provenance import read_result_csv
from sci_figures import (setup_cjk_font, compute_stats,
                         make_combined_histograms)

setup_cjk_font()


def main():
    parser = argparse.ArgumentParser(description="批量结果汇总 + 组合图")
    parser.add_argument("results_dir", help="NP-SAM_results 目录")
    parser.add_argument("--cols", type=int, default=2, help="组合图列数（默认 2）")
    args = parser.parse_args()

    rdir = Path(args.results_dir)
    csvs = set(rdir.glob("*.csv"))
    if (rdir / "data").is_dir():
        csvs |= set(rdir.glob("data/**/*.csv"))
    csvs = sorted([f for f in csvs if not f.name.startswith("summary")
                   and not f.name.endswith("_refined.csv")])
    if not csvs:
        print(f"在 {rdir} 中未找到结果 CSV")
        return

    rows = []
    datas = []
    for f in csvs:
        df = read_result_csv(f)
        if "equivalent_diameter_area" not in df.columns:
            continue
        d = df["equivalent_diameter_area"].values.astype(float)
        d = d[np.isfinite(d)]
        s = compute_stats(d)
        if s.get("n", 0) == 0:
            continue
        rows.append({
            "图片": f.stem,
            "颗粒数": s["n"],
            "D10 (um)": round(s["d10"], 3),
            "D50 (um)": round(s["d50"], 3),
            "D90 (um)": round(s["d90"], 3),
            "平均 (um)": round(s["mean"], 3),
            "CV (%)": round(s["cv"], 1),
            "最大 (um)": round(s["dmax"], 3),
        })
        datas.append((f.stem, d))

    if not rows:
        print("没有可用的颗粒数据")
        return

    sumdf = pd.DataFrame(rows)
    sumdf.to_csv(rdir / "summary_stats.csv", index=False, encoding="utf-8-sig")
    print("\n========== 批量汇总 ==========")
    print(sumdf.to_string(index=False))
    print(f"\n平均 D50: {sumdf['D50 (um)'].mean():.3f} um")
    print(f"平均 CV : {sumdf['CV (%)'].mean():.1f} %")
    print(f"汇总表: {rdir / 'summary_stats.csv'}")

    # ===== 组合图（SCI 印刷级：精确栏宽 + 600dpi PNG + 矢量 PDF） =====
    out = rdir / "combined_figure.png"
    make_combined_histograms(datas, out, cols=args.cols)
    print(f"组合图: {out}（另有同名 .pdf 矢量版）")


if __name__ == "__main__":
    main()