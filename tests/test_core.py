# -*- coding: utf-8 -*-
"""核心算法回归：二值化、分水岭拆分、统计口径、比例尺解析、掩膜读写、边缘过滤。

运行：python -m pytest tests/ -v
"""
import argparse

import cv2
import numpy as np
import pytest

import particle_analysis_cv as cv
from sci_figures import compute_stats


# --------------------------------------------------------------------------
# 统计口径（汇总/打印统一走此函数）
# --------------------------------------------------------------------------
def test_compute_stats_basic():
    s = compute_stats([1, 2, 3, 4, 5])
    assert s["n"] == 5
    assert s["mean"] == pytest.approx(3.0)
    assert s["std"] == pytest.approx(np.std([1, 2, 3, 4, 5], ddof=1))
    assert s["d50"] == pytest.approx(3.0)
    assert s["cv"] == pytest.approx(s["std"] / 3.0 * 100.0)


def test_compute_stats_empty():
    assert compute_stats([])["n"] == 0


def test_pub_histogram_fit_d50_varies():
    """回归：拟合 D50 曾误用 exp(loc)（loc 被 floc=0 固定，恒为 1.00）。
    正确值是 scale；两幅不同分布的拟合 D50 必须明显不同且接近各自真值。"""
    from sci_figures import _lognorm_params
    rng = np.random.RandomState(0)
    for true_d50 in (2.0, 5.0):
        d = rng.lognormal(np.log(true_d50), 0.5, 2000)
        sigma, loc, scale = _lognorm_params(d)
        assert loc == 0                                  # floc=0 固定
        assert scale == pytest.approx(true_d50, rel=0.05)
        assert np.exp(loc) == 1.0                        # bug 值恒 1.0


# --------------------------------------------------------------------------
# 比例尺 / 长度解析（核心模块与 select_scalebar 复用同一实现）
# --------------------------------------------------------------------------
def test_parse_length_um_units():
    assert cv.parse_length_um("20μm") == pytest.approx(20.0)
    assert cv.parse_length_um("50 nm") == pytest.approx(0.05)
    assert cv.parse_length_um("1 mm") == pytest.approx(1000.0)
    assert cv.parse_length_um("0.187") == pytest.approx(0.187)


def test_parse_length_um_invalid():
    with pytest.raises(ValueError):
        cv.parse_length_um("abc")


def test_parse_scaling_is_argparse_type():
    assert cv.parse_scaling("20μm") == pytest.approx(20.0)
    with pytest.raises(argparse.ArgumentTypeError):
        cv.parse_scaling("nope")


def test_select_scalebar_reuses_parser():
    from select_scalebar import parse_phys
    assert parse_phys("50 nm") == pytest.approx(0.05)
    with pytest.raises(ValueError):
        parse_phys("bad")


# --------------------------------------------------------------------------
# 标尺自动检测（步骤1必须取"最长"白板行，而非首个达标行）
# --------------------------------------------------------------------------
def test_detect_scalebar_prefers_longest_run():
    """回归：run[1] > best[1] 索引错位曾让"首个达标行"永远获胜。
    构造：x0=600（>条宽 240）且标尺顶部有一行抗锯齿过渡行（仅 150px 达标）。
    修复前 best 卡在过渡行 → 宽度 ≈150；修复后应取 240px 完整行。"""
    from select_scalebar import detect_scalebar_auto
    g = np.full((300, 900), 100, np.uint8)   # 暗背景
    g[200:216, 600:840] = 255                # 标尺白板（完整 240px，x0=600）
    g[199, 600:750] = 255                    # 顶部的过渡行（仅 150px）
    bar = detect_scalebar_auto(g)
    assert bar is not None
    assert abs(bar["width_px"] - 240.0) < 2.0


