"""Geometry reference cases and interaction tests, using only generated fixtures."""
import csv
import json
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import desktop_jobs
from desktop import MainWindow, create_app
from measurements import Measurement
from provenance import sha1_of_file
from test_e2e import _make_composite, _make_single_image


def test_measure_raw_and_calibrated():
    line = Measurement.make("length", [(0.25, 0.5), (3.25, 4.5)])
    assert line.reading() == (5, "px")
    assert line.reading(0.2) == (1, "µm")
    angle = Measurement.make("angle", [(0, 3), (0, 0), (4, 0)])
    assert angle.reading() == angle.reading(0.2) == (90, "°")
    points = [(0, 0), (4, 0), (4, 2), (2, 2), (2, 4), (0, 4)]
    for order in (points, points[::-1]):
        poly = Measurement.make("area", order)
        assert poly.reading() == (12, "px²")
        assert poly.reading(0.5) == (3, "µm²")
    with pytest.raises(ValueError):
        line.reading(float("inf"))


@pytest.mark.parametrize("kind, points", [
    ("angle", [(0, 0), (0, 0), (2, 2)]),
    ("length", [(0, 0), (float("nan"), 1)]),
    ("area", [(0, 0), (1, 0), (2, 0)]),
    ("area", [(0, 0), (4, 4), (0, 4), (3, 0)]),
    ("area", [(0, 0), (4, 0), (3, 0), (0, 4)]),
])
def test_reject_invalid_geometry(kind, points):
    with pytest.raises(ValueError):
        Measurement.make(kind, points)


def read_csv(folder):
    with (folder / "measurements.csv").open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def test_measurement_export_uses_each_panel_scale(tmp_path):
    path = tmp_path / "panels.png"
    _make_composite(path)
    data = desktop_jobs.open_data(path, panel_length=20)
    bar, bounds = data.bars[1]
    data.bars[1] = ((bar[0] / 2, *bar[1:]), bounds)
    line = Measurement.make("length", [(0, 0), (3, 4)])
    folder, count = desktop_jobs.export_measurements(data, {0: [line], 1: [line]}, 99, tmp_path)
    rows = read_csv(folder)
    assert count == len(rows) == 2
    for i, row in enumerate(rows):
        assert int(row["panel_index"]) == i + 1
        assert json.loads(row["panel_bbox_r0_r1_c0_c1"]) == list(data.bars[i][1])
        assert float(row["value"]) == pytest.approx(5 * data.bars[i][0][0] / data.bars[i][0][1])
    assert rows[0]["um_per_px"] != rows[1]["um_per_px"]
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="File changed"):
        desktop_jobs.export_measurements(data, {0: [line]}, None, tmp_path)


def test_measurement_interaction_and_export(tmp_path):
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
        a = tmp_path / "a.png"
        _make_single_image(a)
        _make_single_image(tmp_path / "b.png")
        win.geometry_btn.click()
        assert not win.measure_export.isEnabled()
        win.load(tmp_path)
        wait()
        panel = win.measure
        win.click_view(10, 10)
        win.view.zoom(1)
        win.click_view(40, 50)
        assert panel.current[0].reading() == (50, "px")
        assert not win.removed
        win.measure_export.click()
        wait()
        row = read_csv(win.last_result)[0]
        assert row["unit"] == "px" and not row["um_per_px"]
        assert row["source_sha1"] == sha1_of_file(a)
        assert not panel.dirty
        win.next.click()
        assert not panel.current
        panel.tools["area"].click()
        for p in [(0, 0), (100, 0), (0, 40)]:
            win.click_view(*p)
        assert not win.measure_export.isEnabled()
        win.undo()
        assert len(panel.pending) == 2
        win.click_view(0, 20)
        panel.close_polygon.click()
        assert panel.current[0].raw == 1000
        win.scale.setText("-3")
        assert not win.measure_export.isEnabled()
        win.scale.setText("100 nm")
        win.switch_language()
        win.grains_btn.click()
        assert not win.view._marks
        win.geometry_btn.click()
        win.back.click()
        assert len(win.view._marks) == 1
        assert panel.current[0].raw == 50
        win.measure_export.click()
        wait()
        line, area = read_csv(win.last_result)
        assert line["unit"] == "µm" and float(line["value"]) == 5
        assert area["unit"] == "µm²" and float(area["value"]) == 10
        assert json.loads(area["points_xy_px"])[-1] == [0, 20]
        win.undo()
        assert not panel.current
    finally:
        win.close()
