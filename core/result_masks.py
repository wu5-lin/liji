"""读取分割结果。二维索引图中 0 表示背景，1..N 按保留的 CSV 行顺序编号。"""
import numpy as np


def _legacy_stack(array, image_shape=None):
    """兼容旧版 (N,H,W) 和 (H,W,N)。有原图时按实际尺寸判别。"""
    if array.ndim != 3:
        raise ValueError("旧版掩膜应为三维数组")
    if image_shape is not None:
        if array.shape[1:] == image_shape:
            return array
        if array.shape[:2] == image_shape:
            return np.moveaxis(array, -1, 0)
        raise ValueError("原图与掩膜尺寸不一致")
    if array.shape[-1] < min(array.shape[:2]):
        return np.moveaxis(array, -1, 0)
    return array


def load_masks_npz(npz_path):
    """兼容需要逐颗粒掩膜的调用方。报告和精修优先使用 load_particle_map。"""
    with np.load(npz_path) as data:
        if "array" in data.files:
            return _legacy_stack(data["array"])
        labels, ids = data["labels"], data["keep_ids"]
    return labels[None, :, :] == ids[:, None, None]


def load_particle_map(npz_path, *, image_shape=None, mask_indices=None, exclude_bbox=None):
    """返回紧凑索引图和对应的 CSV 行号。排除与标尺框相交的整颗颗粒。"""
    with np.load(npz_path) as data:
        if "array" in data.files:
            masks = _legacy_stack(data["array"], image_shape)
            if mask_indices is not None and len(masks) != len(mask_indices):
                raise ValueError("CSV 行数与掩膜数量不一致")
            keep = np.ones(len(masks), dtype=bool)
            if exclude_bbox is not None:
                r0, c0, r1, c1 = exclude_bbox
                keep &= ~masks[:, r0:r1, c0:c1].any(axis=(1, 2))
            rows = np.flatnonzero(keep)
            result = np.zeros(masks.shape[1:], dtype=np.int32)
            for i, row in enumerate(rows, 1):
                result[masks[row] > 0] = i
            return result, rows
        labels, ids = data["labels"], data["keep_ids"]

    if image_shape is not None and labels.shape != image_shape:
        raise ValueError("原图与标签图尺寸不一致")
    if not ids.size:
        ids = np.empty(0, dtype=np.int32)
    if (labels.ndim != 2 or not np.issubdtype(labels.dtype, np.integer)
            or ids.ndim != 1 or not np.issubdtype(ids.dtype, np.integer)):
        raise ValueError("NPZ 应包含二维整数标签图与一维颗粒编号")
    if mask_indices is not None and not np.array_equal(ids, np.asarray(mask_indices) + 1):
        raise ValueError("CSV 的 mask_index 与 NPZ 颗粒编号不一致，请检查结果是否配套")
    if labels.min() < 0 or (ids <= 0).any() or len(np.unique(ids)) != len(ids):
        raise ValueError("标签图应为非负值，保留的颗粒编号必须为互不重复的正整数")
    max_label = int(labels.max())
    if ids.size and ids.max() > max_label:
        raise ValueError("保留的颗粒编号超出标签图范围")
    rows = np.arange(len(ids))
    if exclude_bbox is not None:
        r0, c0, r1, c1 = exclude_bbox
        hits = np.unique(labels[r0:r1, c0:c1])
        rows = rows[~np.isin(ids, hits)]
    # 只建立一次标签查找表。未通过筛选的标签保留为背景。
    lookup = np.zeros(max_label + 1, dtype=np.int32)
    lookup[ids[rows]] = np.arange(1, len(rows) + 1, dtype=np.int32)
    return lookup[labels], rows
