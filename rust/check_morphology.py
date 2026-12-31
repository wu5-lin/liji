"""Check exported pixel-square measurements independently with NumPy and SciPy."""
import argparse
import csv
from pathlib import Path

import numpy as np
from scipy.ndimage import find_objects
from scipy.spatial import ConvexHull, distance


def verify(directory):
    errors = {}
    count = 0
    for path in sorted(directory.glob("field-*.npz")):
        with np.load(path, allow_pickle=False) as archive:
            labels = archive["labels"]
            ids = archive["keep_ids"]
        slices = find_objects(labels)
        with path.with_suffix(".csv").open(encoding="utf-8-sig") as stream:
            for row, label in zip(csv.DictReader(stream), ids, strict=True):
                assert int(row["mask_index"]) + 1 == label
                mask = labels[slices[int(label) - 1]] == label
                n = int(mask.sum())
                assert n == int(row["area_px"])
                scale = float(row["um_per_px"])
                xy = np.argwhere(mask)[:, ::-1].astype(float)
                corners = np.concatenate([xy + shift for shift in ((0, 0), (1, 0), (0, 1), (1, 1))])
                hull = ConvexHull(corners)
                vertices = corners[hull.vertices]
                widths = np.ptp(vertices @ hull.equations[:, :2].T, axis=0)
                edges = sum(np.count_nonzero(np.diff(np.pad(mask, 1), axis=axis))
                            for axis in (0, 1))
                centered = xy - xy.mean(axis=0)
                eigen, vectors = np.linalg.eigh(centered.T @ centered / n + np.eye(2) / 12)
                minor, major = 4 * np.sqrt(eigen) * scale
                expected = dict(
                    min_feret_um=widths.min() * scale,
                    max_feret_um=distance.pdist(vertices).max() * scale,
                    perimeter_um=edges * scale,
                    circularity=4 * np.pi * n / edges ** 2,
                    solidity=n / hull.volume,
                    major_um=major, minor_um=minor, aspect_ratio=major / minor,
                    eccentricity=np.sqrt(1 - eigen[0] / eigen[1]),
                )
                for key, value in expected.items():
                    actual = float(row[key])
                    np.testing.assert_allclose(actual, value, atol=1e-7, rtol=1e-8)
                    errors[key] = max(errors.get(key, 0.), float(abs(actual - value)))
                if eigen[1] - eigen[0] > eigen.sum() * 1e-8:
                    angle = np.degrees(np.arctan2(*vectors[::-1, 1]))
                    delta = abs((float(row["angle_deg"]) - angle + 90) % 180 - 90)
                    assert delta < 1e-5, delta
                    errors["angle_deg"] = max(errors.get("angle_deg", 0.), float(delta))
                count += 1
    if not count:
        raise ValueError("No measured particles in comparison export")
    print(count, errors)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    verify(parser.parse_args().directory)
