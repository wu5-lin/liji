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

import numpy as np
import pandas as pd
from provenance import read_result_csv
import matplotlib
matplotlib.use("QtAgg")
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec

plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "Arial"]
plt.rcParams["axes.unicode_minus"] = False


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
        if len(d) == 0:
            continue
        rows.append({
            "图片": f.stem,
            "颗粒数": len(d),
            "D10 (um)": round(np.quantile(d, 0.10), 3),
            "D50 (um)": round(np.quantile(d, 0.50), 3),
            "D90 (um)": round(np.quantile(d, 0.90), 3),
            "平均 (um)": round(d.mean(), 3),
            "CV (%)": round(d.std() / d.mean() * 100, 1),
            "最大 (um)": round(d.max(), 3),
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

    # ===== 组合图 =====
    n = len(datas)
    cols = max(1, min(args.cols, n))
    rows_n = int(np.ceil(n / cols))
    fig = plt.figure(figsize=(4.2 * cols, 3.4 * rows_n), dpi=300)
    gs = GridSpec(rows_n, cols, figure=fig)

    for i, (name, d) in enumerate(datas):
        r = i // cols
        c = i % cols
        ax = fig.add_subplot(gs[r, c])

        dmax = max(10.0, float(d.max()))
        bins = list(np.arange(0, 10.5, 0.5))
        bins += list(np.arange(12, min(dmax * 1.1 + 2, 10.5 + 0.5 * 60), 2))
        ax.hist(d, bins=bins, edgecolor="k", alpha=0.6, color="#0081C6")

        # log-normal 拟合曲线
        try:
            from scipy.stats import lognorm
            sigma, loc, scale = lognorm.fit(d, floc=0)
            x = np.linspace(d.min(), d.max(), 200)
            pdf = lognorm.pdf(x, sigma, loc, scale)
            top = ax.get_ylim()[1] if ax.get_ylim()[1] > 0 else 1
            ax.plot(x, pdf / pdf.max() * top * 0.9, "r-", lw=1.2,
                    label=f"D50={np.exp(loc):.2f} um")
            ax.legend(fontsize=7, loc="upper right")
        except Exception:
            pass

        info = (f"N={len(d)}\nD50={np.median(d):.2f} um\n"
                f"CV={d.std() / d.mean() * 100:.1f}%")
        ax.text(0.97, 0.95, info, transform=ax.transAxes, ha="right", va="top",
                fontsize=7, bbox=dict(boxstyle="round,pad=0.3", fc="white", alpha=0.85))
        ax.set_title(name, fontsize=9)
        ax.set_xlim(0, 20)
        ax.tick_params(labelsize=7)
        if r == rows_n - 1:
            ax.set_xlabel("等效直径 D_eq (um)", fontsize=8)
        if c == 0:
            ax.set_ylabel("颗粒数量", fontsize=8)

    plt.tight_layout(pad=0.3)
    out = rdir / "combined_figure.png"
    plt.savefig(out, dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"组合图: {out}")


if __name__ == "__main__":
    main()