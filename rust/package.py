"""Build the Liji Next package on Windows, Linux and macOS."""
import plistlib
import tarfile
import tempfile
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = ROOT / "dist/liji-next"
TARGET = ROOT / "build/liji-next/target"


def notices(packages):
    for pkg in sorted(packages, key=lambda p: p["name"]):
        if not pkg["source"]:
            continue
        yield f'{pkg["name"]} {pkg["version"]}   {pkg["license"]}   {pkg["repository"]}'
        directory = Path(pkg["manifest_path"]).parent
        paths = sorted(p for p in directory.iterdir() if p.is_file() and
                       p.name.upper().startswith(("LICENSE", "COPYING", "NOTICE")))
        if pkg["name"] == "epaint_default_fonts":
            paths.extend(sorted((directory / "fonts").glob("*.txt")))
        for p in paths:
            yield p.read_text(encoding="utf8")


def unix(meta, host, version, dest):
    mac = sys.platform == "darwin"
    arch = {"x86_64": "x64", "aarch64": "arm64"}[host.split("-")[0]]
    platform = "macOS" if mac else "Linux"
    prefix = f"Liji-Next-v{version}-{platform}-{arch}"
    dest.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp) / ("Liji Next.app" if mac else "Liji-Next")
        binaries = app / "Contents/MacOS" if mac else app
        assets = app / "Contents/Resources" if mac else app
        binaries.mkdir(parents=True)
        assets.mkdir(parents=True, exist_ok=True)
        exe = binaries / "liji-next"
        shutil.copy2(Path(meta["target_directory"]) / "release/liji-next", exe)
        shutil.copyfile(HERE / "README.md", assets / "README.md")
        shutil.copyfile(ROOT / "LICENSE", assets / "LICENSE")
        (assets / "THIRD-PARTY.txt").write_text("\n\n".join(notices(meta["packages"])), encoding="utf8")
        if mac:
            (app / "Contents/Info.plist").write_bytes(plistlib.dumps(dict(
                CFBundleExecutable="liji-next", CFBundleIdentifier="io.github.wu5-lin.liji-next",
                CFBundleName="Liji Next", CFBundlePackageType="APPL",
                CFBundleShortVersionString=version.split("-")[0],
                CFBundleVersion=version.replace("-rc.", "fc"),
                NSHighResolutionCapable=True)))
            subprocess.run(["codesign", "--force", "--sign", "-", app], check=True)
            subprocess.run(["codesign", "--verify", "--strict", app], check=True)
            archive = dest / (prefix + ".zip")
            subprocess.run(["ditto", "-c", "-k", "--keepParent", app, archive], check=True)
        else:
            archive = dest / (prefix + ".tar.gz")
            with tarfile.open(archive, "w:gz") as tar:
                tar.add(app, arcname=app.name)
        job = Path(tmp) / "task.json"
        job.write_text(json.dumps(dict(images=[], repeat=1, loops=1)))
        subprocess.run([exe, "--bench", tmp], check=True, timeout=30)
    (dest / "SHA256SUMS.txt").write_text(f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n")


def package(makensis):
    os.environ.setdefault("CARGO_TARGET_DIR", str(TARGET))
    os.chdir(HERE)
    host = subprocess.check_output(["rustc", "-vV"], text=True).split("host: ")[1].splitlines()[0]
    if sys.platform == "win32" and not host.startswith("x86_64-pc-windows-"):
        raise RuntimeError("Windows x64 only")
    for verb in ("test", "build"):
        subprocess.run(["cargo", verb, "--locked", "--release"], check=True)
    meta = json.loads(subprocess.check_output(["cargo", "metadata", "--locked", "--format-version", "1",
                                               "--filter-platform", host]))
    version = next(p["version"] for p in meta["packages"] if p["name"] == "liji-ui")
    dest = BASE / f"v{version}"
    if sys.platform in ("linux", "darwin"):
        return unix(meta, host, version, dest)
    stage = dest / "Liji-Next"
    stage.mkdir(parents=True, exist_ok=True)
    items = ["Liji-Next.exe", "README.md", "LICENSE", "THIRD-PARTY.txt"]
    shutil.copyfile(Path(meta["target_directory"]) / "release/liji-next.exe", stage / items[0])
    shutil.copyfile(HERE / items[1], stage / items[1])
    shutil.copyfile(ROOT / items[2], stage / items[2])
    (stage / items[3]).write_text("\n\n".join(notices(meta["packages"])), encoding="utf8")
    prefix = f"Liji-Next-v{version}-Windows-x64"
    portable = dest / (prefix + "-portable.zip")
    setup = dest / (prefix + "-Setup.exe")
    with zipfile.ZipFile(portable, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in items:
            z.write(stage / name, f"{stage.name}/{name}")
    subprocess.run([makensis, "/V2", f"/DDEST={dest}", f"/DVERSION={version}", "installer.nsi"], check=True)
    (dest / "SHA256SUMS.txt").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(dest).as_posix()}\n"
        for p in (setup, portable, stage / items[0])), encoding="ascii")


if __name__ == "__main__":
    package(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else "makensis.exe")
