# -*- coding: utf-8 -*-
"""精修结果落盘回归：紧凑 NPZ 可还原、CSV 带溯源头部、mask_index 与标签对齐。"""
import numpy as np
import pandas as pd

from particle_analysis_cv import load_masks_npz
from provenance import read_result_csv
from refine_results import load_index_map, save_refined_results


def _fixture(tmp_path):
    h, w = 40, 40
    masks = np.zeros((3, h, w), dtype=bool)
    masks[0, 2:8, 2:8] = True
    masks[1, 10:16, 10:16] = True
    masks[2, 20:26, 20:26] = True
    df = pd.DataFrame({
        "mask_index": [0, 2, 5],          # 原标签 id = 1, 3, 6
        "equivalent_diameter_area": [1.0, 2.0, 3.0],
        "scaling [unit/px]": [0.1, 0.1, 0.1],
    })
    return tmp_path / "res", (h, w), masks, df


def test_save_refined_compact_npz_and_provenance(tmp_path):
    out, shape, masks, df = _fixture(tmp_path)

    df_keep, csv_path, npz_path = save_refined_results(
        out, "img", shape, df, masks, [0, 2], n_removed=1)

    assert len(df_keep) == 2
    assert csv_path == out / "data" / "img_refined.csv"
    assert npz_path == out / "data" / "img_refined.npz"

    head = csv_path.read_text(encoding="utf-8-sig").splitlines()
    assert any("liji-provenance" in l for l in head)
    assert any("mode: refined" in l for l in head)
    assert any(l.startswith("# scaling_um_per_px: 0.1") for l in head)

    back = read_result_csv(csv_path)
    assert back["mask_index"].tolist() == [0, 5]
    assert back["equivalent_diameter_area"].tolist() == [1.0, 3.0]

    masks_back = load_masks_npz(npz_path)
    assert masks_back.shape == (2,) + shape
    assert np.array_equal(masks_back[0], masks[0])
    assert np.array_equal(masks_back[1], masks[2])


def test_save_refined_all_removed(tmp_path):
    """全部剔除时仍能写出空结果，不因空 DataFrame 报错。"""
    out, shape, masks, df = _fixture(tmp_path)

    df_keep, csv_path, npz_path = save_refined_results(
        out, "img", shape, df, masks, [], n_removed=3)

    assert df_keep.empty
    back = load_masks_npz(npz_path)
    assert back.shape == (0,) + shape
    assert read_result_csv(csv_path).empty


def test_load_index_map_and_save_refined_2d(tmp_path):
    """2D 紧凑索引图路径应与 3D 布尔栈路径产生完全一致的落盘结果。"""
    out, shape, masks, df = _fixture(tmp_path)
    orig_ids = np.array([1, 3, 6], dtype=np.int32)
    raw_labels = np.zeros(shape, dtype=np.int32)
    for m, lbl in zip(masks, orig_ids):
        raw_labels[m] = lbl
    src_npz = tmp_path / "src.npz"
    np.savez_compressed(src_npz, labels=raw_labels, keep_ids=orig_ids)

    idx_map, n = load_index_map(src_npz)
    assert n == 3 and idx_map.shape == shape and idx_map.dtype == np.int32

    df_keep, csv_path, npz_path = save_refined_results(
        out, "img2d", shape, df, idx_map, [0, 2], n_removed=1)
    assert len(df_keep) == 2
    masks_back = load_masks_npz(npz_path)
    assert np.array_equal(masks_back[0], masks[0])
    assert np.array_equal(masks_back[1], masks[2])
    assert read_result_csv(csv_path)["mask_index"].tolist() == [0, 5]
