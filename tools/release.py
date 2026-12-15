"""Validate release metadata and generate a manifest for the tested native archives."""
import hashlib
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
from liji_version import __version__

TAG = "v" + __version__
ASSETS = (
    "Windows-x64-Setup.exe", "Windows-x64-portable.zip", "macOS-arm64.zip",
    "macOS-x64.zip", "Linux-x64.tar.gz", "Linux-arm64.tar.gz",
)


def notes():
    if not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", __version__):
        raise ValueError("Use a numeric major.minor.patch version")
    log = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    section = log.split("\n## ", 2)[1].strip()
    header, body = section.split("\n", 1)
    if not header.startswith(TAG + " ") or not body.strip():
        raise ValueError("The newest changelog entry must match " + TAG)
    return body.strip() + "\n"


def verify_packages(folder):
    expected = {f"Liji-{TAG}-{suffix}" for suffix in ASSETS}
    actual = {p.name for p in folder.iterdir()}
    if actual != expected:
        raise ValueError(f"Release file mismatch: {sorted(actual ^ expected)}")
    lines = []
    for name in sorted(expected):
        with (folder / name).open("rb") as stream:
            lines.append(hashlib.file_digest(stream, "sha256").hexdigest() + "  " + name)
    (folder / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    if os.environ.get("GITHUB_REF_TYPE") == "tag" and os.environ.get("GITHUB_REF_NAME") != TAG:
        raise SystemExit("The Git tag must match " + TAG)
    body = notes()
    if len(sys.argv) > 1:
        verify_packages(Path(sys.argv[1]))
        Path("release-notes.md").write_text(body, encoding="utf-8")
    print(TAG)