def test_detect_scalebar_single_full_bar():
    from select_scalebar import detect_scalebar_auto
    g = np.full((300, 900), 100, np.uint8)
    g[200:216, 300:540] = 255
    bar = detect_scalebar_auto(g)
    assert bar is not None
    assert abs(bar["width_px"] - 240.0) < 2.0


# --------------------------------------------------------------------------
# 二值化
# --------------------------------------------------------------------------
def test_binary_mask_bright_blob():
    gray = np.zeros((60, 60), np.uint8)
    gray[20:40, 20:40] = 220
    m = cv.binary_mask(gray, invert=False)
    assert m.dtype == bool and m.shape == gray.shape
    assert m[30, 30]
    assert not m[0, 0]


def test_binary_mask_adaptive_returns_bool():
    gray = np.full((60, 60), 128, np.uint8)
    gray[20:40, 20:40] = 220
    m = cv.binary_mask(gray, use_adaptive=True)
    assert m.dtype == bool and m.shape == gray.shape


# --------------------------------------------------------------------------
# 分水岭拆分粘连颗粒
# --------------------------------------------------------------------------
def _two_disks():
    """两个互不相交的圆盘（半径 30，>800px²）。"""
    m = np.zeros((200, 220), np.uint8)
    cv2.circle(m, (100, 40), 30, 1, -1)
    cv2.circle(m, (100, 160), 30, 1, -1)
    return m.astype(bool)


def test_split_connected_keeps_separate_blobs():
    """两个独立颗粒在两种模式下都应各自成标签（分水岭开关不改变结果）。"""
    mask = _two_disks()
    assert cv.split_connected(mask, use_watershed=False).max() == 2
    assert cv.split_connected(mask, use_watershed=True).max() == 2


def _dumbbell():
    """两个半径 30 的圆盘用细桥相连（粘连体，面积 > 800px²）。"""
    m = np.zeros((200, 220), np.uint8)
    cv2.circle(m, (100, 70), 30, 1, -1)
    cv2.circle(m, (100, 150), 30, 1, -1)
    cv2.rectangle(m, (98, 70), (102, 150), 1, -1)
    return m.astype(bool)


def test_split_connected_watershed_splits_dumbbell():
    """回归：markers+1 曾把连通域内部变成巨型种子，粘连体恒拆不开（=1）。"""
    mask = _dumbbell()
    assert cv.split_connected(mask, use_watershed=False).max() == 1
    assert cv.split_connected(mask, use_watershed=True).max() == 2


def _beads():
    """三个圆盘用细桥串成串珠（面积 > 800px²）。"""
    m = np.zeros((120, 320), np.uint8)
    cv2.circle(m, (60, 60), 30, 1, -1)
    cv2.circle(m, (160, 60), 30, 1, -1)
    cv2.circle(m, (260, 60), 30, 1, -1)
    cv2.rectangle(m, (60, 58), (260, 62), 1, -1)
    return m.astype(bool)


def test_split_connected_watershed_splits_beads():
    """回归：8 连通计数曾把分水岭脊线对角漏接，多颗粒粘连拆分结果偏少。"""
    mask = _beads()
    assert cv.split_connected(mask, use_watershed=False).max() == 1
    assert cv.split_connected(mask, use_watershed=True).max() == 3


# --------------------------------------------------------------------------
# 掩膜读写（新版 labels+keep_ids 紧凑格式）
# --------------------------------------------------------------------------
def test_load_masks_npz_new_format(tmp_path):
    lab = np.zeros((40, 40), np.int32)
    lab[5:15, 5:15] = 1
    lab[20:30, 20:30] = 2
    p = tmp_path / "m.npz"
    np.savez_compressed(p, labels=lab, keep_ids=np.array([1, 2], np.int32))
    masks = cv.load_masks_npz(p)
    assert masks.shape == (2, 40, 40)
    assert np.array_equal(masks[0], lab == 1)
    assert np.array_equal(masks[1], lab == 2)


