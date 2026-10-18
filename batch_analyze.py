# -*- coding: utf-8 -*-
"""
纯 Python 批量粒径分析（不依赖 PowerShell，避免“拒绝访问”）

统一条件处理整个文件夹的图片（SCI 组合电镜图自动切分子图），生成（分文件夹整洁存放）：
  - original/   : 每张图原始灰度图
  - overlay/    : 每张图标注图（彩色轮廓，不遮挡组织）
  - histogram/  : 每张图 SCI 风格直方图（含 log-normal 拟合）
  - data/       : 每张图 CSV + NPZ
  - summary_stats.csv       : 所有图的 D10/D50/D90/平均/CV/最大直径 汇总
  - combined_figure.png     : SCI 组合直方图（(a)(b)(c) 标号，600dpi）
  - combined_sem_figure.png : SCI 组合标注电镜图

用法:
  交互：  python batch_analyze.py
  拖拽：  把文件夹拖到 批量分析.bat 上
  命令：  python batch_analyze.py <文件夹> [--scaling 0.187] [--max-d 20] [--invert|--no-invert] [--no-watershed] [--cols 2]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

from PIL import Image

# 复用核心分析函数（不再强制 GUI 后端，可安全用于无头批处理）
import particle_analysis_cv as cv
import cv2

CONFIG_PATH = Path(__file__).resolve().parent / "batch_config.json"


def fix_stdio():
    """修复中文乱码：仅在输出被重定向（非真实控制台）时切到 UTF-8"""
    for s in (sys.stdout, sys.stderr):
        if s is not None and hasattr(s, "reconfigure") and not s.isatty():
            try:
                s.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def load_config():
    if CONFIG_PATH.exists():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_config(cfg):
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2),
                               encoding="utf-8")
    except Exception:
        pass


def get_inputs(args):
    """统一的文件夹/比例尺/最大粒径输入与校验，供批处理与 GUI 共用。"""
    cfg = load_config()

    # ---- 文件夹 ----
    folder = args.folder
    if not folder:
        folder = input("请输入包含图片的文件夹路径（可拖入）：").strip().strip('"')
    while not folder or not Path(folder).is_dir():
        if not folder:
            print("路径为空，请重新输入。")
        else:
            print(f"文件夹不存在: {folder}")
        folder = input("请输入包含图片的文件夹路径：").strip().strip('"')
    folder = Path(folder)

    # ---- 比例尺（同一标识尺，记住上次）----
    scaling = args.scaling
    if scaling is None:
        last = cfg.get("scaling")
        prompt = (
            "请输入比例尺（um/px，即“每像素 = 多少微米”）。\n"
            "  例：标尺标 20μm 且跨越 100 像素 → 填 0.2\n"
            f"  直接回车沿用上次值（当前：{last}）：" if last is not None
            else "请输入比例尺（um/px，如 0.187；即每像素代表多少微米）："
        )
        ans = input(prompt).strip()
        scaling = ans if ans else (str(last) if last is not None else "")
    while True:
        if not scaling:
            print("比例尺不能为空，请填写（例如 0.187）。")
            scaling = input("比例尺（um/px）：").strip()
            continue
        try:
            sc = cv.parse_scaling(scaling)
        except Exception as e:
            print(f"无法解析比例尺：{e}，请重新输入（例如 0.187）。")
            scaling = input("比例尺（um/px）：").strip()
            continue
        if sc <= 0 or sc > 5:
            print(f"提醒：比例尺 {sc} um/px 偏大（SEM 颗粒通常 < 1 um/px）。"
                  "若确实如此，输入 y 继续；否则直接回车重新输入：", end="")
            ok = input().strip().lower()
            if ok != "y":
                scaling = ""
                continue
        scaling = sc
        break

    # ---- 最大粒径（仅用于过滤标尺/大块，与比例尺不同）----
    max_d = args.max_d
    if not args.max_d:
        ans = input("最大粒径过滤 um（排除标尺/大块，默认 20，直接回车）：").strip()
        max_d = float(ans) if ans else 20.0

    return folder, scaling, max_d


def main():
    parser = argparse.ArgumentParser(description="批量粒径分析（统一条件）")
    parser.add_argument("folder", nargs="?", default=None, help="图片文件夹")
    parser.add_argument("--scaling", default=None, help="统一比例尺 um/px（如 0.187 / 20μm）")
    parser.add_argument("--max-d", type=float, default=None, help="最大粒径 um（过滤标尺大块）")
    parser.add_argument("--min-d", type=float, default=0.5, help="最小粒径 um（默认 0.5）")
    parser.add_argument("--invert", action="store_true", help="强制反转（暗颗粒）")
    parser.add_argument("--no-invert", action="store_true", help="强制不反转")
    parser.add_argument("--no-watershed", action="store_true", help="关闭分水岭（保留 <1um）")
    parser.add_argument("--keep-border", action="store_true",
                        help="保留接触边缘的颗粒（默认剔除，截断颗粒面积不准）")
    parser.add_argument("--cols", type=int, default=2, help="组合图列数")
    parser.add_argument("--cal-unc", type=float, default=1.5,
                        help="标定相对不确定度 %%（默认 1.5；0 = 不报告合成不确定度）")
    args = parser.parse_args()

    cfg = load_config()

    folder, scaling, max_d = get_inputs(args)

    # ---- 前景类型（电镜晶粒一般为亮色，默认不反转；暗颗粒图加 --invert）----
    invert = bool(args.invert)

    use_ws = not args.no_watershed

    # ---- 收集图片（组合电镜图自动切分为子图）----
    exts = ("*.png", "*.jpg", "*.jpeg", "*.tif", "*.tiff", "*.bmp")
    seen = set()
    files = []
    for ext in exts:
        for f in folder.glob(ext):
            if f not in seen:
                seen.add(f)
                files.append(f)
    files.sort(key=lambda x: x.name)
    if not files:
        print("该文件夹下未找到图片文件，已退出。")
        sys.exit(1)

    from sci_figures import split_composite
    entries = []  # (stem, rgb, 源图路径, panel序号或None)
    for f in files:
        with Image.open(f) as im:
            rgb = np.array(im.convert("RGB"))
        panels = split_composite(rgb)
        if len(panels) > 1:
            print(f"组合图 {f.name}: 检测到 {len(panels)} 个子图，自动切分。")
            for i, (r0, r1, c0, c1) in enumerate(panels):
                entries.append((f"{f.stem}_p{i + 1}",
                                rgb[r0:r1, c0:c1].copy(), f, i + 1))
        else:
            entries.append((f.stem, rgb, f, None))
    print(f"\n共 {len(entries)} 个分析对象（统一条件处理）：")
    print(f"  比例尺 = {scaling} um/px   最大粒径 = {max_d} um   "
          f"分水岭 = {'开' if use_ws else '关'}   最小粒径 = {args.min_d} um")

    results_dir = folder / "NP-SAM_results"
    results_dir.mkdir(parents=True, exist_ok=True)
    # 只清理本工具已知产物，避免误删用户放在该目录里的其他文件
    import shutil
    for name in ("data", "original", "overlay", "histogram"):
        shutil.rmtree(results_dir / name, ignore_errors=True)
    for name in ("summary_stats.csv",
                 "combined_figure.png", "combined_figure.pdf",
                 "combined_sem_figure.png", "combined_sem_figure.pdf",
                 "combined_sem_figure.tiff"):
        try:
            (results_dir / name).unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass


    datas = []  # (stem, 粒径数组) 供组合图
    anns = []   # (stem, 标注图 RGB) 供组合电镜图
    for stem, rgb, src_path, panel_idx in entries:
        print(f"\n------------------------------------------")
        print(f"处理: {stem}")
        try:
            gray = cv.to_grayscale(rgb)
            prep = cv.preprocess(gray)

            mask = cv.binary_mask(prep, invert=invert)
            labels = cv.split_connected(mask, use_watershed=use_ws,
                                        fill_holes=True)
            # 单次 regionprops：先取全部候选（不设上限、不剔边缘），再本地按
            # max_d 与边缘规则过滤，避免为诊断再跑一遍昂贵的轮廓/凸包计算
            df_all, _ = cv.analyze(labels, labels, scaling, args.min_d, 1e9,
                                   drop_border=False, gray=gray)
            sel = df_all["equivalent_diameter_area"] <= max_d
            if not args.keep_border and len(df_all):
                sel &= ~df_all["touches_border"].astype(bool)
            df = df_all[sel].reset_index(drop=True)
            keep = np.zeros(int(labels.max()), dtype=bool)
            if len(df):
                keep[df["mask_index"].to_numpy()] = True
            if len(df) == 0:
                if len(df_all) > 0:
                    print(f"  [警告] 分割出 {len(df_all)} 个颗粒，但全部超过最大粒径 "
                          f"{max_d} um 被过滤。")
                    print(f"        当前比例尺 = {scaling} um/px，若此值偏大（如误把最大粒径 "
                          f"20 当成了比例尺），颗粒换算后会全部超限。请检查比例尺。")
                else:
                    print("  [警告] 未识别到颗粒。若是暗色颗粒图请加 --invert，"
                          "或调整 --offset 阈值偏移。跳过。")
                continue
            # 导出单图结果（原始图/标注图/CSV/npz/直方图含拟合曲线），CSV 带溯源头部
            from provenance import build_meta
            extra = {"entry": stem}
            if panel_idx is not None:
                extra["panel_index"] = panel_idx
            meta = build_meta(image_path=src_path, scaling=scaling, params={
                "mode": "batch_folder",
                "min_d_um": args.min_d,
                "max_d_um": max_d,
                "watershed": use_ws,
                "invert": invert,
                "drop_border": not args.keep_border,
                "cal_rel_unc": args.cal_unc / 100.0,
            }, extra=extra)
            cv.export_results(results_dir, stem, gray, labels, df, keep, meta=meta)
            cv.print_stats(df, labels, scaling, keep,
                           cal_rel_unc=args.cal_unc / 100.0)

            d = df["equivalent_diameter_area"].values.astype(float)
            datas.append((stem, d))
            try:
                from sci_figures import annotate_overlay
                keep_ids = (np.where(keep)[0] + 1).astype(int)
                anns.append((stem, annotate_overlay(gray, labels, keep_ids)))
            except Exception:
                pass
        except Exception as e:
            print(f"  [错误] 处理失败: {e}")

    # ---- 汇总表 + SCI 组合图 ----
    if datas:
        from sci_figures import (make_summary_table, make_combined_histograms,
                                 make_combined_annotated)
        sumdf = make_summary_table(datas, results_dir / "summary_stats.csv")
        print("\n========== 批量汇总 ==========")
        print(sumdf.to_string(index=False))
        print(f"\n平均 D50: {sumdf['D50 (um)'].mean():.3f} um")
        print(f"平均 CV : {sumdf['CV (%)'].mean():.1f} %")
        try:
            p1 = make_combined_histograms(datas, results_dir / "combined_figure.png",
                                          cols=args.cols)
            print(f"组合直方图: {p1}")
        except Exception as e:
            print(f"[警告] 组合直方图生成失败: {e}")
        if anns:
            try:
                p2 = make_combined_annotated(anns, results_dir / "combined_sem_figure.png",
                                             cols=args.cols)
                print(f"组合标注电镜图: {p2}")
            except Exception as e:
                print(f"[警告] 组合标注图生成失败: {e}")
    else:
        print("没有成功处理的图片。")

    # ---- 记住比例尺（同一标识尺，下次直接沿用；仅在有成功时才保存）----
    if datas:
        cfg["scaling"] = scaling
        cfg["max_d"] = max_d
        save_config(cfg)

    print(f"\n全部完成。结果在: {results_dir}")
    print("  - original/   : 原始图")
    print("  - overlay/    : 标注图（彩色轮廓）")
    print("  - histogram/  : SCI 风格单图直方图（含拟合）")
    print("  - data/       : 每张图 CSV + NPZ 数据")
    print("  - summary_stats.csv       : 汇总统计表")
    print("  - combined_figure.png     : SCI 组合直方图（(a)(b)(c) 标号，600dpi）")
    print("  - combined_sem_figure.png : SCI 组合标注电镜图")


if __name__ == "__main__":
    fix_stdio()
    main()