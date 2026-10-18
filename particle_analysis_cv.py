# -*- coding: utf-8 -*-
"""
经典图像处理法粒径分析（Otsu/自适应阈值 + 分水岭分离粘连颗粒）

交互模式（默认）：
    打开预览窗口，通过滑块实时调节分割参数，关闭窗口后自动导出结果。
    滑块说明：
      - 阈值偏移:  0 = Otsu 自动阈值；负值/正值可微调灵敏度
      - 最小/最大粒径: 按等效直径过滤（um），排除噪声和大块
      - 分水岭:    1 开（分离粘连颗粒）/ 0 关
      - 反转:      1 反转前景（暗颗粒亮背景时使用）
      - 自适应:    1 使用局部自适应阈值（光照不均匀时使用，需配阈值偏移调节）

用法:
    python particle_analysis_cv.py <图片> --scaling 0.187 [--interactive]
    python particle_analysis_cv.py <图片> --scaling 0.187 --batch --offset 0 --min-d 1 --max-d 50 --watershed
"""
import argparse
import re
import sys
from pathlib import Path

import cv2
import matplotlib.pyplot as plt
from matplotlib.widgets import Slider, CheckButtons
import numpy as np
import pandas as pd
from PIL import Image
from scipy import ndimage as ndi
from skimage.feature import peak_local_max
from skimage.measure import label, regionprops

plt.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "Arial"]
plt.rcParams["axes.unicode_minus"] = False

# 分割/过滤常量（集中定义，避免魔法数字散落各处）
SPLIT_MIN_AREA_PX = 800       # 仅对面积大于此值的连通域尝试分水岭
FILL_HOLE_MAX_AREA_PX = 256   # 只填面积不超过此值的内部小孔
HYSTERESIS_MIN_DIFF = 15.0    # 阈值动程小于此值时不启用滞回
HYSTERESIS_MAX_MARGIN = 20.0  # 向背景侧延伸的最大灰度余量
HYSTERESIS_MARGIN_FRAC = 0.3  # 低阈值相对动程的延伸比例


_LENGTH_RE = re.compile(
    r"^([+-]?\d+(?:\.\d+)?(?:e[+-]?\d+)?)\s*(um|µm|μm|nm|mm)?$")


def parse_length_um(value):
    """解析长度字符串（'0.187'、'20μm'、'50 nm'、'1 mm'）为 um 数值；无效抛 ValueError。"""
    m = _LENGTH_RE.match(str(value).strip().lower())
    if not m:
        raise ValueError(f"无效的长度: '{value}'")
    val = float(m.group(1))
    unit = m.group(2)
    if unit == "nm":
        val /= 1000.0
    elif unit == "mm":
        val *= 1000.0
    return val


def parse_scaling(value):
    """argparse 类型：解析比例尺，支持 '0.187'、'20μm'、'50 nm' 等格式，统一为 um/px"""
    try:
        return parse_length_um(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"无效的比例尺: '{value}'")


def to_grayscale(img):
    if img.ndim == 3:
        return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    return img


def preprocess(gray):
    """轻度高斯去噪（CLAHE 会改变直方图干扰 Otsu 阈值，已弃用）"""
    return cv2.GaussianBlur(gray, (5, 5), 0)


def binary_mask(gray, offset=0, use_adaptive=False, invert=False,
                adaptive_block=51, adaptive_c=15, hysteresis=True):
    """返回二值图（True=颗粒）。
    全局阈值模式默认使用双阈值滞回（hysteresis）：
      t_high = Otsu + offset（亮核），t_low = t_high 向背景侧延伸 30% 动程
      低阈值连通域中只要含有一个高阈值像素即整体保留 —— 偏暗但明显的
      亮颗粒不再被全局阈值切掉，同时噪声仍被高阈值种子抑制。"""
    if use_adaptive:
        # 光照不均时使用局部阈值
        th = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV, adaptive_block, adaptive_c)
        mask = th > 0
        if invert:
            mask = ~mask
        return mask

    med = float(np.median(gray))
    otsu, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    t_high = int(otsu) + offset  # otsu 是阈值标量（retval），offset 正负微调

    if invert:
        mask_hi = gray < t_high
        if not hysteresis:
            return mask_hi
        diff = med - t_high
        margin = (min(HYSTERESIS_MAX_MARGIN, HYSTERESIS_MARGIN_FRAC * diff)
                  if diff >= HYSTERESIS_MIN_DIFF else 0.0)
        if margin <= 0:
            return mask_hi
        t_low = min(254, t_high + margin)
        mask_lo = gray < t_low
    else:
        mask_hi = gray > t_high
        if not hysteresis:
            return mask_hi
        diff = t_high - med
        margin = (min(HYSTERESIS_MAX_MARGIN, HYSTERESIS_MARGIN_FRAC * diff)
                  if diff >= HYSTERESIS_MIN_DIFF else 0.0)
        if margin <= 0:
            return mask_hi
        t_low = max(1, t_high - margin)
        mask_lo = gray > t_low

    # 滞回：低阈值连通域 ∩ 含高阈值种子 → 保留
    lab, n = ndi.label(mask_lo)
    if n == 0:
        return mask_hi
    seeds = np.unique(lab[mask_hi])
    seeds = seeds[seeds > 0]
    if len(seeds) == 0:
        return mask_hi
    lut = np.zeros(n + 1, dtype=bool)
    lut[seeds] = True
    return lut[lab]