# --------------------------------------------------------------------------
# 边缘颗粒过滤（接触图像边缘的截断颗粒默认剔除）
# --------------------------------------------------------------------------
def test_analyze_drop_border():
    labels = np.zeros((60, 60), np.int32)
    labels[10:20, 10:20] = 1   # 内部颗粒
    labels[0:5, 0:5] = 2       # 接触边缘
    df_all, _ = cv.analyze(labels, labels, 1.0, 0.0, 1e9, drop_border=False)
    assert len(df_all) == 2
    df_keep, keep = cv.analyze(labels, labels, 1.0, 0.0, 1e9, drop_border=True)
    assert len(df_keep) == 1
    assert int(df_keep["mask_index"].iloc[0]) == 0
    assert bool(keep[0]) and not bool(keep[1])


def test_filter_analyzed_max_d_and_border():
    """filter_analyzed 应同时支持粒径上限与边缘过滤，并准确生成 keep 掩膜。"""
    labels = np.zeros((80, 80), np.int32)
    labels[10:16, 10:16] = 1   # 内部小颗粒 (d ≈ 6.77)
    labels[30:55, 30:55] = 2   # 内部大颗粒 (d ≈ 28.2)
    labels[0:6, 0:6] = 3       # 边缘小颗粒
    df_all, _ = cv.analyze(labels, labels, 1.0, 0.0, 1e9, drop_border=False)
    df, keep = cv.filter_analyzed(df_all, labels, max_d=15.0, drop_border=True)
    assert len(df) == 1
    assert int(df["mask_index"].iloc[0]) == 0
    assert keep.tolist() == [True, False, False]


def test_panel_label_beyond_26():
    """面板标号超过 26 个时应续接 (aa)(ab)… 而不抛出 IndexError。"""
    from sci_figures import _panel_label
    assert _panel_label(0) == "(a)"
    assert _panel_label(25) == "(z)"
    assert _panel_label(26) == "(aa)"
    assert _panel_label(27) == "(ab)"
    assert _panel_label(51) == "(az)"
    assert _panel_label(52) == "(ba)"


def test_astm_grain_size_basic():
    """ASTM E112 晶粒度对空图返回 None，对规则晶粒场返回有限正值。"""
    empty = cv.astm_grain_size(np.zeros((40, 40), np.int32), scaling=0.2)
    assert empty["n_grains"] == 0 and empty["G_area"] is None

    lab = np.zeros((100, 100), np.int32)
    idx = 1
    for r in range(5, 90, 20):
        for c in range(5, 90, 20):
            lab[r:r + 14, c:c + 14] = idx
            idx += 1
    g = cv.astm_grain_size(lab, scaling=0.5)
    assert g["n_grains"] == idx - 1
    assert g["N_A"] > 0 and np.isfinite(g["G_area"])
    assert g["mean_intercept_um"] > 0 and np.isfinite(g["G_intercept"])


def test_collect_entries_and_prepare_results_dir(tmp_path):
    """collect_entries 与 prepare_results_dir 应扫描图片并只清理已知产物。"""
    from PIL import Image
    import batch_analyze as ba

    img = np.full((60, 60, 3), 120, dtype=np.uint8)
    Image.fromarray(img).save(tmp_path / "sample.png")
    entries = ba.collect_entries(tmp_path)
    assert len(entries) == 1 and entries[0][0] == "sample"

    rdir = tmp_path / "NP-SAM_results"
    (rdir / "data").mkdir(parents=True)
    (rdir / "data" / "old.csv").write_text("x", encoding="utf-8")
    (rdir / "summary_stats.csv").write_text("x", encoding="utf-8")
    user_note = rdir / "my_notes.txt"
    user_note.write_text("keep me", encoding="utf-8")

    out = ba.prepare_results_dir(tmp_path)
    assert out == rdir
    assert not (rdir / "data").exists()
    assert not (rdir / "summary_stats.csv").exists()
    assert user_note.exists() and user_note.read_text(encoding="utf-8") == "keep me"