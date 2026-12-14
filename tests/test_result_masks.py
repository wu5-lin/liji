"""结果索引图回归，覆盖非连续标签、标尺过滤和新旧 NPZ 文件。"""
import numpy as np
import pytest

from result_masks import load_particle_map


@pytest.mark.parametrize("layout", ["compact", "nhw", "hwn"])
def test_label_map_aligns_rows_and_excludes_whole_particle(tmp_path, layout):
    ids = np.array([6, 1, 3], dtype=np.int32)
    labels = np.zeros((16, 12), np.int32)
    labels[1:4, 2:6] = 1
    labels[6:8, 3:6] = 3
    labels[10:14, 7:9] = 6
    path = tmp_path / "results.npz"
    if layout == "compact":
        labels[5, 1] = 2  # 已被过滤的标签，未出现在 CSV
        np.savez_compressed(path, labels=labels, keep_ids=ids)
    else:
        stack = np.stack([labels == i for i in ids])
        np.savez_compressed(path, array=stack if layout == "nhw" else np.moveaxis(stack, 0, 2))

    result, rows = load_particle_map(path, image_shape=labels.shape,
                                     mask_indices=ids - 1, exclude_bbox=(2, 2, 3, 3))
    assert rows.tolist() == [0, 2]
    assert result.dtype == np.int32
    np.testing.assert_array_equal(result == 1, labels == 6)
    np.testing.assert_array_equal(result == 2, labels == 3)
    assert not result[labels == 1].any()
    assert result[5, 1] == 0


def test_reject_mismatched_csv_or_image(tmp_path):
    path = tmp_path / "results.npz"
    np.savez_compressed(path, labels=np.array([[0, 1, 4]]), keep_ids=np.array([1, 4]))
    with pytest.raises(ValueError, match="颗粒编号"):
        load_particle_map(path, mask_indices=[3, 0])
    with pytest.raises(ValueError, match="尺寸"):
        load_particle_map(path, image_shape=(3, 1))


def test_empty_compact_result(tmp_path):
    path = tmp_path / "empty.npz"
    np.savez_compressed(path, labels=np.zeros((3, 2), np.int32), keep_ids=[])
    labels, rows = load_particle_map(path, mask_indices=[])
    assert labels.shape == (3, 2) and not labels.any()
    assert rows.size == 0
