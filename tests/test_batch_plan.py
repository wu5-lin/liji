"""Offline batch templates, group membership, pooled outputs and fast-path parity."""
import csv
from dataclasses import replace
import json
import os
import time

import numpy as np
from PIL import Image
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from batch_plan import ParticlePlan, groups_for
from batch_pipeline import BatchSettings
from desktop import MainWindow, create_app
from desktop_batch import GroupDialog, apply_plan, capture
from desktop_jobs import open_data
from quality import particle_report
from sample_compare import comparison, export_comparison
from test_e2e import _make_single_image, _make_composite


def wait(h, app):
    deadline = time.monotonic() + 90
    while h.worker:
        app.processEvents()
        assert time.monotonic() < deadline
        time.sleep(.01)
    assert not h.errors


def read(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def test_template_is_portable_and_validated(tmp_path):
    original = ParticlePlan(.2, 500, -17, True, False, True, False, True)
    path = tmp_path / "模板.lijit"
    original.save(path)
    assert original == ParticlePlan.read(path)
    doc = json.loads(path.read_bytes())
    assert not {"scale", "calibration", "edits", "groups", "source"} & doc["parameters"].keys()
    for k, v in (("offset", 256), ("ws", "false"), ("min_d", float("nan")), ("max_d", 0),
                 ("min_d", .00001), ("scale", .1), ("offset", True)):
        path.write_text(json.dumps({**doc, "parameters": {**doc["parameters"], k: v}}))
        with pytest.raises(ValueError):
            ParticlePlan.read(path)
    with pytest.raises(ValueError):
        original.save(path.with_suffix(".liji"))


def test_groups_and_pooling(tmp_path):
    assert groups_for([" ", ""], 2) == ()
    for values in (["one"], ["A", " A "], ["A", "b\nc"], ["A", 9]):
        with pytest.raises(ValueError):
            groups_for(values, 2)
    rows = [("a", "组一", .1, np.array([1., 2., 3.])), ("b", "组一", .2, np.array([100.])),
            ("c", "=B", 1, np.array([6.])), ("@d", "empty", .5, np.array([])),
            ("e", "", .3, np.array([200.]))]
    members, summary, curves = comparison(rows)
    assert summary[0]["particles"] == 4 and summary[0]["images_used"] == 2
    assert summary[0]["d50_um"] == 2.5 and summary[0]["mean_um"] == 26.5
    assert summary[1]["sample_sd_um"] is None and summary[1]["group"] == "'=B"
    assert summary[2]["d50_um"] is None and members[3]["image"] == "'@d"
    assert members[-1]["status"] == "unassigned"
    np.testing.assert_array_equal(curves[0][3], [25, 50, 75, 100])
    assert not export_comparison(tmp_path, [rows[0], rows[3]])
    assert not (tmp_path / "sample_comparison.png").exists()


def test_group_roundtrip_and_single_analysis(tmp_path, monkeypatch):
    import batch_pipeline
    app = create_app()
    window = MainWindow(test=True)
    _make_single_image(tmp_path / "a.png")
    _make_single_image(tmp_path / "b.png", seed=3)
    Image.new("L", (640, 480), 0).save(tmp_path / "c.png")
    window.loaded(tmp_path, open_data(tmp_path))
    try:
        window.scale.setText("0.1")
        window.project.calibration = {1: (2, 1)}
        plan = replace(capture(window), offset=4, max_d=18)
        apply_plan(window, plan)
        assert capture(window) == plan and window.scale.text() == "0.1"
        assert window.project.calibration == {1: (2, 1)}
        window.editor.history[0] = ("test", ())
        with pytest.raises(ValueError):
            apply_plan(window, replace(plan, ws=False))
        assert capture(window) == plan
        window.editor.history.clear()
        dialog = GroupDialog(window)
        for i, name in enumerate(("alpha", "beta", "alpha")):
            dialog.grid.selectRow(i)
            dialog.name.setText(name)
            dialog.assign()
        dialog.commit(False)
        assert window.project.groups == ("alpha", "beta", "alpha")
        path = tmp_path / "test.liji"
        assert window.project.save(path)
        window.load(path)
        wait(window, app)
        assert window.project.groups == ("alpha", "beta", "alpha")
        calls = []
        analyze = BatchSettings.analyze_image

        def track(self, gray):
            calls.append(self)
            return analyze(self, gray)

        monkeypatch.setattr(BatchSettings, "analyze_image", track)
        monkeypatch.setattr(batch_pipeline, "make_combined_histograms", lambda *a, **kw: None)
        monkeypatch.setattr(batch_pipeline, "make_combined_annotated", lambda *a, **kw: None)
        window.export()
        wait(window, app)
        out = window.last_result
        assert len(calls) == 3
        groups = read(out / "sample_comparison.csv")
        assert [g["group"] for g in groups] == ["alpha", "beta"]
        assert [g["particles"] for g in groups] == ["8", "8"]
        assert [g["images_used"] for g in groups] == ["1", "1"]
        assert [r["status"] for r in read(out / "sample_members.csv")] == ["included", "included", "empty"]
        assert (out / "sample_comparison.pdf").is_file()
        assert (out / "sample_comparison.png").is_file()
        window.loaded(tmp_path, open_data(tmp_path))
        assert not window.project.groups
    finally:
        window.close()


@pytest.mark.parametrize("panels", [True, False])
def test_fast_sensitivity_matches_full(tmp_path, panels):
    path = tmp_path / "sample.png"
    (_make_composite if panels else _make_single_image)(path)
    data = open_data(path, 20 if panels else None)
    for i in range(len(data.entries)):
        gray = data.gray_for(i)
        base = data.settings(i, dict(scaling=.1, sensitivity=True), {})
        labels, candidates = base.analyze_image(gray)
        df = base.select(candidates, labels)[0]
        for st in (base, replace(base, invert=True, watershed=False, drop_border=False, max_d=6)):
            report = particle_report("sample", gray, df, st)
            for delta, key in ((-1, "minus_1"), (1, "plus_1")):
                alt = replace(st, offset=delta)
                labels, candidates = alt.analyze_image(gray)
                other = alt.select(candidates, labels)[0]
                assert report["n_" + key] == len(other)
                expected = other.equivalent_diameter_area.median() if len(other) else None
                assert report["d50_" + key + "_um"] == expected
