# -*- coding: utf-8 -*-
"""
SCI 论文级绘图工具：
  - setup_pub_style()         : 出版级 rcParams（Arial/Times、600dpi、内向刻度）
  - split_composite(rgb)      : 自动切分组合电镜图（检测黑色分隔沟道，行优先返回子图）
  - pub_histogram(ax, ...)    : 单幅 SCI 风格粒径直方图（log-normal 拟合+统计框，无图例遮挡）
  - make_combined_histograms(): N 图组合直方图，带 (a)(b)(c) 面板标号
  - annotate_overlay()        : 灰度 SEM + 彩色轮廓线标注图（不遮挡组织细节）
  - make_combined_annotated() : N 图组合标注电镜图（面板标号）
"""
from pathlib import Path

import numpy as np
import cv2
import matplotlib
import matplotlib.patheffects
import matplotlib.pyplot as plt
from scipy.stats import lognorm

# 面板标号字母表（组合图 (a)(b)(c)… 共用）
PANEL_LETTERS = "abcdefghijklmnopqrstuvwxyz"


def setup_cjk_font():
    """交互/绘图脚本统一中文字体（负号不显示为方块），避免各处重复设置 rcParams。"""
    matplotlib.rcParams["font.sans-serif"] = ["SimHei", "Microsoft YaHei", "Arial"]
    matplotlib.rcParams["axes.unicode_minus"] = False


def setup_pub_style():
    """高水平 SCI 期刊常用绘图样式（Arial、600dpi、内向刻度、去顶框线）"""
    matplotlib.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "Times New Roman",
                            "Microsoft YaHei", "SimHei",
                            "STIXGeneral", "DejaVu Sans"],
        "mathtext.fontset": "stix",
        "axes.linewidth": 1.0,
        "axes.labelsize": 11,
        "axes.titlesize": 11,
        "xtick.labelsize": 9,
        "ytick.labelsize": 9,
        "xtick.direction": "in",
        "ytick.direction": "in",
        "xtick.top": False,
        "ytick.right": True,
        "xtick.minor.visible": True,
        "ytick.minor.visible": True,
        "xtick.major.size": 4.0,
        "ytick.major.size": 4.0,
        "xtick.minor.size": 2.2,
        "ytick.minor.size": 2.2,
        "xtick.major.pad": 3.0,
        "ytick.major.pad": 3.0,
        "legend.frameon": False,
        "axes.unicode_minus": False,
        "savefig.dpi": 600,
        "figure.dpi": 100,
    })


def split_composite(rgb, dark_thr=60, frac=0.90, min_line=2, min_panel=200):
    """
    自动切分组合电镜图（面板间为黑色分隔沟道，如 2x2 四拼图）。
    返回按行优先排列的子图裁剪框 [(r0,r1,c0,c1), ...]；单张图返回整幅。
    """
    gray = rgb if rgb.ndim == 2 else np.asarray(rgb).mean(axis=2)
    h, w = gray.shape
    dark = gray < dark_thr

    def find_lines(frac_arr):
        hit = frac_arr >= frac
        lines, s = [], None
        for i, m in enumerate(hit):
            if m and s is None:
                s = i
            elif not m and s is not None:
                if i - s >= min_line:
                    lines.append((s, i))
                s = None
        if s is not None and len(hit) - s >= min_line:
            lines.append((s, len(hit)))
        return lines

    row_lines = find_lines(dark.mean(axis=1))
    col_lines = find_lines(dark.mean(axis=0))

    def segments(lines, total):
        bounds = [0]
        for s, e in lines:
            bounds += [s, e]
        bounds.append(total)
        return [(bounds[i], bounds[i + 1])
                for i in range(0, len(bounds) - 1, 2)
                if bounds[i + 1] - bounds[i] >= min_panel]

    rsegs = segments(row_lines, h)
    csegs = segments(col_lines, w)
    if not rsegs:
        rsegs = [(0, h)]
    if not csegs:
        csegs = [(0, w)]

    panels = []
    for r0, r1 in rsegs:
        for c0, c1 in csegs:
            panels.append((r0, r1, c0, c1))
    return panels


def _hist_bins(d):
    """x 轴自适应：细分箱覆盖到数据上限（至少 4um；>30um 时改用 1um 箱）"""
    dmax = float(np.max(d))
    fine_end = max(4.0, np.ceil(dmax * 1.1 / 0.5) * 0.5)
    step = 0.5 if fine_end <= 30 else 1.0
    bins = np.arange(0, fine_end + step, step)
    if dmax > fine_end:
        tail_step = 2.0 if step == 0.5 else 4.0
        tail_end = np.ceil((dmax * 1.05 + tail_step) / tail_step) * tail_step
        bins = np.concatenate([bins, np.arange(fine_end + tail_step,
                                               tail_end + tail_step, tail_step)])
    return bins


def _hist_xlim(d):
    """x 轴上限 = 最后一个箱边缘（自适应数据范围）"""
    return float(_hist_bins(d)[-1])