def split_connected(mask, use_watershed=True, split_min_area=SPLIT_MIN_AREA_PX,
                    fill_holes=True):
    """
    对二值 mask 做连通域标记。
    - fill_holes: 填补颗粒内部孔洞（面积统计更准）；自适应阈值噪声大时不建议开
    - 开启分水岭时只对粘连的大区域（面积 > split_min_area px²）局部拆分：
      距离变换平滑后用 peak_local_max 找种子（间距按等效半径自适应），
      比单一全局比例阈值更能分开"哑铃/串珠"状团聚体，也不会吞掉小颗粒。
    返回标签数组（0=背景，1..N=颗粒）。
    """
    if fill_holes:
        # 只填小孔（≤256px²，颗粒内部噪点/小洞），保留大的封闭孔隙为背景
        # —— 全量填洞会把致密烧结结构的封闭孔隙也填掉，导致整场粘连
        filled = ndi.binary_fill_holes(mask)
        holes = filled & ~mask
        if holes.any():
            lab_h, n_h = ndi.label(holes)
            sizes_h = np.bincount(lab_h.ravel())
            small = np.zeros(n_h + 1, dtype=bool)
            small[1:][sizes_h[1:] <= FILL_HOLE_MAX_AREA_PX] = True
            mask = mask | (small[lab_h])
    labels = label(mask)
    if not use_watershed or labels.max() == 0:
        return labels

    areas = np.bincount(labels.ravel())
    slices = ndi.find_objects(labels)
    out = np.zeros_like(labels, dtype=np.int32)
    next_label = 1

    def copy_region(i, y0, y1, x0, x1):
        nonlocal next_label
        out[y0:y1, x0:x1][labels[y0:y1, x0:x1] == i] = next_label
        next_label += 1

    for i, sl in enumerate(slices, start=1):
        if sl is None:
            continue
        area_i = int(areas[i])
        y0, y1 = sl[0].start, sl[0].stop
        x0, x1 = sl[1].start, sl[1].stop
        sub = (labels[y0:y1, x0:x1] == i).astype(np.uint8)

        # 小区域或太细长（距离峰值 < 4px）的区域直接保留，不做分水岭
        dist = cv2.distanceTransform(sub, cv2.DIST_L2, 5)
        dmax = float(dist.max())
        if area_i <= split_min_area or dmax < 4.0:
            copy_region(i, y0, y1, x0, x1)
            continue

        r_eq = (area_i / np.pi) ** 0.5  # 等效半径
        # 网络状大连通区（烧结晶粒场）的 r_eq 严重失真：
        # 用距离变换的典型半宽 r_typ 估计真实晶粒尺寸来定种子参数
        dist_s = cv2.GaussianBlur(dist, (0, 0), 1.5)
        interior = dist_s[dist_s > 2.0]
        r_typ = float(np.median(interior)) if interior.size else 0.0
        seed_r = r_typ if r_typ > 0 else r_eq
        min_distance = int(min(max(4.0, min(0.5 * r_eq, max(4.0, seed_r))), 60))
        coords = peak_local_max(
            dist_s,
            min_distance=min_distance,
            threshold_abs=max(2.0, 0.3 * min(seed_r, r_eq)),
            labels=sub.astype(np.int32),
            exclude_border=False)
        coords = np.atleast_2d(coords)
        peaks = np.zeros_like(sub)
        if len(coords):
            peaks[coords[:, 0], coords[:, 1]] = 1
        n_seed, markers = cv2.connectedComponents(peaks)
        if n_seed <= 2:  # 只有背景+1个种子 → 无法拆分，原样保留
            copy_region(i, y0, y1, x0, x1)
            continue

        # connectedComponents 已给出正确的种子图「0=未知 / 1..k=距离峰种子」。
        # 切勿再 +1 —— 那会把连通域内部整片变成又一枚覆盖全域的种子，
        # 分水岭便无从在内部劈开（粘连颗粒永远拆不开）。
        rgb = cv2.cvtColor(sub * 255, cv2.COLOR_GRAY2BGR)
        ws = cv2.watershed(rgb, markers)
        # 背景(未知区)也会被 watershed 填充并分到某枚种子，按 sub 掩掉，
        # 只保留颗粒内部的盆地划分。
        ws[sub == 0] = 0
        # -1 是分水岭脊线；必须用 4 连通计数，8 连通会把窄脊线对角“漏接”
        # 而把相邻两个盆地并回同一个连通域。
        sub_labels = label(ws > 0, connectivity=1)
        for sl_i in range(1, sub_labels.max() + 1):
            out[y0:y1, x0:x1][sub_labels == sl_i] = next_label
            next_label += 1
    return out


