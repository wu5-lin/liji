"""Verify native segmentation on a local SEM composite against the stable pipeline."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
from desktop_jobs import open_data
from figure_panels import apply_valid_mask, build_valid_mask
from check_panels import independent_edges
import particle_analysis_cv as cv


def compare(args):
    data = open_data(args.source, args.um)
    settings = dict(min_um=args.minimum, max_um=args.maximum, offset=args.offset,
                    adaptive=args.adaptive, dark=args.dark, split=not args.no_split, drop_border=True)
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "settings.json").write_text(json.dumps(settings))
        subprocess.run([args.exe, "--panels", args.source, root, str(args.um)], check=True, timeout=180)
        panels = json.loads((root / "panels.json").read_text())
        for i, ((bar, box), panel) in enumerate(zip(data.bars, panels, strict=True)):
            assert panel["bounds"] == list(box)
            gray = data.gray_for(i)
            _, width, row, left, right = bar
            corrected = independent_edges(gray, row, left, right)
            for k, (x, z) in enumerate((corrected, (left, right))):
                scale = args.um / (width if k else z-x)
                mask = build_valid_mask(*gray.shape, dict(row=row, left=x, right=z))
                prefix = root / f"{i}.{k}"
                start = time.perf_counter()
                image = apply_valid_mask(gray, mask)
                binary = cv.binary_mask(cv.preprocess(image), offset=args.offset, invert=args.dark,
                                        use_adaptive=args.adaptive)
                labels = cv.split_connected(binary, use_watershed=not args.no_split,
                                            fill_holes=not args.adaptive)
                df, keep = cv.analyze(image, labels, scale, args.minimum, args.maximum,
                                      drop_border=True, gray=image, diameters_only=True)
                elapsed = time.perf_counter()-start
                rust = json.loads(Path(f"{prefix}.particles").read_text())
                report = rust["report"]
                actual = np.fromfile(f"{prefix}.labels", dtype="<u4").reshape(gray.shape)
                diff = int(np.count_nonzero(labels != actual))
                print(i+1, k, "labels", labels.max(), actual.max(), "pixel delta", diff,
                      "kept", len(df), len(report["particles"]), flush=True)
                np.testing.assert_array_equal(actual, labels)
                ids = np.flatnonzero(keep)
                particles = report["particles"]
                np.testing.assert_array_equal([p["mask_index"] for p in particles], ids)
                areas = np.bincount(labels.ravel())[ids+1]
                np.testing.assert_array_equal([p["area_px"] for p in particles], areas)
                ds = df["equivalent_diameter_area"].to_numpy() if len(df) else np.array([])
                measured = np.array([p["diameter_um"] for p in particles])
                np.testing.assert_allclose(measured, ds, atol=1e-12, rtol=1e-12)
                np.testing.assert_allclose([p["area_um2"] for p in particles], areas*scale**2,
                                           atol=1e-12, rtol=1e-12)
                hist, _ = np.histogram(ds, bins=10, range=(args.minimum, args.maximum))
                np.testing.assert_array_equal(report["histogram"], hist)
                if ds.size:
                    np.testing.assert_allclose(report["d10_d50_d90_um"], np.percentile(ds, [10, 50, 90]),
                                               atol=1e-12, rtol=1e-12)
                    np.testing.assert_allclose(report["mean_um"], ds.mean(), atol=1e-12, rtol=1e-12)
                rows.append(dict(panel=i+1, legacy=bool(k), kept=len(ds), delta_pixels=diff,
                                 diameter_error=float(np.max(abs(ds-measured), initial=0.)),
                                 quantiles=report["d10_d50_d90_um"], mean=report["mean_um"],
                                 python_seconds=elapsed, rust_seconds=rust["seconds"]))
    args.report.write_text(json.dumps(dict(settings=settings, rows=rows), indent=2), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("um", type=float)
    parser.add_argument("report", type=Path)
    parser.add_argument("--adaptive", action="store_true")
    parser.add_argument("--dark", action="store_true")
    parser.add_argument("--no-split", action="store_true")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--minimum", type=float, default=0.5)
    parser.add_argument("--maximum", type=float, default=20)
    if not __debug__:
        parser.error("Do not disable assertions")
    compare(parser.parse_args())
