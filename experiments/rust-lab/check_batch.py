"""Smoke-test desktop grouping from a four-panel local figure with a shared bar length."""
import argparse
import csv
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image


def check(exe, source, um):
    if not __debug__ or source.suffix.lower() != ".png" or not np.isfinite(um) or um <= 0:
        raise ValueError("Use a four-panel PNG, a positive bar length and enabled assertions")
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        shutil.copy(source, folder / "fixture.png")
        (folder / "calibration.txt").write_text(str(um))
        (folder / "compare.flag").touch()
        subprocess.run([exe, "--ui-test", tmp], startupinfo=si, check=True, timeout=90)
        out = folder / "Liji-comparison-001"
        fields = json.loads((out / "fields.json").read_text("utf8"))["fields"]
        summary = json.loads((out / "summary.json").read_text("utf8"))
        assert len(fields) == 4 and len(summary["groups"]) == 2
        values = {}
        for field in fields:
            with (out / field["csv"]).open() as stream:
                particles = list(csv.DictReader(stream))
            assert len(particles) == field["count"]
            ds = [float(p["equivalent_diameter_um"]) for p in particles]
            areas = np.array([int(p["area_px"]) for p in particles])
            np.testing.assert_allclose(ds, 2 * np.sqrt(areas / np.pi) * field["um_per_px"], rtol=1e-12)
            values.setdefault(field["group"], []).extend(ds)
        with (out / "summary.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        with (out / "distribution.csv").open() as stream:
            bins = list(csv.DictReader(stream))
        for row, group in zip(rows, summary["groups"], strict=True):
            ds = values[group["name"]]
            assert group["fields"] == 2 and int(row["particles"]) == len(ds) == group["count"]
            if ds:
                expected = np.percentile(ds, [10, 50, 90])
                np.testing.assert_allclose(group["quantiles"], expected, rtol=1e-12)
                np.testing.assert_allclose([float(row[k]) for k in ("d10_um", "d50_um", "d90_um")],
                                           expected, rtol=1e-12)
                np.testing.assert_allclose(group["mean"], np.mean(ds), rtol=1e-12)
            counts = [int(b["count"]) for b in bins if b["group_id"] == row["group_id"]]
            expected, _ = np.histogram(ds, bins=10, range=(0, summary["upper_um"]))
            np.testing.assert_array_equal(expected, group["bins"])
            np.testing.assert_array_equal(expected, counts)
        ET.parse(out / "comparison-1.svg")
        with Image.open(out / "comparison-1.png") as im:
            assert im.width == 3600
            im.verify()
        print("Verified two temporary test groups and", sum(map(len, values.values())), "particles")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("um", type=float)
    args = parser.parse_args()
    check(args.exe, args.source, args.um)