def analyze(mask, labels, scaling, min_d, max_d, drop_border=True, gray=None):
    """
    统计颗粒特征（一次性 regionprops，避免逐标签全图扫描）。
    drop_border=True 时剔除接触图像边缘的颗粒（截断颗粒面积不准，
    SCI 论文统计常规做法）。
    gray 提供时自动抑制比例尺条（亮色实心宽矩形）。
    返回 (df, keep_mask)。
    """
    n = int(labels.max())
    keep = np.zeros(n, dtype=bool)
    h, w = labels.shape
    if n == 0:
        return pd.DataFrame(), keep
    rows = []
    for props in regionprops(labels.astype(np.int32), intensity_image=gray):
        i = props.label
        area_px = props.area
        d_px = 2.0 * (area_px / np.pi) ** 0.5
        d_um = d_px * scaling
        if d_um < min_d or d_um > max_d:
            continue
        bb = props.bbox  # min_row, min_col, max_row, max_col
        touches_border = bb[0] == 0 or bb[1] == 0 or bb[2] >= h or bb[3] >= w
        if drop_border and touches_border:
            continue
        # 比例尺条：亮色、实心（extent 高）、细长（宽高比大）
        if gray is not None:
            major = max(props.axis_major_length, 1e-6)
            aspect = major / max(props.axis_minor_length, 1e-6)
            if (props.extent > 0.90 and aspect > 3.0
                    and props.intensity_mean > 200):
                continue

        keep[i - 1] = True
        # solidity：OpenCV 凸包栅格化（比 skimage 快 ~20 倍，定义一致）
        rh, cw = bb[2] - bb[0], bb[3] - bb[1]
        pts = (props.coords[:, ::-1] - [bb[1], bb[0]]).astype(np.float32)
        hull = cv2.convexHull(np.ascontiguousarray(pts.reshape(-1, 1, 2)))
        canvas = np.zeros((rh, cw), np.uint8)
        cv2.fillPoly(canvas, [hull.astype(np.int32)], 1)
        convex_area = int(cv2.countNonZero(canvas))
        solidity = area_px / convex_area if convex_area > 0 else 1.0
        rows.append({
            "mask_index": i - 1,
            "area": area_px * scaling ** 2,
            "area_px": area_px,
            "equivalent_diameter_area": d_um,
            "equivalent_diameter_area_px": d_px,
            "axis_major_length": props.axis_major_length * scaling,
            "axis_minor_length": props.axis_minor_length * scaling,
            "eccentricity": props.eccentricity,
            "solidity": float(solidity),
            "perimeter": props.perimeter * scaling,
            "perimeter_px": props.perimeter,
            "extent": props.extent,
            "touches_border": touches_border,
            "centroid-0": props.centroid[0],
            "centroid-1": props.centroid[1],
            "bbox-0": bb[0],
            "bbox-1": bb[1],
            "bbox-2": bb[2],
            "bbox-3": bb[3],
            "scaling [unit/px]": scaling,
            "unit": "um",
            "passed_filter": True,
        })
    return pd.DataFrame(rows), keep


