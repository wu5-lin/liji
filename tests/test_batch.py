"""批处理的预览、结果保护和异常恢复。测试仅使用临时目录和已有的合成图夹具。"""
import argparse
from pathlib import Path
from queue import Queue
from types import SimpleNamespace

import numpy as np
import pytest

import batch_analyze as cli
import batch_analyze_gui as gui
import batch_pipeline as pipeline
import particle_analysis_cv as cv
from batch_output import RESULTS_NAME, prepare_results_dir
from batch_pipeline import BatchSettings, run_batch
from provenance import read_result_csv
from test_e2e import _make_single_image


@pytest.mark.parametrize("value", ["0", "-1 nm", "1e999"])
def test_invalid_scale_never_prompts(value, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "CONFIG_PATH", tmp_path / "cfg.json")
    args = argparse.Namespace(folder=tmp_path, scaling=value, max_d=20)
    with pytest.raises(ValueError, match="比例尺"):
        cli.get_inputs(args)


def test_reject_ambiguous_output_names(tmp_path):
    _make_single_image(tmp_path / "a.PNG")
    _make_single_image(tmp_path / "a.tif")
    with pytest.raises(ValueError, match="输出重名"):
        cli.collect_entries(tmp_path)
    assert not (tmp_path / RESULTS_NAME).exists()


def test_gui_preview_cache_and_single_export(tmp_path, monkeypatch):
    _make_single_image(tmp_path / "a.png")
    out = tmp_path / RESULTS_NAME
    (out / "data").mkdir(parents=True)
    previous = [out / "data/b.csv", out / "data/a_refined.npz", out / "summary_stats.csv"]
    for path in previous:
        path.write_bytes(b"keep")
    monkeypatch.setattr(gui.BatchGUI, "_build_fig", lambda self: None)
    app = gui.BatchGUI(tmp_path, 0.1, 20)
    assert all(p.read_bytes() == b"keep" for p in previous)

    calls = 0
    analyze = cv.analyze

    def counted(*args, **kwargs):
        nonlocal calls
        calls += 1
        return analyze(*args, **kwargs)

    monkeypatch.setattr(cv, "analyze", counted)
    _, labels, df, _ = app.compute()
    assert len(df) == 8
    app.min_d = 0.8
    app.max_d = 10
    app.drop_border = False
    app._visible = labels, df
    app.ax_img = object()
    monkeypatch.setattr(app, "_paint", lambda *args: None)
    click = SimpleNamespace(inaxes=app.ax_img, xdata=100, ydata=120, button=1)
    app._on_click(click)
    app._on_click(click)
    assert len(app.removed[0]) == 1
    assert calls == 1
    app.min_d = 0.4
    _, _, preview, keep = app.compute()
    assert calls == 2
    assert len(preview) == keep.sum() == 7

    jobs = [(app.entries[0], app._settings(0))]
    app.removed[0].clear()
    app.max_d = 1
    assert run_batch(tmp_path, jobs, mode="batch_gui", single=True) == 1
    csv = out / "data/a.csv"
    back = read_result_csv(csv)
    assert back["mask_index"].tolist() == preview["mask_index"].tolist()
    np.testing.assert_allclose(back["equivalent_diameter_area"], preview["equivalent_diameter_area"])
    assert "# n_manual_removals: 1" in csv.read_text(encoding="utf-8-sig")
    assert all(p.read_bytes() == b"keep" for p in previous)


def test_adaptive_matches_single_image(tmp_path):
    gray = _make_single_image(tmp_path / "image.png")
    settings = BatchSettings(0.1, adaptive=True, watershed=False, offset=3)
    prep = cv.preprocess(gray)
    mask = cv.binary_mask(prep, offset=3, use_adaptive=True)
    expected = cv.split_connected(mask, use_watershed=False, fill_holes=False)
    np.testing.assert_array_equal(settings.segment(prep), expected)


def test_offset_slider_restarts_public_timer():
    events = []
    timer = SimpleNamespace(stop=lambda: events.append("stop"),
                            start=lambda: events.append("start"))
    app = SimpleNamespace(s_off=SimpleNamespace(val=5), _timer=timer,
                          _set_param=lambda key, value: events.append((key, value)))
    gui.BatchGUI._on_offslider(app)
    assert events == [("offset", 5), "stop", "start"]


def test_full_export_preserves_refinements_and_retires_old_outputs(tmp_path):
    out = tmp_path / RESULTS_NAME
    staged = tmp_path / "staged"
    for root in (out, staged):
        (root / "data").mkdir(parents=True)
    (out / "data/stale.csv").write_bytes(b"old")
    (out / "data/a.csv").write_bytes(b"old")
    for name in ("a_refined.csv", "a_refined.npz", "notes.txt"):
        (out / "data" / name).write_bytes(b"keep")
    (staged / "data/a.csv").write_bytes(b"new")
    prepare_results_dir(tmp_path, staged=staged)
    assert (out / "data/a.csv").read_bytes() == b"new"
    assert not (out / "data/stale.csv").exists()
    assert next(out.glob("previous/*/data/stale.csv")).read_bytes() == b"old"
    for name in ("a_refined.csv", "a_refined.npz", "notes.txt"):
        assert (out / "data" / name).read_bytes() == b"keep"


def test_no_results_and_failed_plot_leave_prior_batch_intact(tmp_path, monkeypatch):
    _make_single_image(tmp_path / "a.png")
    entry, = cli.collect_entries(tmp_path)
    out = tmp_path / RESULTS_NAME
    out.mkdir()
    summary = out / "summary_stats.csv"
    summary.write_bytes(b"prior")
    jobs = [(entry, BatchSettings(0.1, min_d=15))]
    assert run_batch(tmp_path, jobs, mode="batch_folder") == 0
    assert summary.read_bytes() == b"prior"

    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(pipeline, "make_combined_histograms", fail)
    with pytest.raises(OSError, match="disk full"):
        run_batch(tmp_path, [(entry, BatchSettings(0.1))], mode="batch_folder")
    assert list(out.iterdir()) == [summary]
    assert summary.read_bytes() == b"prior"
    assert not list(tmp_path.glob(".liji-export-*"))


def test_restore_batch_after_publish_error(tmp_path, monkeypatch):
    out = tmp_path / RESULTS_NAME
    staged = tmp_path / "staged"
    for root, value in ((out, b"old"), (staged, b"new")):
        (root / "data").mkdir(parents=True)
        (root / "data/a.csv").write_bytes(value)
        (root / "summary_stats.csv").write_bytes(value)
    replace = Path.replace

    def locked(path, dest):
        if path == staged / "summary_stats.csv":
            raise PermissionError("locked")
        return replace(path, dest)

    monkeypatch.setattr(Path, "replace", locked)
    with pytest.raises(PermissionError, match="locked"):
        prepare_results_dir(tmp_path, staged=staged)
    assert (out / "summary_stats.csv").read_bytes() == b"old"
    assert (out / "data/a.csv").read_bytes() == b"old"
    assert not list(out.glob(".backup-*"))


def test_worker_always_signals_completion(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("summary locked")

    monkeypatch.setattr(gui, "run_batch", fail)
    queue = Queue()
    gui.BatchGUI._apply_worker(SimpleNamespace(folder=tmp_path), queue, [], False, 0.1, 20)
    assert queue.get_nowait()[0] == "log"
    kind, msg = queue.get_nowait()
    assert kind == "done" and "summary locked" in msg
