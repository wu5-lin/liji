# -*- coding: utf-8 -*-
"""
交互式标定 SEM 图像比例尺：
在弹出窗口中，按住鼠标左键从标尺条一端拖到另一端（或框住标尺条），
程序根据拖选距离和输入的物理长度自动计算 um/px。

用法: python select_scalebar.py <图片路径> --length 20 [--unit um] [--out 结果文件]
支持命令行直接给坐标（无 GUI 场景）: --x1 --y1 --x2 --y2
"""
import argparse
import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use("QtAgg")
import matplotlib.pyplot as plt
from matplotlib.widgets import RectangleSelector
import numpy as np
from PIL import Image

plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "Arial"]
plt.rcParams["axes.unicode_minus"] = False


def parse_phys(value):
    """解析 '20μm'、'50 nm'、'1 mm' 等为 um 数值"""
    import re
    s = str(value).strip().lower()
    m = re.match(r"^([+-]?\d+(?:\.\d+)?(?:e[+-]?\d+)?)\s*(um|µm|μm|nm|mm)?$", s)
    if not m:
        raise ValueError(f"无效长度: '{value}'")
    val = float(m.group(1))
    unit = m.group(2)
    if unit == "nm":
        val /= 1000.0
    elif unit == "mm":
        val *= 1000.0
    return val


def _longest_run(mask):
    """1D bool 数组中最长连续 True 段，返回 (start, length)；无则 None"""
    if not mask.any():
        return None
    arr = np.concatenate(([0], mask.astype(np.int8), [0]))
    edges = np.flatnonzero(np.diff(arr))
    starts = edges[0::2]
    ends = edges[1::2]
    if len(starts) == 0:
        return None
    k = int(np.argmax(ends - starts))
    return int(starts[k]), int(ends[k] - starts[k])


def detect_scalebar_auto(gray, top_frac=0.55, bright_thr=232, min_run=80,
                         min_contrast=40):
    """自动检测 SEM 图下方标尺白板，半高插值亚像素定边，返回标尺像素宽度。

    与网页端 ai-particle-size-analyzer 的 detectScaleBar 同算法：标尺白板是饱和
    平台（灰度 241~255），阈值法定边会被 JPEG 振铃带偏 ~10%，半高插值才是稳定口径。
    返回 dict(row, left, right, width_px)；未检出返回 None。"""
    h, w = gray.shape
    # 1) 下方区域逐行找最长连续白板
    best = None  # (y, x0, length)
    for y in range(int(h * top_frac), h):
        run = _longest_run(gray[y] > bright_thr)
        if run is None or run[1] < min_run:
            continue
        if best is None or run[1] > best[1]:
            best = (y, run[0], run[1])
    if best is None:
        return None
    y0, x0, ln = best
    # 2) 白板 ±45px 亮度剖面（多行平均）
    xa = max(0, x0 - 45)
    xb = min(w, x0 + ln + 45)
    ya = max(0, y0 - 3)
    yb = min(h, y0 + 17)
    n = xb - xa
    if n < 60:
        return None
    prof = gray[ya:yb, xa:xb].mean(axis=0).astype(np.float64)
    # 3) 背景（两端各 25 点中位数）与峰值（平台区 75 分位）
    edge = np.concatenate([prof[:25], prof[n - 25:]])
    bg = float(np.median(edge))
    pa = max(0, x0 - xa - 10)
    pb = min(n, x0 - xa + ln + 10)
    peak = float(np.percentile(prof[pa:pb], 75))
    if peak - bg < min_contrast:
        return None
    # 4) 半高插值定左右边缘
    half = bg + 0.5 * (peak - bg)
    L = x0 - xa - 1
    while L > 0 and prof[L] > half:
        L -= 1
    denom = float(prof[L + 1] - prof[L])
    tL = (prof[L + 1] - half) / denom if denom != 0 else 1.0
    left_px = L + tL
    R = x0 - xa + ln
    while R < n - 1 and prof[R] > half:
        R += 1
    denom = float(prof[R] - prof[R - 1])
    tR = (half - prof[R - 1]) / denom if denom != 0 else 1.0
    right_px = R - 1 + tR
    return {
        "row": int(y0),
        "left": float(xa + left_px),
        "right": float(xa + right_px),
        "width_px": float(right_px - left_px),
    }