def load_masks_npz(npz_path):
    """读取结果掩膜，返回 (N, H, W) 布尔栈（NP-SAM 惯例，refine/visualize 按此迭代）。
    兼容两种存储：新版 'labels'+'keep_ids'（体积小约50倍）与旧版密集 'array'。"""
    data = np.load(str(npz_path))
    files = getattr(data, "files", [])
    if "array" in files:
        arr = data["array"]
        # 旧格式若为 (H, W, N)（N 远小于 H/W），转为 (N, H, W)
        if arr.ndim == 3 and arr.shape[-1] < max(arr.shape[0], arr.shape[1]):
            arr = np.moveaxis(arr, -1, 0)
        return arr
    lab = data["labels"]
    ids = data["keep_ids"]
    if len(ids) == 0:
        return np.zeros((0,) + lab.shape, dtype=bool)
    return np.stack([lab == int(i) for i in ids], axis=0)


def export_results(out_dir, stem, gray, labels, df, keep, meta=None):
    """导出结果（分文件夹存放，整洁不混乱）：
      data/{stem}.csv|.npz  original/{stem}.png  overlay/{stem}.png  histogram/{stem}.png
    CSV 头部嵌入溯源元数据（# 注释行：git commit/原图 SHA-1/标定/分割参数），
    见 provenance.py；全部图像使用 Agg 离屏渲染（无 pyplot，可在后台线程安全调用）。"""
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from provenance import write_csv_with_meta

    out_dir = Path(out_dir)
    d_data = out_dir / "data"
    d_orig = out_dir / "original"
    d_over = out_dir / "overlay"
    d_hist = out_dir / "histogram"
    for d in (d_data, d_orig, d_over, d_hist):
        d.mkdir(parents=True, exist_ok=True)

    # CSV（# 溯源头部 + UTF-8-SIG；pandas 读取用 provenance.read_result_csv）
    csv_path = d_data / f"{stem}.csv"
    write_csv_with_meta(df, csv_path, meta or {"image_stem": stem})

    # npz：只存标签图+保留的标签 id（读取时用 load_masks_npz 还原掩膜栈）
    keep_ids = (np.where(keep)[0] + 1).astype(np.int32)
    np.savez(d_data / f"{stem}.npz", labels=labels.astype(np.int32),
             keep_ids=keep_ids)

    # 原始图（灰度）+ 轮廓标注图（SCI 风格，不遮挡组织）
    # 注意：cv2.imwrite 不支持中文路径，须用 imencode+tofile
    def _imwrite(path, img_bgr_or_gray):
        ok, buf = cv2.imencode(path.suffix, img_bgr_or_gray)
        if ok:
            buf.tofile(str(path))
        return ok

    _imwrite(d_orig / f"{stem}.png", gray)
    overlay_path = d_over / f"{stem}.png"
    try:
        from sci_figures import annotate_overlay
        ann = annotate_overlay(gray, labels, keep_ids)
        _imwrite(overlay_path, cv2.cvtColor(ann, cv2.COLOR_RGB2BGR))
    except Exception as e:
        print(f"[警告] 标注图生成失败: {e}")

    # 直方图（SCI 出版风格：英文、统计框、log-normal 拟合；Agg 离屏渲染）
    # 单栏 89mm 精确宽度 + 600dpi PNG + 矢量 PDF（字体嵌入）
    from sci_figures import (setup_pub_style, pub_histogram,
                             _save_pub, SINGLE_COL_IN)
    setup_pub_style()
    fig = Figure(figsize=(SINGLE_COL_IN, SINGLE_COL_IN * 0.81))
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    if len(df) > 0:
        d = df["equivalent_diameter_area"].values.astype(float)
        pub_histogram(ax, d, name=stem)
    else:
        ax.set_xlabel("Equivalent diameter ($\\mu$m)")
        ax.set_ylabel("Number of particles")
        ax.set_title(stem)
    fig.tight_layout(pad=0.5)
    hist_path = d_hist / f"{stem}.png"
    _save_pub(fig, hist_path, also_pdf=True)

    return csv_path, overlay_path, hist_path


def _count_segments(line):
    """一维线上非零标签段数（每段 = 一颗晶粒/颗粒穿过该测试线）。"""
    if line.size == 0:
        return 0
    nz = line != 0
    return int(np.count_nonzero(nz[:-1] & ~nz[1:])) + int(nz[-1])


