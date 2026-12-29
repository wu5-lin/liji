"""Project resumption, reference measurements and sensitivity using only generated fixtures."""
import csv
from argparse import ArgumentTypeError
from dataclasses import replace
import json
import os
import time

import numpy as np
from PIL import Image
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from desktop import MainWindow, create_app
from desktop_jobs import export_measurements, open_data
from desktop_quality import apply_quality
from measurements import Measurement
import project_store as store
from quality import Reference, component, particle_report, relative
import roi_analysis
from test_e2e import _make_composite, _make_single_image


@pytest.fixture
def window(tmp_path):
    app = create_app()
    path = tmp_path / "source.png"
    _make_single_image(path)
    w = MainWindow(test=True)
    w.loaded(path, open_data(path))
    yield w
    wait(w)
    w.close()
    app.processEvents()


def wait(w):
    deadline = time.monotonic() + 30
    while w.worker:
        create_app().processEvents()
        assert time.monotonic() < deadline
        time.sleep(.01)


def rows(path):
    with path.open(encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def test_project_revisions_and_replay(tmp_path, window):
    h = window
    path = tmp_path / "试验.liji"
    h.scale.setText("100 nm")
    h.geometry_btn.click()
    h.click_view(10, 20)
    assert not h.project.save(path)
    h.click_view(110, 20)
    apply_quality(h, 2, 2, 9, True)
    h.roi_btn.click()
    h.click_view(10, 10)
    h.click_view(150, 200)
    h.roi.buttons["exclude"].click()
    h.click_view(80, 90)
    h.click_view(110, 130)
    h.roi.auto.setChecked(False)
    h.roi.level.setValue(112)
    h.grains_btn.click()
    h.preview()
    wait(h)
    h.click_view(100, 120)
    assert len(h.editor.current) == 1
    assert h.project.save(path)
    expected = store.snapshot(h)
    assert str(tmp_path) not in path.read_text(encoding="utf8")
    h.roi_btn.click()
    h.undo()
    assert h.project.save()
    h.measure.spacing.setValue(9)
    assert h.project.autosave()
    assert store.read(path)[0]["draft"]["spacing"] == 9
    h.load(path)
    wait(h)
    assert not h.errors and h.measure.spacing.value() == 9 and h.roi_btn.isChecked()
    assert h.measure.current[0].deviations(.1) == pytest.approx((1, 100 / 9))
    assert h.settings([0])[0].cal_rel_unc == .01
    h.project.revert("previous")
    wait(h)
    assert not h.errors and store.snapshot(h) == expected
    h.preview()
    wait(h)
    assert not h.errors and len(h.filtered) == 7
    h.project.revert("saved")
    wait(h)
    assert h.roi_btn.isChecked() and not h.roi.current[1]
    assert h.project.autosave() and "draft" not in store.read(path)[0]


def test_input_changed_and_concurrent_editor(tmp_path, window):
    path = tmp_path / "sample.liji"
    assert window.project.save(path)
    doc, token = store.read(path)
    doc["saved"]["offset"] = 2
    store.write(path, doc, token)
    window.offset.setValue(1)
    assert not window.project.autosave()
    assert store.read(path)[0]["saved"]["offset"] == 2
    original = window.data
    Image.new("L", (20, 20)).save(window.source)
    window.load(path)
    wait(window)
    assert window.data is original and "changed" in window.errors[-1]


def test_load_validation(tmp_path, window):
    path = tmp_path / "sample.liji"
    assert window.project.save(path)
    for value in ("../source.png", "C:\\file.png", "//share/image.png", ".", "CON"):
        doc = dict(window.project.doc, source=value)
        path.write_text(json.dumps(doc), encoding="utf8")
        with pytest.raises(ValueError):
            store.read(path)
    data = window.data
    for name, value in (("min_d", float("nan")), ("index", -1), ("scale", "unknown"), ("mode", "bad")):
        doc = dict(window.project.doc, saved={**window.project.doc["saved"], name: value})
        with pytest.raises((ValueError, ArgumentTypeError)):
            store.restore(data, doc, "saved")


def test_panel_and_folder_calibration(tmp_path, window):
    source = tmp_path / "panels.png"
    _make_composite(source)
    window.loaded(source, open_data(source, 20))
    window.files.setCurrentIndex(2)
    apply_quality(window, 3, 2, None, False)
    path = tmp_path / "panels.liji"
    assert window.project.save(path)
    window.load(path)
    wait(window)
    assert not window.errors and len(window.data.bars) == 4
    assert window.index == 2 and window.project.calibration == {2: (3, 2)}
    assert window.settings([1])[0].cal_rel_unc is None
    window.loaded(tmp_path, open_data(tmp_path))
    assert not window.project.calibration
    assert window.project.save(tmp_path / "all.liji")
    window.load(tmp_path / "all.liji")
    wait(window)
    assert not window.errors and window.source == tmp_path


def test_native_image_change(tmp_path, window):
    path = tmp_path / "native.tif"
    a = np.arange(256, dtype=np.uint16).reshape(16, 16) * 10
    Image.fromarray(a).save(path)
    window.loaded(path, open_data(path))
    window.roi_btn.click()
    window.roi.auto.setChecked(False)
    window.roi.level.setValue(1300)
    assert window.project.save(tmp_path / "deep.liji")
    Image.fromarray(a + 1).save(path)
    other = open_data(path)
    np.testing.assert_array_equal(window.rgb, other.entries[0][1])
    with pytest.raises(ValueError, match="changed"):
        store.restore(other, window.project.doc, "saved")


def test_mixed_depth_switches_outside_roi_and_reopens(tmp_path, window):
    Image.fromarray(np.arange(65536, dtype=np.uint16).reshape(256, 256)).save(tmp_path / "z.tif")
    window.loaded(tmp_path, open_data(tmp_path))
    assert set(window.data.native_gray) == {1}
    roi = window.roi
    window.roi_btn.click()
    roi.auto.setChecked(False)
    roi.level.setValue(87)
    window.files.setCurrentIndex(1)
    assert roi.auto.isChecked() and roi.level.maximum() == 65535
    roi.auto.setChecked(False)
    roi.level.setValue(30001)
    window.geometry_btn.click()
    window.files.setCurrentIndex(0)
    assert not roi.auto.isChecked() and roi.level.value() == 87
    path = tmp_path / "mixed.liji"
    assert window.project.save(path)
    window.load(path)
    wait(window)
    assert not window.errors and roi.level.value() == 87
    window.files.setCurrentIndex(1)
    window.roi_btn.click()
    assert roi.level.value() == 30001 and not roi.auto.isChecked()
    roi.preview()
    wait(window)
    assert roi.result.target_px == 65535 - 30001
    window.files.setCurrentIndex(0)
    roi.auto.setChecked(True)
    assert window.project.autosave()
    window.load(path)
    wait(window)
    assert not window.errors and roi.auto.isChecked()
    window.files.setCurrentIndex(1)
    assert not roi.auto.isChecked() and roi.level.value() == 30001


def test_legacy_mixed_depth_project(tmp_path, window):
    Image.fromarray(np.ones((32, 32), dtype=np.uint16)).save(tmp_path / "z.tif")
    window.loaded(tmp_path, open_data(tmp_path))
    path = tmp_path / "old.liji"
    assert window.project.save(path)
    doc, token = store.read(path)
    doc["saved"].update(level=1400, auto=False, mode="geometry")
    store.write(path, doc, token)
    window.load(path)
    wait(window)
    assert not window.errors and window.roi.auto.isChecked()
    window.files.setCurrentIndex(1)
    assert window.roi.level.value() == 1400


def test_discard_choices_and_draft_conflict(window, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox
    buttons = QMessageBox.StandardButton
    window.test = False
    window.geometry_btn.click()
    window.click_view(10, 20)
    choices = []

    def prompt(parent, title, message, options, default):
        choices.append(options)
        return answer

    monkeypatch.setattr(QMessageBox, "question", prompt)
    answer = buttons.Cancel
    assert not window.allow_discard() and not choices[-1] & buttons.Save
    window.click_view(100, 20)
    assert not window.allow_discard() and choices[-1] & buttons.Save
    answer = buttons.Discard
    assert window.allow_discard()
    answer = buttons.Save
    with monkeypatch.context() as ctx:
        ctx.setattr(window.project, "save", lambda **kw: False)
        assert not window.allow_discard()
    window.test = True
    path = tmp_path / "experiment.liji"
    assert window.project.save(path)
    path.write_bytes(b"external change")
    window.scale.setText("1")
    assert not window.project.autosave() and window.project.save_error
    assert path.read_bytes() == b"external change"
    assert window.project.save(tmp_path / "copy.liji") and not window.project.save_error
    assert path.read_bytes() == b"external change"


def test_same_clock_exports_keep_both_results(tmp_path, window, monkeypatch):
    from datetime import datetime
    from unittest.mock import Mock

    monkeypatch.setattr("batch_output.datetime", Mock(now=lambda: datetime(2026, 1, 1)))
    records = {0: [Measurement.make("length", ((0, 0), (30, 40)))]}
    first, _ = export_measurements(window.data, records, None, tmp_path)
    original = (first / "measurements.csv").read_bytes()
    second, _ = export_measurements(window.data, records, .1, tmp_path)
    assert first != second
    assert (first / "measurements.csv").read_bytes() == original
    assert (second / "measurements.csv").read_bytes() != original


def test_quality_csv(tmp_path, window):
    line = Measurement.make("length", ((0, 0), (30, 40)))
    records = {0: [Reference.check(line, 4), Measurement.make("area", [(0, 0), (30, 0), (30, 40)]),
                   Measurement.make("angle", [(0, 0), (5, 0), (5, 5)])]}
    for scale, cal in [(None, {0: (2, 2)}), (.1, {}), (.1, {0: (2, 2)})]:
        folder, count = export_measurements(window.data, records, scale, tmp_path, cal)
        line, area, angle = rows(folder / "measurements.csv")
        assert count == 3 and angle["cal_u_in_unit"] == ""
        assert line["signed_error_percent"] == ("25.0" if scale else "")
        if scale and cal:
            assert float(line["cal_u_in_unit"]) == pytest.approx(.05)
            assert float(area["cal_u_in_unit"]) == pytest.approx(.12)
        else:
            assert line["cal_u_in_unit"] == area["cal_u_in_unit"] == ""
    roi = roi_analysis.preview(window.data, 0, roi_analysis.Region(threshold=128), .1)
    dest = roi_analysis.export(window.data, 0, roi, tmp_path, (2, 2))
    row = rows(dest / "roi.csv")[0]
    assert float(row["target_area_cal_u_um2"]) == pytest.approx(.02 * float(row["target_um2"]))
    assert float(row["area_percent_at_threshold_plus_1"]) == 100 * roi.adjacent_counts[1] / roi.valid_px


def test_particle_sensitivity(window):
    window.scale.setText("0.1")
    base = window.settings([0])[0]
    gray = window.data.gray_for(0)
    labels, candidates = base.analyze_image(gray)
    df = base.select(candidates, labels)[0]
    first = particle_report("test", gray, df.iloc[:1], base)
    assert first["sample_sd_um"] is first["d50_cal_u_um"] is first["n_plus_1"] is None
    settings = replace(base, sensitivity=True, cal_rel_unc=.01, cal_k=2)
    row = particle_report("test", gray, df, settings)
    assert row["sample_sd_um"] == pytest.approx(df.equivalent_diameter_area.std())
    assert row["d50_cal_u_um"] == pytest.approx(.01 * df.equivalent_diameter_area.median())
    for delta, key in ((-1, "minus_1"), (1, "plus_1")):
        st = replace(base, offset=delta)
        labels, candidates = st.analyze_image(gray)
        alt = st.select(candidates, labels)[0]
        assert row["n_" + key] == len(alt)
        assert row["d50_" + key + "_um"] == alt.equivalent_diameter_area.median()
    for st, reason in ((replace(settings, adaptive=True), "adaptive"),
                       (replace(settings, removed=((10, 10),)), "manual_edits")):
        r = particle_report("test", gray, df, st)
        assert r["sensitivity"] == reason and r["n_plus_1"] is None
    assert component(5, None) is relative(None) is relative(0) is None
    for args in ((1, 0), (1, -1), (float("nan"), 1), (1, float("inf")), (-1, 1)):
        with pytest.raises(ValueError):
            relative(*args)
