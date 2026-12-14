# -*- coding: utf-8 -*-
"""溯源模块回归：CSV 写入/读取回环、新旧头部格式兼容、白色分隔条拆 panel。"""
from pathlib import Path

import numpy as np
import pandas as pd

import provenance as pv
import figure_panels as fp


def test_write_read_roundtrip(tmp_path):
    df = pd.DataFrame({
        "mask_index": [0, 1],
        "equivalent_diameter_area": [1.5, 2.5],
        "solidity": [0.95, 0.96],
    })
    meta = pv.build_meta(params={"mode": "test", "offset": 0})
    p = tmp_path / "r.csv"
    pv.write_csv_with_meta(df, p, meta)
    head = p.read_text(encoding="utf-8-sig").splitlines()
    assert any("liji-provenance" in l for l in head)
    assert any("git_commit" in l for l in head)
    assert any(l.startswith("# git_dirty:") for l in head)
    assert any("mode: test" in l for l in head)
    back = pv.read_result_csv(p)
    assert list(back["equivalent_diameter_area"]) == [1.5, 2.5]
    assert len(back) == 2


def test_read_legacy_3line_header(tmp_path):
    """旧版 3 行非 # 头部 + 表头 + 数据，read_result_csv 必须兼容。"""
    p = tmp_path / "old.csv"
    p.write_text(
        "filepath : x.csv\nimage_filepath : stem\ntitle : stem.png\n"
        "mask_index,equivalent_diameter_area\n0,3.14\n1,2.71\n",
        encoding="utf-8-sig")
    df = pv.read_result_csv(p)
    assert len(df) == 2
    assert abs(float(df["equivalent_diameter_area"][0]) - 3.14) < 1e-9


def test_detect_panels_white_2x2():
    """白分隔条 2×2 拼图 → 4 个 panel，坐标与分隔条位置一致。"""
    img = np.full((920, 920), 255, np.uint8)
    img[:440, :440] = 60
    img[:440, 480:] = 60
    img[480:, :440] = 60
    img[480:, 480:] = 60
    panels = fp.detect_panels_white(img)
    assert panels is not None and len(panels) == 4
    boxes = sorted(panels)
    assert boxes[0] == (0, 440, 0, 440)
    assert boxes[3] == (480, 920, 480, 920)


def test_detect_panels_single_image_returns_none_white():
    """无白分隔条的单张 SEM 图 → 白色检测返回 None（交给黑沟道/整幅回退）。"""
    img = np.full((400, 400), 60, np.uint8)
    assert fp.detect_panels_white(img) is None