def astm_grain_size(labels, scaling, keep_ids=None):
    """计算 ASTM E112 晶粒度 G 值与平均截距长度（SEM 直接物理尺度，等效 1× 放大）。

    面积法（Planimetric）：G = 3.321928·log10(N_A) - 2.954，N_A = 晶粒数/mm²
    截距法（Heyn/Abrams）：G = -6.643856·log10(l̄/1000) - 3.288，l̄ = 平均截距(µm)

    注意：晶粒度 G 仅对「抛光截面晶粒」（连续暗晶界）有意义；
    对分散粉末/断口颗粒图，该值只反映颗粒截面尺寸，不代表晶粒度。

    labels: 标签图（0=背景，1..N=晶粒/颗粒）
    scaling: um/px
    keep_ids: 保留的标签 id 数组（None=全部），通常传 analyze() 过滤后的 id
    返回 dict：n_grains / N_A / G_area / G_intercept / mean_intercept_um / n_lines
    """
    if labels is None or labels.max() == 0:
        return {"n_grains": 0, "N_A": None, "G_area": None,
                "G_intercept": None, "mean_intercept_um": None}

    if keep_ids is not None:
        ids = np.asarray(keep_ids, dtype=np.int32)
        ids = ids[(ids >= 1) & (ids <= int(labels.max()))]
        if ids.size == 0:
            return {"n_grains": 0, "N_A": None, "G_area": None,
                    "G_intercept": None, "mean_intercept_um": None}
        lut = np.zeros(int(labels.max()) + 1, dtype=np.int32)
        lut[ids] = np.arange(1, ids.size + 1)
        lab = lut[labels]
    else:
        lab = labels.astype(np.int32)

    N = int(lab.max())
    h, w = lab.shape

    # ---- 面积法 ----
    areas_px = np.bincount(lab.ravel())
    total_area_mm2 = float(areas_px[1:].sum()) * scaling ** 2 * 1e-6
    N_A = N / total_area_mm2 if total_area_mm2 > 0 else None
    G_area = 3.321928 * np.log10(N_A) - 2.954 if (N_A and N_A > 0) else None

    # ---- 截距法（Heyn）----
    # 平均截距 l̄ = 总测试线长 / 晶界交点数 P；每颗晶粒被测试线穿过贡献 2 个
    # 晶界交点（进入 + 离开），故 P = 2 × 非零段数（段数=沿线晶粒穿越数）。
    n_lines = 8
    seg = 0
    for r in np.linspace(1, h - 2, n_lines).astype(int):
        seg += _count_segments(lab[r, :])
    for c in np.linspace(1, w - 2, n_lines).astype(int):
        seg += _count_segments(lab[:, c])
    L_um = (n_lines * w + n_lines * h) * scaling
    P = 2 * seg
    mean_intercept_um = L_um / P if P > 0 else None
    G_intercept = None
    if mean_intercept_um and mean_intercept_um > 0:
        G_intercept = -6.643856 * np.log10(mean_intercept_um / 1000.0) - 3.288

    return {
        "n_grains": N,
        "N_A": float(N_A) if N_A else None,
        "G_area": float(G_area) if G_area is not None else None,
        "G_intercept": float(G_intercept) if G_intercept is not None else None,
        "mean_intercept_um": float(mean_intercept_um) if mean_intercept_um else None,
        "n_lines": n_lines,
    }


