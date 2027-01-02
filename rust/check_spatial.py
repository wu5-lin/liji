"""Cross-check EMPS reference geometry and Liji comparison exports independently."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage
from scipy.spatial.distance import cdist
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components


def reference(labels, ids):
    xy = np.array(ndimage.center_of_mass(np.ones_like(labels), labels, ids))[:, ::-1]
    d = cdist(xy, xy)
    np.fill_diagonal(d, np.inf)
    pairs = []
    gaps = []
    for axis in [0, 1]:
        a = np.moveaxis(labels, axis, 0)
        x, y = a[:-1], a[1:]
        ok = (x != y) & np.isin(x, ids) & np.isin(y, ids)
        left, mid, right = a[:-2], a[1:-1], a[2:]
        keep = (mid == 0) & (left != right) & np.isin(left, ids) & np.isin(right, ids)
        gaps.append(np.sort(np.column_stack((left[keep], right[keep])), axis=1))
        pairs.append(np.sort(np.column_stack((x[ok], y[ok])), axis=1))
    edges, lengths = np.unique(np.vstack(pairs), axis=0, return_counts=True)
    i, j = np.searchsorted(ids, edges).T
    graph = csr_matrix((np.ones(len(i)), (i, j)), shape=d.shape)
    _, cluster = connected_components(graph, directed=False)
    extras = sorted(set(map(tuple, np.vstack(gaps))) - set(map(tuple, edges)))
    extra = np.asarray(extras, dtype=ids.dtype).reshape(-1, 2)
    a, b = np.searchsorted(ids, extra).T
    _, near = connected_components(graph + csr_matrix((np.ones(len(a)), (a, b)), shape=d.shape), directed=False)
    return (xy, d.min(axis=1), np.bincount(cluster)[cluster], np.column_stack((edges, lengths)),
            extra, np.bincount(near)[near])


def radial(xy, shape, scale):
    h, w = shape
    if not 2 <= len(xy) <= 6000:
        return np.empty((0, 4))
    from scipy.spatial.distance import pdist
    dx, dy = (pdist(col[:, None]) for col in xy.T)
    dist = pdist(xy)
    step = min(h, w) / 40
    edges = np.arange(21) * step
    keep = dist < edges[-1]
    count = np.histogram(dist[keep], edges)[0]
    weights = 2 / ((w - dx) * (h - dy))
    mass = np.histogram(dist[keep], edges, weights=weights[keep])[0]
    g = mass * (w * h)**2 / (len(xy) * (len(xy) - 1) * np.pi * np.diff(edges**2))
    return np.column_stack((edges[:-1] * scale, edges[1:] * scale, count, g))


def emps(folder):
    entries = [json.loads(line) for line in (folder / "output.jsonl").read_text("utf-8-sig").splitlines()]
    assert [e["id"] for e in entries] == (folder / "test.csv").read_text().splitlines()
    count = contacts = n = 0
    peak = 0
    for e in entries:
        labels = np.asarray(Image.open(folder / "segmaps" / (e["id"] + ".png")))
        ids = np.unique(labels[labels > 0])
        s = e["reference"]
        assert [v["id"] for v in s["neighbors"]] == ids.tolist()
        if not len(ids):
            continue
        xy, d, sizes, edges, gaps, near = reference(labels, ids)
        np.testing.assert_array_equal(s["near_sizes"], near)
        np.testing.assert_array_equal(np.asarray(s["gaps"]).reshape(-1, 2), gaps)
        np.testing.assert_allclose(np.asarray(s["rdf"]).reshape(-1, 4), radial(xy, labels.shape, 1), atol=1e-9)
        hist = np.histogram2d(xy[:, 1] + .5, xy[:, 0] + .5, bins=4,
                              range=[(0, labels.shape[0]), (0, labels.shape[1])])[0]
        np.testing.assert_array_equal(s["grid"], hist.ravel())
        np.testing.assert_array_equal(s["sizes"], sizes)
        np.testing.assert_array_equal(np.asarray(s["edges"]).reshape(-1, 3), edges)
        count += len(ids)
        contacts += len(edges)
        if len(ids) > 1:
            delta = np.abs(d - [v["distance"] for v in s["neighbors"]])
            peak = max(peak, delta.max())
            assert delta.max() < 1e-9
            n += len(ids)
        else:
            assert s["neighbors"][0]["distance"] is None
    dice = np.array([e["dice_bright_dark"] for e in entries], dtype=float)
    print("images, instances, distances, contacts, max error (px)", len(entries), count, n, contacts, peak)
    print("mean foreground Dice (fixed bright, fixed dark)", np.nanmean(dice, axis=0))


def comparison(folder):
    n = edges = extra = grouped = 0
    for file in sorted(folder.glob("field-*.npz")):
        data = np.load(file, allow_pickle=False)
        ids = data["keep_ids"]
        if not len(ids):
            continue
        xy, d, sizes, links, gaps, near = reference(data["labels"], ids)
        with file.with_suffix(".csv").open() as f:
            scale = float(next(csv.DictReader(f))["um_per_px"])
        with file.with_name(file.stem + "-rdf.csv").open() as f:
            rdf = np.array([list(map(float, r)) for r in list(csv.reader(f))[1:]]).reshape(-1, 4)
        np.testing.assert_allclose(rdf, radial(xy, data["labels"].shape, scale), atol=1e-9)
        with file.with_name(file.stem + "-spatial.csv").open() as f:
            rows = list(csv.DictReader(f))
        np.testing.assert_array_equal([int(r["mask_index"]) + 1 for r in rows], ids)
        np.testing.assert_array_equal([int(r["group_size"]) for r in rows], sizes)
        np.testing.assert_array_equal([int(r["near_size"]) for r in rows], near)
        with file.with_name(file.stem + "-gaps.csv").open() as f:
            gap_rows = [[int(r["a"]) + 1, int(r["b"]) + 1] for r in csv.DictReader(f)]
        np.testing.assert_array_equal(np.asarray(gap_rows).reshape(-1, 2), gaps)
        grouped += int((near > 1).sum())
        extra += len(gaps)
        if len(ids) > 1:
            np.testing.assert_allclose([float(r["nearest_um"]) for r in rows], d * scale, rtol=0, atol=1e-10)
        with file.with_name(file.stem + "-contacts.csv").open() as f:
            actual = [[int(r["a"]) + 1, int(r["b"]) + 1, float(r["shared_um"])] for r in csv.DictReader(f)]
        np.testing.assert_allclose(np.asarray(actual).reshape(-1, 3), links * [1, 1, scale], rtol=0, atol=1e-10)
        n += len(ids)
        edges += len(links)
    assert n
    print("SEM particles, contacts, gap pairs, grouped", n, edges, extra, grouped)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["emps", "comparison"])
    p.add_argument("folder", type=Path)
    args = p.parse_args()
    (emps if args.mode == "emps" else comparison)(args.folder)
