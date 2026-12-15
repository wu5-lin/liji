"""Build and verify one native distribution. Run from a clean build environment."""
import argparse
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "core"
WORK = ROOT / "build"
DIST = ROOT / "dist"
STAGING = WORK / "resources"
sys.path.insert(0, str(CORE))

from liji_version import __version__

OS = {"win32": "Windows", "darwin": "macOS", "linux": "Linux"}[sys.platform]
ARCH = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64", "arm64": "arm64"}[platform.machine().lower()]
NAME = f"Liji-v{__version__}-{OS}-{ARCH}"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def build_info():
    commit = git("rev-parse", "--short=12", "HEAD")
    dirty = "dirty" if git("status", "--porcelain") else "clean"
    if os.environ.get("GITHUB_ACTIONS") and dirty != "clean":
        raise RuntimeError("Release builds require a clean source checkout")
    return {"version": __version__, "commit": commit, "dirty": dirty}


def resources(info):
    from PIL import Image
    from desktop_widgets import mark
    STAGING.mkdir(parents=True, exist_ok=True)
    (STAGING / "build-info.json").write_text(json.dumps(info), encoding="utf-8")
    mark(1024).save(str(WORK / "Liji.png"))
    with Image.open(WORK / "Liji.png") as image:
        image.save(WORK / "Liji.ico", sizes=[(n, n) for n in (16, 32, 48, 64, 128, 256)])
        if OS == "macOS":
            image.save(WORK / "Liji.icns")
    shutil.copyfile(ROOT / "LICENSE", STAGING / "LICENSE.txt")
    shutil.copyfile(ROOT / "tools" / "THIRD_PARTY.md", STAGING / "THIRD_PARTY.md")
    licenses = STAGING / "licenses"
    shutil.copytree(ROOT / "tools" / "licenses", licenses, dirs_exist_ok=True)
    # Include upstream notices shipped by the exact wheels used in this build.
    versions = []
    for dist in metadata.distributions():
        name = dist.name
        if name.lower() in {"pip", "pytest", "pyinstaller", "pyinstaller-hooks-contrib"}:
            continue
        versions.append(f"{name}=={dist.version}")
        for file in dist.files or ():
            if not file.name.lower().startswith(("license", "copying", "notice", "copyright")):
                continue
            if file.suffix.lower() not in {"", ".txt", ".rst", ".md"} or ".." in file.parts:
                continue
            src = dist.locate_file(file)
            if src.is_file():
                dst = licenses / name / file
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
    (licenses / "versions.txt").write_text("\n".join(sorted(versions)) + "\n", encoding="utf-8")
    for path in (Path(sys.base_prefix) / "LICENSE.txt",
                 Path(sys.base_prefix) / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "LICENSE.txt"):
        if path.is_file():
            shutil.copyfile(path, licenses / "Python.txt")
            break


def freeze():
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
                    "--log-level", "WARN", "--distpath", str(DIST), "--workpath", str(WORK),
                    str(ROOT / "tools" / "Liji.spec")], cwd=ROOT, check=True)


def smoke_test(info):
    exe = {"Windows": DIST / "Liji/Liji.exe", "macOS": DIST / "Liji.app/Contents/MacOS/Liji",
           "Linux": DIST / "Liji/Liji"}[OS]
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "result.json"
        proc = subprocess.run([str(exe), "--self-test", str(report)], cwd=tmp, timeout=240,
                              env={**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1"})
        if not report.is_file():
            if OS == "macOS" and os.environ.get("GITHUB_ACTIONS"):
                import time
                time.sleep(5)
                reports = Path.home() / "Library/Logs/DiagnosticReports"
                for path in sorted(reports.glob("Liji*.ips"))[-1:]:
                    crash = json.loads(path.read_text().split("\n", 1)[1])
                    images = crash.get("usedImages", [])
                    print("Crash", crash.get("exception"), flush=True)
                    for thread in crash.get("threads", []):
                        if thread.get("triggered"):
                            for frame in thread["frames"][:15]:
                                print(images[frame["imageIndex"]].get("name"), frame.get("symbol"))
            raise RuntimeError(f"No smoke-test report, exit code {proc.returncode}")
        result = json.loads(report.read_text(encoding="utf-8"))
        print(result, flush=True)
        if (proc.returncode or not result["ok"] or result["version"] != __version__
                or result["commit"] != info["commit"]):
            raise RuntimeError("Packaged desktop verification failed")


def archive():
    dest = DIST / "packages"
    dest.mkdir(exist_ok=True)
    if OS == "macOS":
        subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent",
                        str(DIST / "Liji.app"), str(dest / (NAME + ".zip"))], check=True)
    else:
        fmt = "zip" if OS == "Windows" else "gztar"
        shutil.make_archive(str(dest / (NAME + ("-portable" if OS == "Windows" else ""))),
                            fmt, DIST, "Liji")
    if OS == "Windows" and os.environ.get("GITHUB_ACTIONS"):
        compiler = Path(os.environ["ProgramFiles(x86)"]) / "NSIS" / "makensis.exe"
        subprocess.run([str(compiler), "/V2", f"/DROOT={ROOT}", f"/DVERSION={__version__}",
                        f"/DNAME={NAME}", str(ROOT / "tools" / "installer.nsi")], check=True)
    for path in sorted(dest.iterdir()):
        with path.open("rb") as stream:
            print(hashlib.file_digest(stream, "sha256").hexdigest(), path.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--skip-archive", action="store_true")
    args = parser.parse_args()
    info = build_info()
    if not args.check_only:
        resources(info)
        freeze()
    smoke_test(info)
    if not args.skip_archive:
        archive()
