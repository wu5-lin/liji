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


def main():
    parser = argparse.ArgumentParser(description="交互式标定 SEM 比例尺")
    parser.add_argument("image", help="SEM 图像路径")
    parser.add_argument("--length", default="1",
                        help="标尺物理长度（如 20μm、50 nm），默认 1")
    parser.add_argument("--unit", default="um", help="输出单位（um），保留参数")
    parser.add_argument("--out", default=None,
                        help="将计算结果（um/px 数值）写入该文件")
    parser.add_argument("--x1", type=float, default=None)
    parser.add_argument("--y1", type=float, default=None)
    parser.add_argument("--x2", type=float, default=None)
    parser.add_argument("--y2", type=float, default=None)
    args = parser.parse_args()

    length_um = parse_phys(args.length)

    img = np.array(Image.open(args.image).convert("L"))
    h, w = img.shape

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