def print_stats(df, labels=None, scaling=None, keep=None, cal_rel_unc=0.0):
    """打印统计结果。cal_rel_unc: 标定相对不确定度（如 0.015 = ±1.5%），>0 时
    额外报告合成不确定度：长度量 u_c = √(u_stat² + (cal_rel·x)²)，U95 = 2·u_c (k=2)；
    G 值 u(G) = 2.885·cal_rel（N_A ∝ 1/scaling²、l̄ ∝ scaling，推导见 README）。"""
    from sci_figures import compute_stats
    d = df["equivalent_diameter_area"]
    s = compute_stats(d.values.astype(float))
    print("\n========== 粒径分析结果 ==========")
    print(f"颗粒总数: {s.get('n', 0)}")
    if s.get("n", 0) > 0:
        print(f"等效直径 (D_eq, um):")
        print(f"  平均值: {s['mean']:.3f} ± {s['std']:.3f}  (σ, n-1)")
        print(f"  中位数: {s['d50']:.3f}")
        print(f"  最小值: {d.min():.3f}")
        print(f"  最大值: {s['dmax']:.3f}")
        print(f"  D10: {s['d10']:.3f}")
        print(f"  D50: {s['d50']:.3f}")
        print(f"  D90: {s['d90']:.3f}")
        print(f"  变异系数 CV: {s['cv']:.1f}%")
        print(f"  95% 置信区间: [{s['ci95_low']:.3f}, {s['ci95_high']:.3f}] um")
        if cal_rel_unc and cal_rel_unc > 0:
            n = s["n"]
            u_stat = s["std"] / np.sqrt(n) if n > 1 else 0.0
            u_c = float(np.sqrt(u_stat ** 2 + (cal_rel_unc * s["mean"]) ** 2))
            u_c50 = float(np.sqrt((1.2533 * u_stat) ** 2
                                  + (cal_rel_unc * s["d50"]) ** 2))
            print(f"  合成不确定度（含标定 ±{cal_rel_unc * 100:.1f}%，k=2 约 95%）:")
            print(f"    平均值: {s['mean']:.3f} ± {2 * u_c:.3f} um")
            print(f"    D50:    {s['d50']:.3f} ± {2 * u_c50:.3f} um")
        # ASTM E112 晶粒度（仅抛光截面晶粒图有意义）
        if labels is not None and scaling is not None:
            keep_ids = (np.where(keep)[0] + 1).astype(int) if keep is not None else None
            g = astm_grain_size(labels, scaling, keep_ids=keep_ids)
            print("ASTM E112 晶粒度（仅抛光截面晶粒图有意义）:")
            if g.get("G_area") is not None:
                print(f"  晶粒数密度 N_A: {g['N_A']:.4g} 晶粒/mm²")
                print(f"  晶粒度 G (面积法): {g['G_area']:.2f}")
            if g.get("G_intercept") is not None:
                print(f"  平均截距 l̄: {g['mean_intercept_um']:.3f} µm")
                print(f"  晶粒度 G (截距法): {g['G_intercept']:.2f}")
            if cal_rel_unc and cal_rel_unc > 0:
                uG = 2.885 * cal_rel_unc
                print(f"  G 值标定不确定度 u(G): ±{uG:.3f}"
                      f"（k=2 扩展 ±{2 * uG:.3f}）")
        # Log-normal 拟合参数
        try:
            from scipy.stats import lognorm
            sigma, loc, scale = lognorm.fit(d, floc=0)
            # floc=0 时拟合中位数 = scale；exp(loc) 恒为 1（loc 被固定）
            d50_ln = float(scale)
            print(f"Log-normal fit: D50={d50_ln:.2f} um, sigma={sigma:.3f}")
        except Exception:
            pass
        if "solidity" in df.columns:
            print(f"圆形度 solidity: {df['solidity'].mean():.3f}")
        if "eccentricity" in df.columns:
            print(f"偏心率 eccentricity: {df['eccentricity'].mean():.3f}")
    print("==================================")


