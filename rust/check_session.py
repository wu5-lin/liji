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


def verify(exe, source, length):
    if not __debug__ or source.suffix.lower() != ".png":
        raise ValueError("Use a local multi-panel PNG with assertions enabled")
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0

    def run(folder):
        subprocess.run([exe, "--ui-test", folder], startupinfo=startup, check=True, timeout=120)
        return folder / "Liji-comparison-001"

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
