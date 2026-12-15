"""Exercise the real packaged GUI and numerical pipeline without a display or user files."""
import json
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
            window.load(path)
            wait()
            window.scale.setText("0.1")
            window.preview_btn.click()
            wait()
            assert len(window.filtered) == 4
            window.click_view(60, 60)
            assert len(window.filtered) == 3
            window.export_btn.click()
            wait()
            out = window.last_result
            csv = out / "data" / (path.stem + ".csv")
            assert len(read_result_csv(csv)) == 3
            assert f"# liji_version: {__version__}" in csv.read_text(encoding="utf-8-sig")
            assert (out / "summary_stats.csv").is_file()
            assert (out / "combined_figure.pdf").is_file()
            assert (out / "combined_sem_figure.tiff").is_file()
            result.update(ok=True, commit=get_git_commit())
    except Exception:
        result.update(error=traceback.format_exc(), details=window.errors)
    with report.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    return 0 if result["ok"] else 1
