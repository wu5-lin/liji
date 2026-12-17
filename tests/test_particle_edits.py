"""Synthetic label maps, interactive corrections and consistency of exported masks."""
import os
import time
import json

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from desktop import MainWindow, create_app
from particle_edits import Edit, digest, replay
from provenance import read_result_csv
from test_e2e import _make_single_image


def sample():
    labels = np.zeros((32, 50), np.int32)
    labels[6:18, 5:23] = 1
    labels[6:18, 24:32] = 2
    labels[6:18, 40:46] = 3
    return labels


SPLIT = Edit("split", 1, ((8, 8), (14, 2), (14, 22)))
MERGE = Edit("merge", 1, ((6, 7), (25, 7)), 2)
BOX = ((4, 5), (19, 5), (19, 17), (4, 17))
REDRAW = Edit("redraw", 1, ((7, 7), *BOX))
ADD = Edit("add", 0, ((10, 20), (17, 20), (17, 25), (10, 25)))


def test_split_and_merge_conserve_foreground_and_restore():
    base = sample()
    signature = digest(base)
    split = replay(base, [SPLIT], signature)
    assert np.count_nonzero(split == 4) == np.count_nonzero(split == 1) == 108
    np.testing.assert_array_equal(split > 0, base > 0)
    reverse = Edit("split", 1, ((8, 8), (14, 22), (14, 2)))
    np.testing.assert_array_equal(split, replay(base, [reverse], signature))
    merge = Edit("merge", int(split[7, 6]), ((6, 7), (20, 7)), int(split[7, 20]))
    joined = replay(base, [SPLIT, merge], signature)
    assert (joined[6:18, 5:23] == merge.target).all()
    np.testing.assert_array_equal(joined > 0, base > 0)
    # One-pixel gap is kept as background.
    combined = replay(base, [MERGE], signature)
    assert np.count_nonzero(combined == 1) == 312 and not combined[:, 23].any()
    np.testing.assert_array_equal(base, sample())


def test_polygon_exact_pixels_and_blocked_annotations():
    base = sample()
    changed = replay(base, (REDRAW, ADD), digest(base))
    assert np.count_nonzero(changed == 1) == 15 * 12
    assert np.count_nonzero(changed == 4) == 7 * 5
    np.testing.assert_array_equal(changed == 2, base == 2)
    blocked = np.zeros_like(base, bool)
    blocked[20, 10] = True
    with pytest.raises(ValueError, match="annotation"):
        replay(base, [ADD], digest(base), blocked)
    with pytest.raises(ValueError, match="Segmentation changed"):
        replay(changed, [SPLIT], digest(base))
    np.testing.assert_array_equal(base, sample())


@pytest.mark.parametrize("edit", [
    Edit("merge", 1, ((6, 7), (42, 7)), 3),
    Edit("merge", 1, ((6, 7), (9, 7)), 1),
    Edit("split", 1, ((8, 8), (7, 8), (7, 10))),
    Edit("split", 1, ((8, 8), (0, 3), (32, 3))),
    Edit("redraw", 1, ((8, 8), *ADD.points)),
    Edit("add", 0, BOX),
    Edit("add", 0, (BOX[0], BOX[2], BOX[1], BOX[3])),
    Edit("exclude", 2, ((8, 8),)),
    Edit("add", 0, ((-1, 0), (0, 5), (10, 0))),
])
def test_rejected_edits_leave_input_intact(edit):
    base = sample()
    with pytest.raises(ValueError):
        replay(base, (edit,), digest(base))
    np.testing.assert_array_equal(base, sample())


def test_desktop_edit_history_and_reproducible_export(tmp_path):
    app = create_app()
    w = MainWindow(test=True)
    editor = w.editor

    def wait():
        deadline = time.monotonic() + 60
        while w.worker:
            app.processEvents()
            time.sleep(.01)
            assert time.monotonic() < deadline
        assert not w.errors

    def edit(tool, *points):
        editor.tools[tool].click()
        for point in points:
            w.click_view(*point)
        if tool in ("redraw", "add"):
            assert not w.export_btn.isEnabled()
            editor.finish_btn.click()
        wait()

    try:
        _make_single_image(tmp_path / "a.png")
        _make_single_image(tmp_path / "b.png")
        w.load(tmp_path)
        wait()
        w.scale.setText("0.1")
        w.preview()
        wait()
        base = w.analysis.labels.copy()
        edit("split", (100, 120), (100, 90), (100, 150))
        assert len(w.filtered) == 9
        assert not w.ws.isEnabled() and w.min_d.isEnabled()
        np.testing.assert_array_equal(base > 0, w.analysis.labels > 0)
        edit("merge", (95, 120), (105, 120))
        assert len(w.filtered) == 8
        np.testing.assert_array_equal(base > 0, w.analysis.labels > 0)
        edit("redraw", (100, 120), (90, 110), (110, 110), (110, 130), (90, 130))
        assert 400 in w.filtered.area_px.values
        w.undo()
        wait()
        np.testing.assert_array_equal(base > 0, w.analysis.labels > 0)
        edit("add", (25, 20), (45, 20), (45, 40), (25, 40))
        assert len(w.filtered) == 9
        edit("exclude", (300, 120))
        assert len(w.filtered) == 8 and editor.dirty
        w.next.click()
        assert not editor.current
        w.preview()
        wait()
        assert len(w.filtered) == 8
        w.back.click()
        w.preview()
        wait()
        assert len(editor.current) == 4
        editor.tools["redraw"].click()
        w.click_view(100, 120)
        w.click_view(80, 100)
        w.cancel_line()
        assert not editor.pending and w.export_btn.isEnabled()
        w.export()
        wait()
        assert not editor.dirty
        out = w.last_result / "data"
        result = read_result_csv(out / "a.csv")
        np.testing.assert_allclose(result.area_px, w.filtered.area_px)
        with np.load(out / "a.npz") as f:
            np.testing.assert_array_equal(f["labels"], w.analysis.labels)
            np.testing.assert_array_equal(f["keep_ids"], result.mask_index + 1)
        meta = (out / "a.csv").read_text(encoding="utf-8-sig")
        actions = json.loads(meta.split("# particle_edits_xy: ")[1].splitlines()[0])
        assert [a["kind"] for a in actions] == ["split", "merge", "add", "exclude"]
        assert digest(base) in meta and digest(w.analysis.labels) in meta
        assert "particle_edits_xy" not in (out / "b.csv").read_text(encoding="utf-8-sig")
        editor.reset_btn.click()
        assert w.ws.isEnabled() and not editor.history
    finally:
        w.close()