def _lognorm_params(d):
    sigma, loc, scale = lognorm.fit(d, floc=0)
    return sigma, loc, scale


def _has_cjk(s):
    return any("\u4e00" <= ch <= "\u9fff" for ch in str(s))


def _cjk_safe_title(ax, name, **kw):
    """标题含中文时显式指定中文字体（rcParams 回退对部分渲染路径不生效）"""
    if _has_cjk(name):
        kw.setdefault("fontfamily", ["Microsoft YaHei", "SimHei", "Arial"])
    ax.set_title(name, **kw)


def pub_histogram(ax, d, name=None, panel=None, color="#4C72B0",
                  show_xlabel=True, show_ylabel=True, xlim=None):
    """在 ax 上绘制单幅 SCI 风格粒径直方图 + log-normal 拟合 + 统计框（无图例）"""
    n, _, _ = ax.hist(d, bins=_hist_bins(d), color=color, edgecolor="black",
                      linewidth=0.6, zorder=2)

    try:
        sigma, loc, scale = _lognorm_params(d)
        x = np.linspace(max(float(d.min()), 1e-3), float(d.max()), 300)
        pdf = lognorm.pdf(x, sigma, loc, scale)
        ax.plot(x, pdf * (n.max() / pdf.max()), color="#C44E52", lw=1.4,
                zorder=3)
        # scipy lognorm 约定：floc=0 时拟合中位数 = scale（=exp(mu)）。
        # 曾误用 exp(loc)——loc 被固定为 0，恒等于 1.00，四个面板显示
        # 完全相同的 Fit D50（VLM 审稿发现的科学性错误）。
        fit_d50 = float(scale)
    except Exception:
        fit_d50 = None

    cv = d.std() / d.mean() * 100
    lines = [f"N = {len(d)}",
             f"D$_{{50}}$ = {np.median(d):.2f} " + "$\\mu$m",
             f"CV = {cv:.1f} %"]
    if fit_d50 is not None:
        lines.append(f"Fit D$_{{50}}$ = {fit_d50:.2f} " + "$\\mu$m")
    # 无框图例：仅半透明白底提高可读性，不带边框线
    ax.text(0.97, 0.95, "\n".join(lines), transform=ax.transAxes,
            ha="right", va="top", fontsize=8.5, linespacing=1.4,
            bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="none",
                      alpha=0.65), zorder=4)

    if panel is not None:
        # 面板标号放坐标轴外左上角，避免与直方图柱重叠
        ax.text(-0.18, 1.02, panel, transform=ax.transAxes, ha="left",
                va="bottom", fontsize=13, fontweight="bold", zorder=4)
    if name:
        _cjk_safe_title(ax, name, fontsize=10, pad=4)
    ax.set_xlim(0, xlim if xlim is not None else _hist_xlim(d))
    ax.set_ylim(bottom=0)
    if show_xlabel:
        ax.set_xlabel("Equivalent diameter ($\\mu$m)", fontsize=10.5)
    if show_ylabel:
        ax.set_ylabel("Number of particles", fontsize=10.5)


def _grid(n, cols):
    cols = max(1, min(cols, n))
    rows = int(np.ceil(n / cols))
    return rows, cols


def _agg_figure(figsize):
    """创建离屏 Agg 图（无 pyplot，后台线程安全）"""
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    fig = Figure(figsize=figsize)
    FigureCanvasAgg(fig)
    return fig


def make_combined_histograms(datas, out_path, cols=2, xlim=None):
    """
    datas: [(名称, 粒径数组 um), ...] → 组合直方图（(a)(b)(c) 标号，600dpi）
    """
    setup_pub_style()
    n = len(datas)
    if n == 0:
        return None
    rows, cols = _grid(n, cols)
    fig = _agg_figure((3.6 * cols, 3.0 * rows))
    letters = PANEL_LETTERS
    for i, (name, d) in enumerate(datas):
        ax = fig.add_subplot(rows, cols, i + 1)
        pub_histogram(ax, d, name=name, panel=f"({letters[i]})",
                      show_xlabel=(i // cols == rows - 1),
                      show_ylabel=(i % cols == 0), xlim=xlim)
    fig.tight_layout(pad=1.0, w_pad=1.6, h_pad=1.8)
    fig.savefig(out_path, dpi=600, bbox_inches="tight", facecolor="white")
    return Path(out_path)


def annotate_overlay(gray, labels, keep_ids, seed=42, thickness=3):
    """灰度 SEM + 保留颗粒高饱和彩色粗轮廓, 输出 RGB uint8 标注图。
    thickness: 轮廓线宽（像素），默认 2，密集小颗粒图可降到 1。"""
    h, w = gray.shape
    rng = np.random.RandomState(seed)
    ids = np.asarray(keep_ids, dtype=int)
    n_lbl = int(labels.max()) + 1
    lut = rng.rand(n_lbl, 3)
    keep_mask = np.zeros(n_lbl, dtype=bool)
    keep_mask[ids] = True
    keep_img = keep_mask[labels]

    base = np.repeat(gray[:, :, None], 3, axis=2).astype(np.float32)
    if len(ids) == 0:
        return base.astype(np.uint8)

    # 高饱和高亮颜色（HSV 随机色相, S=V=1）, 比灰度背景醒目得多
    hues = rng.rand(n_lbl) * 360.0
    hsv = np.zeros((n_lbl, 3), dtype=np.uint8)
    hsv[:, 0] = (hues / 360.0 * 179).astype(np.uint8)
    hsv[:, 1] = 255
    hsv[:, 2] = 255
    lut_vivid = cv2.cvtColor(hsv.reshape(1, -1, 3), cv2.COLOR_HSV2RGB)[0] / 255.0

    # 边界像素: 与相邻像素标签不同, 且属于保留颗粒
    b = np.zeros((h, w), dtype=bool)
    b[:-1, :] |= labels[:-1, :] != labels[1:, :]
    b[:, :-1] |= labels[:, :-1] != labels[:, 1:]
    b &= keep_img
    if thickness > 1 and b.any():
        k = thickness - 1
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,
                                           (2 * k + 1, 2 * k + 1))
        b = cv2.dilate(b.astype(np.uint8), kernel).astype(bool) & keep_img
    base[b] = lut_vivid[labels[b]] * 255.0
    return base.astype(np.uint8)


