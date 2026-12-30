"""Local Windows parity check. Read the original figure in both implementations."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from desktop_jobs import open_data
from figure_panels import build_valid_mask
from roi_analysis import Region, analyze


def independent_edges(gray, row, left, right):
    """Use independent interpolation around the two measured transitions."""
    profile = gray[max(0, row - 3):row + 17].mean(axis=0)
    runs = np.flatnonzero(np.diff(np.r_[False, gray[row] > 232, False])).reshape(-1, 2)
    a, b = max(runs, key=lambda pair: int(pair[1] - pair[0]))
    start, end = max(0, a - 45), min(len(profile), b + 45)
    base = np.median(np.r_[profile[start:start+25], profile[end-25:end]])
    peak = np.percentile(profile[max(start, a-10):min(end, b+10)], 75)
    half = (base + peak) / 2
    rising = np.flatnonzero((profile[:-1] <= half) & (profile[1:] > half))
    falling = np.flatnonzero((profile[:-1] > half) & (profile[1:] <= half))
    l = rising[np.argmin(abs(rising + 0.5 - left))]
    r = falling[np.argmin(abs(falling + 0.5 - right))]
    return (float(np.interp(half, profile[l:l+2], [l, l+1])),
            float(np.interp(half, profile[r:r+2][::-1], [r+1, r])))


def check(exe, source, um):
    data = open_data(source, um)
    reports = []
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        subprocess.run([exe, "--panels", source, tmp, str(um)], check=True, timeout=120)
        rows = json.loads((folder / "panels.json").read_text("utf8"))
        for i, (got, (bar, box)) in enumerate(zip(rows, data.bars, strict=True)):
            _, width, y, left, right = bar
            rgb = data.entries[i][1]
            gray = data.gray_for(i)
            h, w = gray.shape
            assert got["bounds"] == list(box) and got["bar"]["row"] == y
            for suffix, dtype, expected in (("rgb", "u1", rgb), ("gray", "<u2", gray)):
                raw = np.fromfile(folder / f"{i}.{suffix}", dtype=dtype)
                np.testing.assert_array_equal(raw.reshape(expected.shape), expected)
            with Image.open(folder / f"{i}.png") as im:
                np.testing.assert_array_equal(np.asarray(im), gray if gray.itemsize == 2 else rgb)
            corrected = independent_edges(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), y, left, right)
            report = dict(panel=i+1, bounds=box, row=y)
            for k, (mode, endpoints) in enumerate([("corrected", corrected), ("legacy", (left, right))]):
                l, r = endpoints
                expected_width = width if k else r-l
                edge = got["bar"][mode]
                actual = [edge[key] for key in ("left", "right", "width_px")]
                expected = [l, r, expected_width]
                np.testing.assert_allclose(actual, expected, atol=1e-10, rtol=0)
                mask = build_valid_mask(h, w, dict(row=y, left=l, right=r))
                raw = np.fromfile(folder / f"{i}.{k}.mask", dtype="u1").reshape(h, w)
                np.testing.assert_array_equal(raw, mask)
                scale = um / expected_width
                metrics = got["modes"][k]
                stats = metrics["stats"]
                np.testing.assert_allclose(metrics["scale"], scale, atol=1e-14, rtol=1e-12)
                if not (~mask).any() or np.ptp(gray[~mask]) == 0:
                    # Automatic thresholding must refuse an empty or uniform selection.
                    try:
                        analyze(gray, Region(mask_panel=True), scale, mask, rgb)
                    except ValueError:
                        assert stats is None
                    else:
                        raise AssertionError("Expected the reference to reject the selection")
                else:
                    result = analyze(gray, Region(mask_panel=True), scale, mask, rgb)
                    target = np.fromfile(folder / f"{i}.{k}.target", dtype="u1").reshape(h, w)
                    np.testing.assert_array_equal(target, result.target)
                    assert (stats["threshold"], stats["valid"], stats["target"]) == (
                        result.threshold, result.valid_px, result.target_px)
                    assert sorted(map(tuple, stats["components"])) == sorted(zip(result.sizes, result.edge))
                    np.testing.assert_allclose(sorted(stats["diameters"]), sorted(result.diameters),
                                               atol=1e-10, rtol=1e-12)
                    np.testing.assert_allclose([metrics["scale"], stats["area"], stats["percent"]],
                                               [scale, result.target_px*scale**2, result.percent],
                                               atol=1e-12, rtol=1e-12)
                report[mode] = dict(width=edge["width_px"], scale=metrics["scale"],
                                    max_px_delta=float(np.max(np.abs(np.subtract(actual, expected)))),
                                    scale_delta=abs(metrics["scale"] - scale),
                                    target_px=stats and stats["target"], area=stats and stats["area"])
            report["scale_shift_pct"] = 100 * (report["corrected"]["scale"] / report["legacy"]["scale"] - 1)
            reports.append(report)
    return reports


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("um", type=float)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    if not __debug__ or not np.isfinite(args.um) or args.um <= 0:
        parser.error("Use positive calibration and enable assertions")
    reports = check(args.exe, args.source, args.um)
    args.report.write_text(json.dumps(reports, indent=2), encoding="utf8")
    for r in reports:
        print(r["panel"], r["bounds"], r["corrected"]["max_px_delta"], r["legacy"]["max_px_delta"],
              r["scale_shift_pct"])
