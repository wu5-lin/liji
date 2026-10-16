# -*- coding: utf-8 -*-
"""合成真值回归测试：验证阈值法分割在合成晶粒图上可复现、精度稳定。

运行：.venv/Scripts/python -m pytest tests/ -v
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import particle_analysis_cv as cv
from synth_grain import generate

UM_PER_PX = 0.025


def _segment(img):
    """暗晶界亮晶粒：亮前景、不反转、无分水岭（晶界完整时连通域标记最准）。"""
    prep = cv.preprocess(img)
    mask = cv.binary_mask(prep, offset=0, use_adaptive=False, invert=False)
    labels = cv.split_connected(mask, use_watershed=False, fill_holes=True)
    df, keep = cv.analyze(img, labels, UM_PER_PX, 0.5, 20,
                          drop_border=True, gray=img)
    return df, labels, keep


def test_generator_reproducible():
    img1, _, _, t1 = generate(seed=20260911)
    img2, _, _, t2 = generate(seed=20260911)
    assert t1 == t2
    assert np.array_equal(img1, img2)
    # 固化已知真值：160 颗 Voronoi 晶粒中 111 颗完全在图像内
    assert t1["nGrainsTotal"] == 160
    assert t1["nGrainsInner"] == 111


def test_segmentation_reproducible():
    """确定性：同一输入、同一参数 → 同一输出（论文数据可复现的最低门槛）。"""
    img, _, _, _ = generate()
    df1, _, _ = _segment(img)
    df2, _, _ = _segment(img)
    assert len(df1) == len(df2)
    assert np.array_equal(df1["equivalent_diameter_area"].values,
                          df2["equivalent_diameter_area"].values)


def test_segmentation_recall_and_d50():
    """精度边界：晶粒数在真值 ±10%、D50 在真值 ±15% 内，防止算法改动跑偏。"""
    img, _, _, truth = generate()
    df, _, _ = _segment(img)

    n_true = truth["nGrainsInner"]
    n_meas = len(df)
    assert 0.9 * n_true <= n_meas <= 1.1 * n_true, \
        f"晶粒数 {n_meas} 偏离真值 {n_true}"

    d50_true = truth["innerEquivD_median"] * UM_PER_PX
    d50_meas = float(np.median(df["equivalent_diameter_area"].values))
    assert 0.85 * d50_true <= d50_meas <= 1.15 * d50_true, \
        f"D50 {d50_meas:.3f} um 偏离真值 {d50_true:.3f} um"
