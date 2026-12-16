"""Reference pixel counts, mask round trips and desktop ROI state."""
import csv
import json
import os
import time

import numpy as np
import pytest
from PIL import Image

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from desktop import MainWindow, create_app
from desktop_jobs import open_data
from provenance import sha1_of_file
from roi_analysis import Region, analyze, export, preview, raster, rectangle
from test_e2e import _make_composite


def test_pixel_center_and_winding():
    shape = 8, 10
    box = rectangle((6.5, 5.5), (1.5, 2.5))
    expected = np.zeros(shape, bool)
    expected[2:5, 1:6] = True
    np.testing.assert_array_equal(raster(shape, box), expected)
    points = ((1, 2), (6, 2), (6, 3), (3, 3), (3, 5), (1, 5))
    expected[3:5, 3:] = False
    for order in (points, points[::-1]):
        np.testing.assert_array_equal(raster(shape, order), expected)
    triangle = raster(shape, ((0, 0), (4, 0), (0, 4)))
    assert triangle.sum() == 6  # centres on the right edge are excluded


@pytest.mark.parametrize("points", [
    ((0, 0), (8, 8), (0, 7), (6, 1)),
    ((0, 0), (1, 1), (2, 2)),
    rectangle((0, 0), (0.1, 0.1)),
    rectangle((-1, 2), (7, 6)),
])
def test_bad_regions_are_rejected(points):
    with pytest.raises(ValueError):
        raster((10, 10), points)


def test_clipped_object_counts_for_area_only_and_hole_stays_empty():
    gray = np.zeros((15, 16), dtype=np.uint8)
    gray[4:7, 5:8] = 200
    gray[5, 6] = 0
    gray[9:11, 0:4] = 180
    roi = Region(rectangle((2, 2), (12, 12)))
    result = analyze(gray, roi, scale=0.25)
    assert (result.valid_px, result.target_px, result.percent) == (100, 12, 12.0)
    assert not result.target[5, 6]
    assert result.edge.tolist() == [False, True]
    np.testing.assert_allclose(result.diameters, [2 * (8/np.pi)**.5 * .25])
    assert result.sizes.sum() == result.target_px
    assert result.threshold == 0
    gray[~result.valid] = 255
    other = analyze(gray, roi)
    assert other.threshold == result.threshold
    np.testing.assert_array_equal(other.target, result.target)


def test_exclusions_union_and_boundary():
    gray = np.zeros((10, 10), dtype=np.uint8)
    gray[2:6, 1:6] = 200
    exclusions = (rectangle((2, 2), (4, 5)), rectangle((3, 3), (6, 5)))
    region = Region(exclusions=exclusions, threshold=100, mask_panel=True)
    stamp = np.zeros_like(gray, bool)
    stamp[0] = True
    result = analyze(gray, region, annotation=stamp)
    assert result.selected_px == 100
    assert result.valid_px == 100 - 10 - (6+6-2)
    assert result.target_px == 20 - 10
    assert result.percent == 12.5
    assert len(result.diameters) == 0
    with pytest.raises(ValueError, match="No valid"):
        analyze(gray, region, annotation=np.ones_like(gray, bool))


def test_manual_polarity_threshold_ties_and_uniform_fields():
    gray = np.array([[49, 50, 51, 52]], np.uint8)
    bright = analyze(gray, Region(threshold=50))
    dark = analyze(gray, Region(threshold=50, dark=True))
    np.testing.assert_array_equal(bright.target, [[False, False, True, True]])
    np.testing.assert_array_equal(dark.target, ~bright.target)
    assert dark.adjacent_counts == (1, 3)
    assert bright.adjacent_counts == (3, 1)
    blank = np.full((4, 5), 200, np.uint8)
    with pytest.raises(ValueError, match="Uniform"):
        analyze(blank, Region())
    assert analyze(blank, Region(threshold=200)).percent == 0
    assert analyze(blank, Region(threshold=199)).percent == 100
    with pytest.raises(ValueError, match="Threshold"):
        analyze(blank, Region(threshold=256))


