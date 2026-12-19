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
  命令：  python batch_analyze.py <文件夹> [--scaling 0.187] [--max-d 20] [--offset 0] [--invert] [--no-watershed] [--cols 2]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

from PIL import Image

# 复用核心分析函数（不再强制 GUI 后端，可安全用于无头批处理）
import particle_analysis_cv as cv
from batch_output import RESULTS_NAME, prepare_results_dir  # 保留旧的模块入口
from batch_pipeline import BatchSettings, run_batch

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
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            return cfg if isinstance(cfg, dict) else {}
        except Exception:
            return {}
    return {}


def save_config(cfg):
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2),
                               encoding="utf-8")
    except Exception:
        pass


def remember_inputs(scaling, max_d):
    cfg = load_config()
    cfg.update(scaling=scaling, max_d=max_d)
    save_config(cfg)


def get_inputs(args):
    """显式参数有误时立即报错，未填写的参数才交互询问。"""
    cfg = load_config()

    # ---- 文件夹 ----
    folder = args.folder
    if folder and not Path(folder).is_dir():
        raise ValueError(f"文件夹不存在: {folder}")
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
        except argparse.ArgumentTypeError as e:
            if args.scaling is not None:
                raise ValueError(str(e)) from e
            print(f"无法解析比例尺：{e}，请重新输入（例如 0.187）。")
            scaling = input("比例尺（um/px）：").strip()
            continue
        if sc > 5 and args.scaling is None:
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
    if max_d is None:
        ans = input("最大粒径过滤 um（排除标尺/大块，默认 20，直接回车）：").strip()
        max_d = float(ans) if ans else 20.0

    if not np.isfinite(max_d) or max_d <= 0:
        raise ValueError("最大粒径必须是大于 0 的有限数值")
    return folder, scaling, max_d


def collect_entries(folder, *, reader=None, bounds=None):
    """按文件名扫描并切分组合图，提前检查跨格式、子图和精修文件名冲突。"""
    from sci_figures import split_composite
    exts = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
    files = sorted((f for f in Path(folder).iterdir()
                    if f.suffix.lower() in exts and f.is_file()), key=lambda f: f.name)
    entries = []
    seen = {}

    def add(stem, pixels, src, panel=None):
        key = stem.casefold()
        if key.endswith("_refined"):
            raise ValueError(f"{src.name} 使用了精修结果保留后缀 _refined，请先重命名")
        if key in seen:
            raise ValueError(f"输出重名: {seen[key]} 和 {src.name} 都将写入 {stem}.csv，请先重命名")
        seen[key] = src.name
        entries.append((stem, pixels, src, panel))

    for f in files:
        if reader is None:
            with Image.open(f) as im:
                rgb = np.array(im.convert("RGB"))
        else:
            rgb = reader(f)
        panels = split_composite(rgb)
        if len(panels) > 1:
            print(f"组合图 {f.name}: 检测到 {len(panels)} 个子图，自动切分。")
            for i, (r0, r1, c0, c1) in enumerate(panels):
                if bounds is not None:
                    bounds[len(entries)] = (r0, r1, c0, c1)
                add(f"{f.stem}_p{i + 1}", rgb[r0:r1, c0:c1].copy(), f, i + 1)
        else:
            add(f.stem, rgb, f)
    return entries


def main():
    fix_stdio()
    parser = argparse.ArgumentParser(description="批量粒径分析（统一条件）")
    parser.add_argument("folder", nargs="?", default=None, help="图片文件夹")
    parser.add_argument("--scaling", default=None, help="统一比例尺 um/px（如 0.187 / 20μm）")
    parser.add_argument("--max-d", type=float, default=None, help="最大粒径 um（过滤标尺大块）")
    parser.add_argument("--min-d", type=float, default=0.5, help="最小粒径 um（默认 0.5）")
    parser.add_argument("--offset", type=int, default=0,
                        help="阈值偏移（Otsu 基础上微调，默认 0；颗粒偏暗时调负、偏亮时调正）")
    parser.add_argument("--invert", action="store_true", help="强制反转（暗颗粒）")
    parser.add_argument("--adaptive", action="store_true", help="使用自适应阈值（光照不均）")
    parser.add_argument("--no-watershed", action="store_true", help="关闭分水岭（保留 <1um）")
    parser.add_argument("--keep-border", action="store_true",
                        help="保留接触边缘的颗粒（默认剔除，截断颗粒面积不准）")
    parser.add_argument("--cols", type=int, default=2, help="组合图列数")
    parser.add_argument("--cal-unc", type=float, default=0.0,
                        help="标定相对标准不确定度 %%（默认未提供，0 不报告）")
    args = parser.parse_args()
    from math import isfinite
    if not isfinite(args.cal_unc) or args.cal_unc < 0:
        parser.error("--cal-unc must be finite and nonnegative")
    try:
        folder, scaling, max_d = get_inputs(args)
        settings = BatchSettings(
            scaling, min_d=args.min_d, max_d=max_d, offset=args.offset,
            invert=args.invert, adaptive=args.adaptive, watershed=not args.no_watershed,
            drop_border=not args.keep_border, cal_rel_unc=args.cal_unc / 100.0)
        entries = collect_entries(folder)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if not entries:
        parser.exit(1, "该文件夹下未找到图片文件。\n")
    print(f"共 {len(entries)} 个分析对象，比例尺 = {scaling} um/px，"
          f"粒径范围 = {args.min_d}–{max_d} um，分水岭 = {'开' if settings.watershed else '关'}")
    try:
        count = run_batch(folder, [(entry, settings) for entry in entries],
                          mode="batch_folder", cols=args.cols)
    except Exception as exc:
        parser.exit(1, f"批量导出失败: {exc}\n")
    if not count:
        parser.exit(1, "没有成功处理的图片，原有结果未变。\n")

    remember_inputs(scaling, max_d)
    print(f"\n已处理 {count}/{len(entries)} 个对象。结果在: {folder / RESULTS_NAME}")
    print("  - original/   : 原始图")
    print("  - overlay/    : 标注图（彩色轮廓）")
    print("  - histogram/  : SCI 风格单图直方图（含拟合）")
    print("  - data/       : 每张图 CSV + NPZ 数据")
    print("  - summary_stats.csv       : 汇总统计表")
    print("  - combined_figure.png     : SCI 组合直方图（(a)(b)(c) 标号，600dpi）")
    print("  - combined_sem_figure.png : SCI 组合标注电镜图")


if __name__ == "__main__":
    main()