def make_combined_annotated(items, out_path, cols=2):
    """
    items: [(名称, 标注图RGB uint8), ...] -> 组合标注电镜图, (a)(b)(c) 标号, 600dpi
    """
    setup_pub_style()
    n = len(items)
    if n == 0:
        return None
    rows, cols = _grid(n, cols)
    fig = _agg_figure((3.4 * cols, 3.4 * rows))
    letters = PANEL_LETTERS
    for i, (name, img) in enumerate(items):
        ax = fig.add_subplot(rows, cols, i + 1)
        ax.imshow(img, cmap="gray", interpolation="nearest")
        _cjk_safe_title(ax, name, fontsize=10, pad=4)
        ax.text(0.03, 0.97, f"({letters[i]})", transform=ax.transAxes,
                ha="left", va="top", fontsize=13, fontweight="bold",
                color="white",
                path_effects=[matplotlib.patheffects.withStroke(
                    linewidth=2.2, foreground="black")])
        ax.set_xticks([])
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_visible(False)
    fig.tight_layout(pad=0.6, w_pad=0.8, h_pad=1.0)
    fig.savefig(out_path, dpi=600, bbox_inches="tight", facecolor="white")
    return Path(out_path)


def compute_stats(d):
    """粒径数组(um) -> 统计量 dict: n/mean/σ(n-1)/D10/D50/D90/CV/95%CI(t 分布)。
    供 print_stats 与 make_summary_table 共用，保证汇总表与打印口径一致。"""
    from scipy import stats as _st
    d = np.asarray(d, dtype=float)
    d = d[np.isfinite(d)]
    n = len(d)
    if n == 0:
        return {"n": 0}
    mean = float(d.mean())
    std = float(d.std(ddof=1)) if n > 1 else 0.0
    cv = std / mean * 100.0 if mean > 0 else 0.0
    if n > 1:
        tval = float(_st.t.ppf(0.975, n - 1))  # 双尾 95%，df = n-1
        ci_half = tval * std / np.sqrt(n)
    else:
        ci_half = 0.0
    return {
        "n": n,
        "mean": mean,
        "std": std,
        "cv": cv,
        "d10": float(np.quantile(d, 0.10)),
        "d50": float(np.quantile(d, 0.50)),
        "d90": float(np.quantile(d, 0.90)),
        "dmax": float(d.max()),
        "ci95_half": ci_half,
        "ci95_low": mean - ci_half,
        "ci95_high": mean + ci_half,
    }


def make_summary_table(datas, out_path):
    """datas: [(名称, 粒径数组), ...] -> summary_stats.csv (UTF-8-SIG, Excel 友好)"""
    rows = []
    for name, d in datas:
        s = compute_stats(d)
        if s.get("n", 0) == 0:
            continue
        rows.append({
            "图片": name,
            "颗粒数": s["n"],
            "D10 (um)": round(s["d10"], 3),
            "D50 (um)": round(s["d50"], 3),
            "D90 (um)": round(s["d90"], 3),
            "平均 (um)": round(s["mean"], 3),
            "σ (um)": round(s["std"], 3),
            "CV (%)": round(s["cv"], 1),
            "95%CI 下限 (um)": round(s["ci95_low"], 3),
            "95%CI 上限 (um)": round(s["ci95_high"], 3),
            "最大 (um)": round(s["dmax"], 3),
        })
    import pandas as pd
    df = pd.DataFrame(rows)
    df.to_csv(out_path, index=False, encoding="utf-8-sig")
    return df
