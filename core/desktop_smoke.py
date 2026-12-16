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
                with Image.open(check) as opened:
                    opened.load()
                    assert opened.size == image.size
            window.load(path)
            wait()
            window.geometry_btn.click()
            window.click_view(60, 60)
            window.click_view(140, 60)
            assert window.measure.current[0].reading() == (80, "px")
            window.scale.setText("0.1")
            window.measure_export.click()
            wait()
            with (window.last_result / "measurements.csv").open(encoding="utf-8-sig") as f:
                row = next(csv.DictReader(f))
                assert row["unit"] == "µm" and float(row["value"]) == 8
            window.grains_btn.click()
            window.preview_btn.click()
            wait()
            assert len(window.filtered) == 4
            window.click_view(60, 60)
            assert len(window.filtered) == 3
            window.export_btn.click()
            wait()
            out = window.last_result
            table = out / "data" / (path.stem + ".csv")
            assert len(read_result_csv(table)) == 3
            assert f"# liji_version: {__version__}" in table.read_text(encoding="utf-8-sig")
            assert (out / "summary_stats.csv").is_file()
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
            result.update(ok=True, commit=get_git_commit())
    except Exception:
        result.update(error=traceback.format_exc(), details=window.errors)
    with report.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    return 0 if result["ok"] else 1