@pytest.mark.parametrize("extension", [".png", ".tiff"])
def test_uint16_preserved_and_exported(tmp_path, extension):
    path = tmp_path / ("16位灰度" + extension)
    gray = np.full((30, 40), 30000, np.uint16)
    gray[5:15, 7:17] = 30001
    Image.fromarray(gray).save(path)
    for source in (path, tmp_path):
        dataset = open_data(source)
        np.testing.assert_array_equal(dataset.native_gray[0], gray)
        result = preview(dataset, 0, Region(), None)
        assert result.bits == 16 and result.threshold == 30000
        assert result.target_px == 100
    folder = export(dataset, 0, result, tmp_path)
    with (folder / "roi.csv").open(encoding="utf-8-sig") as stream:
        row = next(csv.DictReader(stream))
        assert row["um_per_px"] == row["target_um2"] == ""
        assert row["source_sha1"] == sha1_of_file(path)
        assert row["diameter_unit"] == "px"
    for name, array in (("valid", result.valid), ("target", gray > 30000)):
        with Image.open(folder / (name + ".png")) as im:
            np.testing.assert_array_equal(np.array(im) > 0, array)
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="File changed"):
        export(dataset, 0, result, tmp_path)


def test_panel_annotation_and_per_panel_calibration(tmp_path):
    path = tmp_path / "panels.png"
    _make_composite(path)
    data = open_data(path, 20)
    region = Region(mask_panel=True, threshold=100)
    result = preview(data, 1, region, 999)
    assert result.scale == data.bars[1][0][0] / data.bars[1][0][1]
    assert not result.valid[:int(result.valid.shape[0]*.16)].any()
    assert not result.target[~result.valid].any()
    out = export(data, 1, result, tmp_path)
    with (out / "roi.csv").open(encoding="utf-8-sig") as stream:
        row = next(csv.DictReader(stream))
    assert json.loads(row["panel_bbox_r0_r1_c0_c1"]) == list(data.bounds[1])
    assert int(row["panel_index"]) == 2
    assert float(row["target_um2"]) == pytest.approx(result.target_px * result.scale**2)
    with (out / "components.csv").open(encoding="utf-8-sig") as stream:
        records = list(csv.DictReader(stream))
    assert sum(int(r["area_px_in_roi"]) for r in records) == result.target_px
    assert all(bool(row["diameter_px"]) == (row["touches_boundary"] == "False") for row in records)


def test_roi_controls_preview_and_export(tmp_path):
    app = create_app()
    win = MainWindow(test=True)
    def wait():
        deadline = time.monotonic() + 60
        while win.worker:
            app.processEvents()
            time.sleep(.01)
            assert time.monotonic() < deadline
        assert not win.errors
    try:
        gray = np.zeros((80, 90), np.uint8)
        gray[25:35, 25:35] = 210
        for name in ("a", "b"):
            Image.fromarray(gray).save(tmp_path / (name + ".png"))
        win.roi_btn.click()
        assert not win.roi_preview.isEnabled()
        win.load(tmp_path)
        wait()
        win.click_view(20, 20)
        assert not win.roi_preview.isEnabled()
        win.view.zoom(1)
        win.click_view(40, 40)
        win.roi_preview.click()
        wait()
        assert win.roi.result.percent == 25
        win.original.click()
        win.segmented.click()
        win.roi.buttons["exclude"].click()
        win.click_view(20, 20)
        win.click_view(30, 30)
        assert not win.roi_export.isEnabled()
        win.preview()
        wait()
        assert win.roi.result.valid_px == 300 and win.roi.result.target_px == 75
        win.undo()
        win.roi.dark.click()
        assert not win.roi_export.isEnabled()
        win.scale.setText("0.5")
        win.preview()
        wait()
        assert win.roi.result.percent == 75
        win.roi_export.click()
        wait()
        assert (win.last_result / "target.png").exists()
        win.next.click()
        assert win.roi.current == ((), ())
        assert not win.roi_export.isEnabled()
        win.back.click()
        assert win.roi.current[0] == rectangle((20, 20), (40, 40))
        win.roi.buttons["poly"].click()
        for xy in [(10, 10), (20, 10), (20, 20)]:
            win.click_view(*xy)
        win.roi.finish_btn.click()
        assert len(win.roi.current[0]) == 3
        win.roi.auto.click()
        win.roi.level.setValue(50)
        win.roi.reset_btn.click()
        win.preview()
        wait()
        assert win.roi.result.threshold == 50 and win.roi.result.valid_px == gray.size
        win.grains_btn.click()
        assert win.roi_stats.isHidden() and not win.view._marks
    finally:
        win.close()