def interactive(gray, scaling, out_dir, stem, image_path=None, cal_rel_unc=0.0):
    """交互式调参窗口"""
    plt.switch_backend("QtAgg")  # 仅在需要交互窗口时才启用 GUI 后端
    h, w = gray.shape
    prep = preprocess(gray)

    fig = plt.figure(figsize=(12, 8))
    ax_img = fig.add_axes([0.05, 0.30, 0.90, 0.62])
    ax_img.imshow(gray, cmap="gray")
    ax_img.set_title("分割预览（关闭窗口后导出结果）", fontsize=13)
    ax_img.axis("off")

    ax_overlay = fig.add_axes([0.05, 0.05, 0.90, 0.20])
    ax_overlay.axis("off")

    # 滑块（最小/最大粒径只影响过滤，不触发重新分割）
    ax_off = fig.add_axes([0.05, 0.05, 0.30, 0.03])
    s_off = Slider(ax_off, "阈值偏移", -60, 60, valinit=0, valstep=1)
    ax_mind = fig.add_axes([0.40, 0.05, 0.25, 0.03])
    s_mind = Slider(ax_mind, "最小粒径(um)", 0, 20, valinit=0, valstep=0.1)
    ax_maxd = fig.add_axes([0.70, 0.05, 0.25, 0.03])
    s_maxd = Slider(ax_maxd, "最大粒径(um)", 1, 200, valinit=20, valstep=1)

    ax_watershed = fig.add_axes([0.05, 0.02, 0.16, 0.02])
    cb_watershed = CheckButtons(ax_watershed, ["分水岭"], [True])
    ax_invert = fig.add_axes([0.24, 0.02, 0.16, 0.02])
    # 自动判断反转：Otsu 前景占比过高说明颗粒为暗色（背景亮）
    otsu_t, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    auto_invert = bool((gray > otsu_t).mean() > 0.55)
    if auto_invert:
        print("检测到前景占比过高，已自动勾选“反转前景”（暗色颗粒）")
    cb_invert = CheckButtons(ax_invert, ["反转前景"], [auto_invert])
    ax_adaptive = fig.add_axes([0.43, 0.02, 0.16, 0.02])
    cb_adaptive = CheckButtons(ax_adaptive, ["自适应阈值"], [False])
    ax_border = fig.add_axes([0.62, 0.02, 0.20, 0.02])
    cb_border = CheckButtons(ax_border, ["去除边缘颗粒"], [True])

    state = {"labels": np.zeros((h, w), dtype=np.int32), "mask": None}

    def segment():
        adaptive = cb_adaptive.get_status()[0]
        mask = binary_mask(
            prep, offset=int(s_off.val),
            use_adaptive=adaptive,
            invert=cb_invert.get_status()[0])
        labels = split_connected(
            mask, use_watershed=cb_watershed.get_status()[0],
            fill_holes=not adaptive)
        state["labels"], state["mask"] = labels, mask

    def refresh():
        labels = state.get("labels")
        if labels is None:
            return
        df, keep = analyze(gray, labels, scaling, s_mind.val,
                           s_maxd.val,
                           drop_border=cb_border.get_status()[0],
                           gray=gray)
        state["df"], state["keep"] = df, keep
        n = int(keep.sum())

        # 叠加预览（查表法一次成型）
        idxs = np.where(keep)[0] + 1
        rng = np.random.RandomState(42)
        lut = np.zeros((int(labels.max()) + 1, 3), dtype=np.float32)
        lut[idxs] = rng.rand(n, 3)
        overlay = lut[labels]
        ax_img.clear()
        ax_img.imshow(gray, cmap="gray", alpha=0.7)
        ax_img.imshow(overlay, alpha=0.6)
        ax_img.set_title(f"分割预览：{n} 个颗粒（关闭窗口导出结果）", fontsize=13)
        ax_img.axis("off")
        if len(df) > 0:
            d = df["equivalent_diameter_area"]
            ax_overlay.clear()
            ax_overlay.axis("off")
            ax_overlay.text(0.01, 0.5,
                            f"保留 {n} 个 | 平均 {d.mean():.2f} | 中位 {d.median():.2f} | "
                            f"D50 {d.quantile(0.5):.2f} um",
                            transform=ax_overlay.transAxes, fontsize=11)
        fig.canvas.draw_idle()

    def redraw(_=None):
        segment()
        refresh()

    # 防抖：拖动滑块时只在停顿 250ms 后重新分割，界面不卡顿
    timer = fig.canvas.new_timer(interval=250)
    timer.single_shot = True

    def _timer_fire():
        redraw()

    def schedule_redraw(_=None):
        if timer.running:
            timer.stop()
        timer.start()

    timer.add_callback(_timer_fire)

    s_off.on_changed(schedule_redraw)
    s_mind.on_changed(refresh)   # 只需重新过滤，无需重新分割
    s_maxd.on_changed(refresh)
    cb_watershed.on_clicked(redraw)
    cb_invert.on_clicked(redraw)
    cb_adaptive.on_clicked(redraw)
    cb_border.on_clicked(refresh)

    redraw()
    plt.show()
    timer.stop()

    if "df" not in state or "keep" not in state:
        print("未完成分割（窗口已关闭），未导出结果")
        return

    # 关窗后按最终控件状态再算一次，保证导出与所见一致
    redraw()
    df, keep = state["df"], state["keep"]
    if len(df) == 0:
        print("警告：当前参数下未找到任何颗粒，未导出结果")
        return

    from provenance import build_meta
    meta = build_meta(image_path=image_path, scaling=scaling, params={
        "mode": "interactive",
        "offset": int(s_off.val),
        "min_d_um": float(s_mind.val),
        "max_d_um": float(s_maxd.val),
        "watershed": bool(cb_watershed.get_status()[0]),
        "invert": bool(cb_invert.get_status()[0]),
        "adaptive": bool(cb_adaptive.get_status()[0]),
        "drop_border": bool(cb_border.get_status()[0]),
        "cal_rel_unc": cal_rel_unc,
    })
    csv_path, overlay_path, hist_path = export_results(
        out_dir, stem, gray, state["labels"], df, keep, meta=meta)
    print(f"CSV: {csv_path}")
    print(f"叠加图: {overlay_path}")
    print(f"直方图: {hist_path}")
    print_stats(df, state["labels"], scaling, state["keep"],
                cal_rel_unc=cal_rel_unc)


