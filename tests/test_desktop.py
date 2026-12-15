"""Desktop behaviors that must also work without an interactive display."""
import os
from pathlib import Path
import time

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import desktop_jobs
import provenance
from desktop import MainWindow, create_app
from liji_version import __version__
from test_e2e import _make_composite, _make_single_image


def test_version_and_changelog_match():
    text = (Path(__file__).parents[1] / "CHANGELOG.md").read_text(encoding="utf-8")
    assert text.split("\n## ", 2)[1].startswith(f"v{__version__} ")
    assert provenance.build_meta()["liji_version"] == __version__


def test_packaged_provenance(tmp_path, monkeypatch):
    import sys
    (tmp_path / "build-info.json").write_text('{"commit":"build123","dirty":"clean"}', encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    try:
        provenance._packaged_build.cache_clear()
        assert provenance.get_git_commit.__wrapped__() == "build123"
        assert provenance.get_git_dirty.__wrapped__() == "clean"
    finally:
        provenance._packaged_build.cache_clear()


def test_composite_auto_calibration(tmp_path):
    path = tmp_path / "panels.png"
    _make_composite(path)
    data = desktop_jobs.open_data(path, panel_length=20)
    assert len(data.bars) == len(data.entries) == 4
    for i in range(4):
        params = data.settings(i, {}, {})
        assert abs(params.scaling - 1 / 6) < 0.002
        preview = desktop_jobs.preview(data.entries[i][1], params)
        assert len(preview.filtered([])[0]) >= 5


def test_desktop_rejects_modified_inputs(tmp_path):
    path = tmp_path / "sample.png"
    _make_single_image(path)
    data = desktop_jobs.open_data(tmp_path)
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="File changed"):
        desktop_jobs.export(data, [data.settings(0, {"scaling": 0.1}, {})], tmp_path, print)
    assert not (tmp_path / "Liji-results").exists()


def test_gui_manual_calibration_and_exclusion(tmp_path, monkeypatch):
    app = create_app()
    window = MainWindow(test=True)

    def wait():
        deadline = time.monotonic() + 60
        while window.worker:
            app.processEvents()
            time.sleep(0.01)
            assert time.monotonic() < deadline
        assert not window.errors

    try:
        path = tmp_path / "测试.png"
        _make_single_image(path)
        window.load(path)
        wait()
        assert not window.scale.text()
        monkeypatch.setattr(window, "ask_length", lambda: 10)
        window.manual_btn.click()
        window.click_view(20, 20)
        window.click_view(120, 20)
        assert float(window.scale.text()) == pytest.approx(0.1)
        window.preview_btn.click()
        wait()
        assert len(window.filtered) == 8
        assert window.segmented.isChecked()
        assert sum(window.chart.counts) == len(window.filtered)
        window.original.click()
        window.click_view(100, 120)
        assert len(window.filtered) == 8
        window.segmented.click()
        window.click_view(100, 120)
        assert len(window.filtered) == 7
        assert sum(window.chart.counts) == 7
        window.undo_btn.click()
        assert len(window.filtered) == 8
        assert sum(window.chart.counts) == 8
        before = window.view.transform().m11()
        window.zoom_in.click()
        assert window.view.transform().m11() > before
        window.fit_btn.click()
        assert not window.zoom_out.isEnabled()
        window.switch_language()
        assert window.metrics[0].text() == "8"
        window.min_d.setValue(2.0)
        assert window.analysis is None
        assert not len(window.chart.counts)
        assert window.original.isChecked() and not window.segmented.isEnabled()
        assert window.metrics[0].text() == "—"
        window.load(path)
        wait()
        assert not window.scale.text()
    finally:
        window.close()


def test_desktop_controls_and_empty_canvas():
    app = create_app()
    window = MainWindow(test=True)
    try:
        assert window.results.isHidden() and window.toolbar.isHidden()
        assert window.offset_slider.value() == window.offset.value() == 0
        window.offset_slider.setValue(-23)
        assert window.offset.value() == -23
        window.offset.setValue(19)
        assert window.offset_slider.value() == 19
        window.adaptive.setChecked(True)
        assert not window.offset.isEnabled() and not window.offset_slider.isEnabled()
        window.adaptive.setChecked(False)
        assert window.offset_slider.isEnabled()
        for width, height in ((920, 645), (1200, 790)):
            window.resize(width, height)
            window.switch_language()
            app.processEvents()
            assert not window.grab().isNull()
            assert window.export_btn.isVisibleTo(window)
    finally:
        window.close()


def test_desktop_creates_distinct_runs(tmp_path, monkeypatch):
    path = tmp_path / "sample.png"
    _make_single_image(path)
    data = desktop_jobs.open_data(path)
    settings = [data.settings(0, {"scaling": 0.1}, {})]
    # Test publishing without rendering the same high-resolution figures twice.
    import batch_pipeline
    monkeypatch.setattr(batch_pipeline, "make_combined_histograms", lambda *a, **kw: None)
    monkeypatch.setattr(batch_pipeline, "make_combined_annotated", lambda *a, **kw: None)
    out1, _, _ = desktop_jobs.export(data, settings, tmp_path, print)
    out2, _, _ = desktop_jobs.export(data, settings, tmp_path, print)
    assert out1 != out2
    for out in (out1, out2):
        df = provenance.read_result_csv(out / "data/sample.csv")
        assert len(df) == 8
        assert np.allclose(df["scaling [unit/px]"], 0.1)
