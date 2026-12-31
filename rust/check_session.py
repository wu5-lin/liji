"""Exercise save and restore in separate Windows processes with no shared image paths."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
from batch_plan import ParticlePlan


def verify_python(run, source, length):
    import numpy as np
    import project_store as store
    import particle_analysis_cv as cv
    from particle_edits import digest
    from desktop_jobs import open_data
    from figure_panels import apply_valid_mask, build_valid_mask

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        file = folder / "input.png"
        shutil.copyfile(source, file)
        data = open_data(file, length)
        doc = store.document(file, data)
        groups = [f"P{x[3]}" for x in data.entries]
        counts = []
        checks = []
        for i, ((um, width, row, left, right), _) in enumerate(data.bars):
            gray = data.gray_for(i)
            mask = build_valid_mask(*gray.shape, dict(row=row, left=left, right=right))
            image = apply_valid_mask(gray, mask)
            labels = cv.split_connected(cv.binary_mask(cv.preprocess(image), offset=0, invert=False),
                                        use_watershed=True)
            df, keep = cv.analyze(image, labels, um / width, 0.5, 20, drop_border=True,
                                  gray=image, diameters_only=True)
            counts.append(len(df))
            expected = []
            for offset in (-1, 1):
                changed = cv.split_connected(cv.binary_mask(cv.preprocess(image), offset=offset),
                                             use_watershed=True)
                other, _ = cv.analyze(image, changed, um / width, 0.5, 20, drop_border=True,
                                      gray=image, diameters_only=True)
                expected.extend([len(other), np.median(other["equivalent_diameter_area"])])
            checks.append((labels, np.flatnonzero(keep)+1, expected))
            if not i:
                target = int(np.flatnonzero(keep)[0]) + 1
                y, x = np.argwhere(labels == target)[0].tolist()
                edit = dict(kind="exclude", target=target, other=0, points=[[x, y]])
                counts[0] -= 1
                measure = dict(kind="length", points=[[left, row], [right, row]])
                record = dict(measures=[measure], roi=[[[], []]], calibration=None,
                              edits=[edit], digest=digest(labels))
        doc["saved"] = dict(index=0, mode="grains", scale="", images={"0": record},
                            groups=groups, min_d=0.5, max_d=20, offset=0, ws=True, invert=False,
                            adaptive=False, sensitivity=True, border=True, auto=True, dark=False,
                            panel_mask=True, level=None, lines=2, spacing=4, measure_tool="length",
                            roi_tool="rect", particle_tool="exclude")
        store.restore(data, doc, "saved")
        doc["draft"] = dict(doc["saved"], groups=["draft"]*len(groups))
        doc["previous"] = dict(doc["saved"], groups=["previous"]*len(groups))
        project = folder / "python.liji"
        store.write(project, doc)
        original = project.read_bytes()
        (folder / "legacy.flag").touch()
        (folder / "save.flag").touch()
        before = run(folder)
        assert project.read_bytes() == original
        fields = json.loads((before / "fields.json").read_text())["fields"]
        assert [v["count"] for v in fields] == counts
        assert [v["group"] for v in fields] == groups
        assert len(fields[0]["edits"]) == 1 and all(v["legacy"] for v in fields)
        import csv
        with (before / "measurement_quality.csv").open(encoding="utf8") as f:
            rows = list(csv.DictReader(f))
        assert rows[0]["sensitivity"] == "manual_edits"
        for i, ((labels, ids, expected), row) in enumerate(zip(checks, rows, strict=True)):
            if not i:
                continue
            with np.load(before / f"field-{i+1:03}.npz", allow_pickle=False) as archive:
                np.testing.assert_array_equal(archive["labels"], labels)
                np.testing.assert_array_equal(archive["keep_ids"], ids)
            vals = [float(row[key]) for key in ("n_minus_1", "d50_minus_1_um", "n_plus_1", "d50_plus_1_um")]
            np.testing.assert_allclose(vals, expected, rtol=1e-12, atol=1e-12)
        print("NPZ and Otsu sensitivity parity OK")
        with tempfile.TemporaryDirectory() as restored:
            dest = Path(restored)
            shutil.copyfile(folder / "analysis.lijn", dest / "analysis.lijn")
            (dest / "restore.flag").touch()
            after = run(dest)
            assert {p.name: p.read_bytes() for p in before.iterdir()} == {
                p.name: p.read_bytes() for p in after.iterdir()}
        for revision in ("draft", "previous"):
            with tempfile.TemporaryDirectory() as tmp_revision:
                dest = Path(tmp_revision)
                shutil.copyfile(file, dest / "input.png")
                shutil.copyfile(project, dest / "python.liji")
                (dest / "legacy.flag").touch()
                (dest / (revision + ".flag")).touch()
                snapshot = json.loads((run(dest) / "fields.json").read_text())["fields"]
                assert [v["group"] for v in snapshot] == [revision] * len(groups)
                assert [v["count"] for v in snapshot] == counts
        print("Python saved/draft/previous, edited field, groups and second restore OK", counts)


def verify(exe, source, length):
    if not __debug__ or source.suffix.lower() != ".png":
        raise ValueError("Use a local multi-panel PNG with assertions enabled")
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0

    def run(folder):
        subprocess.run([exe, "--ui-test", folder], startupinfo=startup, check=True, timeout=120)
        return folder / "Liji-comparison-001"

    verify_python(run, source, length)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        restore = folder / "recovered"
        restore.mkdir()
        # The first source and its working directory disappear before reopening.
        with tempfile.TemporaryDirectory() as original:
            work = Path(original)
            shutil.copyfile(source, work / "fixture.png")
            (work / "calibration.txt").write_text(str(length))
            for name in ("compare.flag", "save.flag"):
                (work / name).touch()
            plan = ParticlePlan(0.275, 14.125, -8, False, True, True, False, False)
            plan.save(work / "input.lijit")
            before = run(work)
            assert ParticlePlan.read(work / "parameters.lijit") == plan
            assert json.loads((work / "input.lijit").read_text())["parameters"] == json.loads(
                (work / "parameters.lijit").read_text())["parameters"]
            shutil.copyfile(work / "analysis.lijn", restore / "analysis.lijn")
            shutil.copytree(before, folder / "reference")
        (restore / "restore.flag").touch()
        after = run(restore)
        files = {p.name: p.read_bytes() for p in after.iterdir()}
        assert files == {p.name: p.read_bytes() for p in (folder / "reference").iterdir()}
        fields = json.loads(files["fields.json"])["fields"]
        assert len(fields) > 1
        print("Template interchange OK. Restored", len(fields), "fields,",
              sum(f["count"] for f in fields), "particles and", len(files), "identical files.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("um", type=float)
    args = parser.parse_args()
    verify(args.exe, args.source, args.um)