def main():
    parser = argparse.ArgumentParser(description="经典图像处理法粒径分析")
    parser.add_argument("image", help="SEM 图像路径")
    parser.add_argument("--scaling", type=parse_scaling, default=0.187,
                        help="比例尺 um/px（支持 20μm、50 nm 等格式），默认 0.187")
    parser.add_argument("--output", default=None, help="输出目录（默认图片同目录 NP-SAM_results）")
    parser.add_argument("--batch", action="store_true", help="命令行模式（不弹窗）")
    parser.add_argument("--offset", type=int, default=0, help="阈值偏移（batch 模式）")
    parser.add_argument("--adaptive", action="store_true", help="自适应阈值（batch 模式）")
    parser.add_argument("--invert", action="store_true", help="强制反转前景（batch 模式）")
    parser.add_argument("--no-invert", action="store_true", help="强制不反转前景（关闭自动检测）")
    parser.add_argument("--no-watershed", action="store_true", help="关闭分水岭（batch 模式）")
    parser.add_argument("--keep-border", action="store_true",
                        help="保留接触图像边缘的颗粒（默认剔除，截断颗粒面积不准）")
    parser.add_argument("--min-d", type=float, default=0.5, help="最小粒径 um（batch 模式）")
    parser.add_argument("--max-d", type=float, default=20, help="最大粒径 um（默认 20，排除标尺等大块）")
    parser.add_argument("--cal-unc", type=float, default=1.5,
                        help="标定相对不确定度 %%（默认 1.5，半高插值法实测离散度；0 = 不报告合成不确定度）")
    args = parser.parse_args()

    image_path = Path(args.image)
    if not image_path.exists():
        print(f"错误: 图片不存在 {image_path}")
        sys.exit(1)

    out_dir = Path(args.output) if args.output else image_path.parent / "NP-SAM_results"
    stem = image_path.stem

    with Image.open(image_path) as im:
        img = np.array(im.convert("RGB"))
    gray = to_grayscale(img)
    prep = preprocess(gray)

    if args.batch:
        # 电镜晶粒一般为亮色：默认亮色前景；暗颗粒图用 --invert 反转
        invert = args.invert
        mask = binary_mask(prep, offset=args.offset, use_adaptive=args.adaptive,
                           invert=invert)
        labels = split_connected(mask, use_watershed=not args.no_watershed,
                                 fill_holes=not args.adaptive)
        df, keep = analyze(gray, labels, args.scaling, args.min_d, args.max_d,
                           drop_border=not args.keep_border, gray=gray)
        if len(df) == 0:
            print("警告：未找到任何颗粒，尝试调整阈值/反转参数")
            sys.exit(1)
        from provenance import build_meta
        meta = build_meta(image_path=image_path, scaling=args.scaling, params={
            "mode": "batch",
            "offset": args.offset,
            "min_d_um": args.min_d,
            "max_d_um": args.max_d,
            "watershed": not args.no_watershed,
            "invert": invert,
            "adaptive": bool(args.adaptive),
            "drop_border": not args.keep_border,
            "cal_rel_unc": args.cal_unc / 100.0,
        })
        csv_path, overlay_path, hist_path = export_results(
            out_dir, stem, gray, labels, df, keep, meta=meta)
        print(f"CSV: {csv_path}")
        print(f"叠加图: {overlay_path}")
        print(f"直方图: {hist_path}")
        print_stats(df, labels, args.scaling, keep,
                    cal_rel_unc=args.cal_unc / 100.0)
    else:
        interactive(gray, args.scaling, out_dir, stem, image_path=image_path,
                    cal_rel_unc=args.cal_unc / 100.0)


if __name__ == "__main__":
    main()