def main():
    parser = argparse.ArgumentParser(description="交互式/自动标定 SEM 比例尺")
    parser.add_argument("image", help="SEM 图像路径")
    parser.add_argument("--length", default="1",
                        help="标尺物理长度（如 20μm、50 nm），默认 1")
    parser.add_argument("--unit", default="um", help="输出单位（um），保留参数")
    parser.add_argument("--out", default=None,
                        help="将计算结果（um/px 数值）写入该文件")
    parser.add_argument("--auto", action="store_true",
                        help="自动检测标尺白板（半高插值亚像素定边），无需手动框选")
    parser.add_argument("--x1", type=float, default=None)
    parser.add_argument("--y1", type=float, default=None)
    parser.add_argument("--x2", type=float, default=None)
    parser.add_argument("--y2", type=float, default=None)
    args = parser.parse_args()

    length_um = parse_phys(args.length)

    img = np.array(Image.open(args.image).convert("L"))
    h, w = img.shape

    # ---- 自动检测标尺（半高插值），失败则提示改用手动框选 ----
    if args.auto:
        bar = detect_scalebar_auto(img)
        if bar is None:
            print("自动检测失败：未在图像下方找到标尺白板。请改用交互式手动框选。",
                  file=sys.stderr)
            sys.exit(1)
        scaling = length_um / bar["width_px"]
        print(f"标尺长度: {length_um:g} um, 自动测得标尺宽度: {bar['width_px']:.2f} px")
        print(f"SCALING: {scaling:.6f}")
        if args.out:
            Path(args.out).write_text(str(scaling), encoding="utf-8")
            print(f"计算的比例尺已写入: {args.out}")
        return

    points = {}
    if all(v is not None for v in (args.x1, args.y1, args.x2, args.y2)):
        dist_px = math.hypot(args.x2 - args.x1, args.y2 - args.y1)
        scaling = length_um / dist_px
        print(f"标尺长度: {length_um:g} um, 拖选距离: {dist_px:.2f} px")
        print(f"SCALING: {scaling:.6f}")
        if args.out:
            Path(args.out).write_text(str(scaling), encoding="utf-8")
        return

    fig, ax = plt.subplots(figsize=(10, 8))
    ax.imshow(img, cmap="gray")
    ax.set_title("按住鼠标左键：从标尺条一端拖到另一端（或框住标尺条）", fontsize=12)
    ax.set_xlabel("x (px)")
    ax.set_ylabel("y (px)")

    result = {}

    def onselect(eclick, erelease):
        dx = erelease.xdata - eclick.xdata
        dy = erelease.ydata - eclick.ydata
        dist_px = math.hypot(dx, dy)
        scaling = length_um / dist_px
        result["scaling"] = scaling
        ax.set_title(
            f"距离: {dist_px:.2f} px | 比例尺: {scaling:.4f} um/px "
            f"（标尺 {length_um:g} um；关闭窗口继续/按 Q 重选）",
            fontsize=12,
        )
        fig.canvas.draw_idle()

    rs = RectangleSelector(
        ax, onselect, useblit=True, button=[1],
        minspanx=3, minspany=3, spancoords="data", interactive=False,
    )

    plt.tight_layout()
    plt.show()

    if "scaling" in result:
        scaling = result["scaling"]
        print(f"标尺长度: {length_um:g} um, 拖选距离已记录")
        print(f"SCALING: {scaling:.6f}")
        if args.out:
            Path(args.out).write_text(str(scaling), encoding="utf-8")
        print(f"计算的比例尺已写入: {args.out}" if args.out else "")
    else:
        print("未完成标定（未拖选标尺），退出")
        sys.exit(1)


if __name__ == "__main__":
    main()
