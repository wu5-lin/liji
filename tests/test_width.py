"""Exact pixel fixtures for the transverse width tool. No research data."""
import csv
import json
import math
import os

import numpy as np
from PIL import Image
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt

from desktop import MainWindow, create_app
from desktop_jobs import open_data, export_measurements
from width_profile import measure_width


def stripe():
    gray = np.full((51, 80), 30, np.uint8)
    gray[:, 30:50] = 210
    return gray


@pytest.mark.parametrize("dark", [False, True])
@pytest.mark.parametrize("vertical", [False, True])
def test_step_edges_and_direction(dark, vertical):
    gray = stripe()
    gray[:, 50:] = 80
    start, end = (8.25, 25.5), (69.75, 25.5)
    if dark:
        gray = 255 - gray
    if vertical:
        gray, start, end = gray.T, start[::-1], end[::-1]
    for a, b in ((start, end), (end, start)):
        item = measure_width(gray, a, b)
        assert item.accepted == 5
        assert item.sd == pytest.approx(0)
        assert item.raw == pytest.approx(20)
        assert item.reading(0.125) == (2.5, "µm")
        assert sorted(p[int(vertical)] for p in item.center.edges) == pytest.approx([30, 50])
        levels = [120, 145]
        assert sorted(item.center.thresholds) == sorted(255-x if dark else x for x in levels)


def test_oblique_and_interpolated_ramp():
    # A straight diagonal through a 20-pixel wide vertical strip.
    item = measure_width(stripe(), (20, 5), (60, 45), count=1)
    assert item.raw == pytest.approx(20 * math.sqrt(2))
    assert item.sd is None
    gray = stripe()
    gray[:, 29:31] = [90, 210]
    item = measure_width(gray, (10, 25), (70, 25))
    assert item.center.edges[0] == pytest.approx((29.75, 25))
    assert item.raw == pytest.approx(20.25)


def test_native_contrast_is_not_lost_in_display_mapping(tmp_path):
    gray = np.full((51, 80), 30000, np.uint16)
    gray[:, 30:50] += 8
    gray[0, :2] = 0, 65535
    path = tmp_path / "native.tif"
    Image.fromarray(gray).save(path)
    data = open_data(path)
    assert np.unique(data.entries[0][1][25]).size == 1
    item = measure_width(data.gray_for(0), (10.5, 25.5), (69.5, 25.5))
    assert item.raw == 20 and item.center.thresholds == (30004, 30004)


def test_flat_half_height_edge_is_ambiguous():
    gray = stripe()
    gray[:, 27:30] = 120
    with pytest.raises(ValueError, match="ambiguous"):
        measure_width(gray, (10.5, 25.5), (69.5, 25.5))


@pytest.mark.parametrize("reason", ["short", "outside", "no_band", "contrast", "ambiguous", "unresolved"])
def test_reject_unreliable_center(reason):
    gray = stripe()
    start, end = (10, 25), (70, 25)
    if reason == "short":
        start = (68, 25)
    elif reason == "outside":
        start = (0, 25)
    elif reason == "no_band":
        gray[:] = 80
    elif reason == "contrast":
        gray[:, 30:50] = 32
    elif reason == "ambiguous":
        gray[:, 20:24] = 210
    else:
        gray[:] = 30
        gray[:, 40] = 210
        start, end = (10.5, 25.5), (70.5, 25.5)
    with pytest.raises(ValueError, match=reason):
        measure_width(gray, start, end)


def test_parallel_sections_exclude_invalid_and_export(tmp_path):
    gray = stripe().astype(np.uint16) + 30000
    gray[0, 50:54] = 30210
    gray[8, :] = 30030
    gray[12, :] = 30500
    gray[12, 30:50] = 30000
    path = tmp_path / "profiles.png"
    Image.fromarray(gray).save(path)
    data = open_data(path)
    item = measure_width(data.gray_for(0), (10, 4.5), (70, 4.5))
    assert item.accepted == 2 and item.bit_depth == 16
    assert item.raw == pytest.approx(22)
    assert item.sd == pytest.approx(math.sqrt(8))
    assert [s.reason for s in item.sections] == ["outside", "", "", "no_band", "polarity"]
    assert item.center.thresholds == (30120, 30120)
    for scale in (None, 0.25):
        folder, count = export_measurements(data, {0: [item]}, scale, tmp_path)
        assert count == 1
        with (folder / "measurements.csv").open(encoding="utf-8-sig") as f:
            row = next(csv.DictReader(f))
        assert row["sections_valid"] == "2" and row["sections_total"] == "5"
        assert float(row["sample_sd_px"]) == item.sd
        with (folder / "width_profiles.csv").open(encoding="utf-8-sig") as f:
            lines = list(csv.DictReader(f))
        assert len(lines) == 5 and all(s["id"] == row["id"] for s in lines)
        assert lines[0]["width_px"] == lines[3]["width_um"] == lines[4]["edges_xy_px"] == ""
        assert lines[0]["rejection"] == "outside"
        assert json.loads(lines[2]["edges_xy_px"]) == [[30, 4.5], [50, 4.5]]
        assert lines[2]["gray_bits"] == "16"
        if scale:
            assert float(lines[1]["width_um"]) == 6
            assert float(row["sample_sd_um"]) == item.sd * scale
        else:
            assert row["sample_sd_um"] == lines[1]["width_um"] == ""


def test_width_interaction_and_calibration(tmp_path):
    app = create_app()
    win = MainWindow(test=True)
    path = tmp_path / "band.png"
    Image.fromarray(stripe()).save(path)
    try:
        win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        win.show()
        app.processEvents()
        win.loaded(path, open_data(path))
        win.geometry_btn.click()
        panel = win.measure
        panel.tools["width"].click()
        win.click_view(4, 25)
        win.click_view(5, 25)
        assert not panel.current and not panel.pending and not panel.dirty
        panel.lines.setCurrentIndex(0)
        assert not panel.spacing.isEnabled()
        win.click_view(10, 25)
        win.view.zoom(1)
        win.click_view(70, 25)
        assert panel.profile.record is panel.current[0]
        assert "20 px" in panel.history.item(0).text()
        win.scale.setText("100 nm")
        assert "2 µm" in panel.history.item(0).text()
        win.switch_language()
        for size in ((920, 645), (1200, 790)):
            win.resize(*size)
            app.processEvents()
            assert not win.grab().isNull()
            assert win.settings_area.horizontalScrollBar().maximum() == 0
        win.roi_btn.click()
        assert not win.view._marks
        win.geometry_btn.click()
        assert len(win.view._marks) == 1
        win.undo()
        assert panel.profile.record is None and not panel.current
        assert not win.measure_export.isEnabled()
    finally:
        win.close()
