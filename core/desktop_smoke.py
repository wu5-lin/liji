"""Exercise the real packaged GUI and numerical pipeline without a display or user files."""
import json
import csv
from pathlib import Path
import tempfile
import time
import traceback

from liji_version import __version__


def run(app, window, report):
    result = {"version": __version__, "ok": False}

    def wait():
        deadline = time.monotonic() + 120
        while window.worker is not None:
            app.processEvents()
            if time.monotonic() > deadline:
                raise TimeoutError("Desktop worker timed out")
            time.sleep(0.02)
        if window.errors:
            raise RuntimeError(window.errors[-1])

    try:
        from PIL import Image, ImageDraw
        from desktop_jobs import open_data
        from provenance import read_result_csv, get_git_commit
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            path = folder / "图像 sample.png"
            image = Image.new("L", (320, 240), 65)
            for x, y in [(60, 60), (140, 60), (240, 110), (90, 160)]:
                ImageDraw.Draw(image).ellipse((x - 12, y - 12, x + 12, y + 12), fill=205)
            image.save(path)
            for suffix in (".bmp", ".tif", ".jpg"):
                check = folder / ("format" + suffix)
                image.save(check)
                assert open_data(check).gray_for(0).shape == (240, 320)
            window.load(path)
            wait()
            window.geometry_btn.click()
            window.click_view(60, 60)
            window.click_view(140, 60)
            assert window.measure.current[0].reading() == (80, "px")
            window.measure.tools["width"].click()
            window.measure.lines.setCurrentIndex(0)
            window.click_view(30.5, 60.5)
            window.click_view(90.5, 60.5)
            assert window.measure.current[1].raw == 25
            assert not window.grab().isNull()
            window.scale.setText("0.1")
            from desktop_quality import apply_quality
            apply_quality(window, 2, 2, 8, True)
            window.measure_export.click()
            wait()
            with (window.last_result / "measurements.csv").open(encoding="utf-8-sig") as f:
                row, width = csv.DictReader(f)
                assert row["unit"] == "µm" and float(row["value"]) == 8
                assert float(row["signed_error_um"]) == 0 and float(row["cal_u_in_unit"]) == .08
                assert width["kind"] == "width" and float(width["value"]) == 2.5
            with (window.last_result / "width_profiles.csv").open(encoding="utf-8-sig") as f:
                line = next(csv.DictReader(f))
                assert json.loads(line["edges_xy_px"]) == [[48, 60.5], [73, 60.5]]
            window.grains_btn.click()
            window.preview_btn.click()
            wait()
            assert len(window.filtered) == 4
            import numpy as np
            mask = window.analysis.labels > 0
            window.editor.tools["split"].click()
            window.click_view(140, 60)
            window.click_view(140, 30)
            window.click_view(140, 90)
            wait()
            assert len(window.filtered) == 5 and np.array_equal(window.analysis.labels > 0, mask)
            window.editor.tools["merge"].click()
            window.click_view(135, 60)
            window.click_view(145, 60)
            wait()
            assert len(window.filtered) == 4 and np.array_equal(window.analysis.labels > 0, mask)
            window.editor.tools["redraw"].click()
            for point in ((140, 60), (130, 50), (150, 50), (150, 70), (130, 70)):
                window.click_view(*point)
            window.editor.finish_btn.click()
            wait()
            assert 400 in window.filtered.area_px.values
            window.editor.tools["exclude"].click()
            window.click_view(60, 60)
            assert len(window.filtered) == 3
            window.export_btn.click()
            wait()
            out = window.last_result
            table = out / "data" / (path.stem + ".csv")
            assert len(read_result_csv(table)) == 3
            with np.load(table.with_suffix(".npz")) as archive:
                assert np.array_equal(archive["labels"], window.analysis.labels)
                assert np.array_equal(archive["keep_ids"], window.filtered.mask_index.values + 1)
            assert f"# liji_version: {__version__}" in table.read_text(encoding="utf-8-sig")
            assert (out / "summary_stats.csv").is_file()
            with (out / "measurement_quality.csv").open(encoding="utf-8-sig") as f:
                assert next(csv.DictReader(f))["sensitivity"] == "manual_edits"
            assert (out / "combined_figure.pdf").is_file()
            assert (out / "combined_sem_figure.tiff").is_file()
            window.roi_btn.click()
            window.click_view(30, 30)
            window.click_view(90, 90)
            window.roi_preview.click()
            wait()
            roi = window.roi.result
            assert roi.valid_px == 3600 and len(roi.diameters) == 1
            assert roi.target_px == image.crop((30, 30, 90, 90)).histogram()[205]
            window.roi_export.click()
            wait()
            with (window.last_result / "roi.csv").open(encoding="utf-8-sig") as f:
                record = next(csv.DictReader(f))
                assert int(record["target_px"]) == roi.target_px
            with Image.open(window.last_result / "target.png") as mask:
                assert mask.histogram()[255] == roi.target_px
            project = folder / "experiment.liji"
            assert window.project.save(project)
            window.load(project)
            wait()
            assert window.roi.current[0] == roi.region.points
            assert window.measure.current[1].raw == 25
            assert window.measure.current[0].deviations(.1) == (0, 0)
            assert window.project.calibration[0] == (2, 2)
            window.grains_btn.click()
            window.preview_btn.click()
            wait()
            assert len(window.filtered) == 3
            mixed = folder / "mixed"
            mixed.mkdir()
            image.save(mixed / "a.png")
            Image.fromarray(np.arange(65536, dtype=np.uint16).reshape(256, 256)).save(mixed / "b.tif")
            window.load(mixed)
            wait()
            window.roi_btn.click()
            window.roi.auto.setChecked(False)
            window.roi.level.setValue(89)
            window.files.setCurrentIndex(1)
            window.roi.auto.setChecked(False)
            window.roi.level.setValue(30001)
            window.geometry_btn.click()
            window.files.setCurrentIndex(0)
            assert window.roi.level.value() == 89
            mixed_project = folder / "mixed.liji"
            assert window.project.save(mixed_project)
            window.load(mixed_project)
            wait()
            window.files.setCurrentIndex(1)
            assert window.roi.level.value() == 30001
            from desktop_batch import capture, apply_plan, GroupDialog, ParticlePlan
            template = folder / "settings.lijit"
            capture(window).save(template)
            window.offset.setValue(14)
            apply_plan(window, ParticlePlan.read(template))
            assert window.offset.value() == 0
            batch = folder / "batch"
            batch.mkdir()
            image.save(batch / "first.png")
            image.save(batch / "second.png")
            window.load(batch)
            wait()
            window.grains_btn.click()
            window.scale.setText("0.1")
            dialog = GroupDialog(window)
            for i, name in enumerate(("A", "B")):
                dialog.grid.selectRow(i)
                dialog.name.setText(name)
                dialog.assign()
            dialog.commit(False)
            assert window.project.groups == ("A", "B")
            window.export()
            wait()
            with (window.last_result / "sample_comparison.csv").open(encoding="utf-8-sig") as f:
                assert [r["particles"] for r in csv.DictReader(f)] == ["4", "4"]
            assert (window.last_result / "sample_comparison.png").is_file()
            assert (window.last_result / "sample_comparison.pdf").is_file()
            result.update(ok=True, project_restored=True, mixed_depth=True, grouped_export=True,
                          commit=get_git_commit())
    except Exception:
        result.update(error=traceback.format_exc(), details=window.errors)
    with report.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    return 0 if result["ok"] else 1
