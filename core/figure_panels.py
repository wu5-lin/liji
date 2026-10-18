# -*- coding: utf-8 -*-
"""论文插图模式（本地正式版）：处理 SEM 组合拼图（如 2×2 四联图）。

对应网页端 ai-particle-size-analyzer 的「论文插图模式」，但走 liji 阈值法
正式引擎 + 溯源元数据，作为论文数据的正式出处：

  1) 拆子图：优先检测白色分隔条（>235 灰度、占比>50%，与网页端同算法），
     回退黑色分隔沟道（sci_figures.split_composite），单图则整幅。
  2) 每子图各自自动标定：detect_scalebar_auto 半高插值亚像素定边
     （阈值法定边会被 JPEG 振铃带偏 ~10%；四联图各 panel 标尺像素宽度
      本就不同——实测 194.7/186.7/201.3/191.0 px，必须逐 panel 标定）。
  3) 屏蔽标注区：顶部文字带（(a)/温度标注）+ 右下角标尺（含 "20µm" 文字）
     填成有效区平均灰，不制造假边界、不改变整体灰度分布。
  4) 逐 panel 阈值法分割 → 每 panel CSV（带溯源）+ summary 汇总 + 组合图。

用法:
  python figure_panels.py 电镜温度逐渐升高.png --bar-length 20
  python figure_panels.py fig.png --bar-length 20 --no-watershed --invert \
      --min-d 0.3 --max-d 10 --cal-unc 1.5 --out 结果目录
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import particle_analysis_cv as cv


def _longest_run(mask):
    """1D bool 数组最长连续 True 段 (start, end_inclusive)；无则 None。"""
    best = None
    cur = -1
    n = len(mask)
    for i in range(n + 1):
        if i < n and mask[i]:
            if cur < 0:
                cur = i
        elif cur >= 0:
            if best is None or i - 1 - cur > best[1] - best[0]:
                best = (cur, i - 1)
            cur = -1
    return best


def detect_panels_white(gray, bright_thr=235, frac=0.5, min_panel=120):
    """白色分隔条检测（移植自网页端 detectFigurePanels）。

    行/列中 >bright_thr 像素占比 > frac 视为分隔条，取最长条带把图切成
    上下/左右两段；两组各两段组合成 ≤4 个 panel，均须 >= min_panel。
    返回 [(r0, r1, c0, c1), ...] 行优先；检测不到多 panel 返回 None。"""
    h, w = gray.shape
    row_hit = np.array([(gray[y] > bright_thr).mean() > frac for y in range(h)])
    col_hit = np.array([(gray[:, x] > bright_thr).mean() > frac for x in range(w)])
    rs = _longest_run(row_hit)
    cs = _longest_run(col_hit)
    if rs is None and cs is None:
        return None
    y_bands = ([(0, rs[0]), (rs[1] + 1, h)] if rs is not None else [(0, h)])
    x_bands = ([(0, cs[0]), (cs[1] + 1, w)] if cs is not None else [(0, w)])
    panels = []
    for r0, r1 in y_bands:
        for c0, c1 in x_bands:
            if r1 - r0 < min_panel or c1 - c0 < min_panel:
                continue
            panels.append((r0, r1, c0, c1))
    return panels if len(panels) >= 2 else None


def detect_panels(gray):
    """统一入口：白分隔条 → 黑分隔沟道 → 整幅单图。"""
    panels = detect_panels_white(gray)
    if panels:
        return panels
    from sci_figures import split_composite
    return split_composite(gray)


def build_valid_mask(h, w, bar):
    """标注屏蔽区：顶部 16% 文字带 + 标尺矩形（含 "20µm" 文字）。

    bar 为 detect_scalebar_auto 返回的 panel 内坐标 dict(row,left,right)；
    边界是亚像素浮点，必须取整后再用（Uint8 下标非整数会静默失效）。"""
    m = np.zeros((h, w), dtype=bool)
    top = int(h * 0.16)
    m[:top, :] = True
    if bar is not None:
        y0 = max(0, int(bar["row"]) - 75)
        y1 = min(h, int(bar["row"]) + 30)
        x0 = max(0, int(bar["left"]) - 40)
        x1 = min(w, int(bar["right"]) + 40)
        m[y0:y1, x0:x1] = True
    return m


def apply_valid_mask(gray, mask):
    """标注区填成有效区平均灰：不制造假边界，也不改变整体灰度分布。"""
    out = gray.copy()
    valid = ~mask
    mean = float(gray[valid].mean()) if valid.any() else 128.0
    out[mask] = int(round(mean))
    return out


def analyze_figure(image_path, bar_um, scaling_fallback=None,
                   min_d=0.5, max_d=20.0, invert=False, use_watershed=True,
                   cal_rel_unc=0.0, out_dir=None, cols=2):
    """主流程：拆 panel → 逐 panel 自动标定+分割 → 导出与汇总。

    返回 (out_dir, summary_df 或 None)。"""
    from select_scalebar import detect_scalebar_auto
    from sci_figures import (make_summary_table, make_combined_histograms,
                             make_combined_annotated, annotate_overlay)
    from provenance import build_meta

    image_path = Path(image_path)
    with Image.open(image_path) as im:
        rgb = np.array(im.convert("RGB"))
    gray_full = cv.to_grayscale(rgb)
    stem = image_path.stem
    if out_dir is None:
        out_dir = image_path.parent / f"{stem}_figure_results"
    out_dir = Path(out_dir)

    panels = detect_panels(gray_full)
    print(f"检测到 {len(panels)} 个 panel；标尺物理长度 {bar_um:g} um")

    datas, anns = [], []
    for i, (r0, r1, c0, c1) in enumerate(panels):
        gray = gray_full[r0:r1, c0:c1].copy()
        name = f"{stem}_p{i + 1}"
        print(f"\n----- panel {i + 1}: 区域行{r0}:{r1} 列{c0}:{c1} "
              f"({r1 - r0}×{c1 - c0} px) -----")

        # ---- 自动标定 ----
        bar = detect_scalebar_auto(gray)
        if bar is not None:
            scaling = bar_um / bar["width_px"]
            print(f"标尺自动检测: 宽度 {bar['width_px']:.2f} px "
                  f"→ 标定 {scaling:.6f} um/px")
        elif scaling_fallback:
            scaling = scaling_fallback
            bar = None
            print(f"[警告] 自动标定失败，回退全局标定 {scaling} um/px")
        else:
            print(f"[错误] panel {i + 1} 自动标定失败且无 --scaling 兜底，跳过。"
                  f"可加大标尺文字后重试，或手动量出标尺像素宽度。")
            continue

        # ---- 屏蔽标注区后分割 ----
        masked = apply_valid_mask(gray, build_valid_mask(*gray.shape, bar))
        prep = cv.preprocess(masked)
        mask = cv.binary_mask(prep, invert=invert)
        labels = cv.split_connected(mask, use_watershed=use_watershed)
        df, keep = cv.analyze(masked, labels, scaling, min_d, max_d,
                              drop_border=True, gray=masked)
        if len(df) == 0:
            print(f"[警告] panel {i + 1} 未识别到颗粒（min_d={min_d} "
                  f"max_d={max_d} invert={invert}），跳过。")
            continue

        meta = build_meta(image_path=image_path, scaling=scaling, params={
            "mode": "figure_panels",
            "panel_index": i + 1,
            "panel_bbox": f"rows {r0}:{r1}, cols {c0}:{c1}",
            "bar_width_px": round(float(bar["width_px"]), 3) if bar else "fallback",
            "bar_length_um": bar_um,
            "min_d_um": min_d,
            "max_d_um": max_d,
            "watershed": use_watershed,
            "invert": invert,
            "cal_rel_unc": cal_rel_unc,
        })
        csv_path, overlay_path, hist_path = cv.export_results(
            out_dir, name, gray, labels, df, keep, meta=meta)
        print(f"CSV: {csv_path}")
        cv.print_stats(df, labels, scaling, keep, cal_rel_unc=cal_rel_unc)

        d = df["equivalent_diameter_area"].values.astype(float)
        datas.append((name, d))
        keep_ids = (np.where(keep)[0] + 1).astype(int)
        anns.append((name, annotate_overlay(gray, labels, keep_ids)))

    # ---- 汇总 ----
    sumdf = None
    if datas:
        sumdf = make_summary_table(datas, out_dir / "summary_stats.csv")
        print("\n========== 多 panel 汇总 ==========")
        print(sumdf.to_string(index=False))
        p1 = make_combined_histograms(datas, out_dir / "combined_histograms.png",
                                      cols=cols)
        print(f"组合直方图: {p1}")
        if anns:
            p2 = make_combined_annotated(anns, out_dir / "combined_sem_figure.png",
                                         cols=cols)
            print(f"组合标注电镜图: {p2}")
    print(f"\n完成。结果目录: {out_dir}")
    return out_dir, sumdf


def main():
    parser = argparse.ArgumentParser(description="论文插图模式：SEM 组合拼图逐 panel 自动标定+分割")
    parser.add_argument("image", help="组合电镜图路径（如 2×2 四联图）")
    parser.add_argument("--bar-length", type=float, required=True,
                        help="每个 panel 标尺条的物理长度 um（如 20）")
    parser.add_argument("--scaling", type=float, default=None,
                        help="全局兜底标定 um/px（某 panel 自动标定失败时使用）")
    parser.add_argument("--min-d", type=float, default=0.5, help="最小粒径 um（默认 0.5）")
    parser.add_argument("--max-d", type=float, default=20, help="最大粒径 um（默认 20）")
    parser.add_argument("--invert", action="store_true", help="暗颗粒亮背景时反转前景")
    parser.add_argument("--no-watershed", action="store_true", help="关闭分水岭")
    parser.add_argument("--cal-unc", type=float, default=1.5,
                        help="标定相对不确定度 %%（默认 1.5；0 = 不报告合成不确定度）")
    parser.add_argument("--out", default=None, help="输出目录（默认 <图名>_figure_results）")
    parser.add_argument("--cols", type=int, default=2, help="组合图列数（默认 2）")
    args = parser.parse_args()

    image_path = Path(args.image)
    if not image_path.exists():
        print(f"错误: 图片不存在 {image_path}")
        sys.exit(1)

    analyze_figure(
        image_path, args.bar_length,
        scaling_fallback=args.scaling,
        min_d=args.min_d, max_d=args.max_d,
        invert=args.invert, use_watershed=not args.no_watershed,
        cal_rel_unc=args.cal_unc / 100.0,
        out_dir=args.out, cols=args.cols,
    )


if __name__ == "__main__":
    main()
