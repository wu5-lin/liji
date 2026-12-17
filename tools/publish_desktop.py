"""Verify a successful desktop.yml run and publish as the signed-in GitHub user."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from release import ASSETS, ROOT, TAG, notes


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, encoding="utf-8").strip()


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked_manifest(path):
    expected = {f"Liji-{TAG}-{suffix}" for suffix in ASSETS}
    rows = [line.split("  ") for line in path.read_text(encoding="utf-8").splitlines()]
    hashes = {name: digest for digest, name in rows}
    if set(hashes) != expected or len(rows) != len(expected):
        raise ValueError("Unexpected files in the release manifest")
    return hashes


def main(run_id, publish):
    repo = run("gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner")
    user = run("gh", "api", "user", "--jq", ".login")
    commit = run("git", "rev-parse", "HEAD")
    job = json.loads(run("gh", "api", f"repos/{repo}/actions/runs/{run_id}"))
    if (job["path"] != ".github/workflows/desktop.yml" or job["head_branch"] != "main"
            or job["head_sha"] != commit or job["conclusion"] != "success"
            or job["actor"]["login"] != user
            or run("git", "status", "--porcelain")):
        raise RuntimeError("Use a clean checkout of the exact successful main build")
    print(repo, user, commit, TAG, flush=True)
    dest = ROOT / "build" / f"release-{TAG}-{run_id}"
    dest.mkdir(parents=True, exist_ok=True)

    def download(name, expected=None):
        if expected and all((dest / n).is_file() and sha(dest / n) == hashes[n] for n in expected):
            return
        with TemporaryDirectory(dir=dest) as temp:
            run("gh", "run", "download", str(run_id), "-R", repo, "--name", name, "--dir", temp)
            for n in expected or ["SHA256SUMS.txt"]:
                path = Path(temp) / n
                if path.is_symlink() or not path.is_file() or (expected and sha(path) != hashes[n]):
                    raise ValueError(f"Invalid download: {n}")
                path.replace(dest / n)
        print("Verified", name, flush=True)

    download("release-checks")
    manifest = dest / "SHA256SUMS.txt"
    hashes = checked_manifest(manifest)
    groups = {}
    for name in hashes:
        platform, arch = name.split("-")[2:4]
        group = "Liji-" + platform + "-" + arch.split(".")[0]
        groups.setdefault(group, []).append(name)
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(download, groups, groups.values()))
    hashes[manifest.name] = sha(manifest)
    body = dest / "release-notes.md"
    body.write_text(notes(), encoding="utf-8", newline="\n")
    if not publish:
        print("Verified files in", dest)
        return

    def release():
        releases = json.loads(run("gh", "api", f"repos/{repo}/releases?per_page=100"))
        return next((r for r in releases if r["tag_name"] == TAG), None)

    current = release()
    if current is None:
        if run("git", "ls-remote", "origin", f"refs/tags/{TAG}"):
            raise RuntimeError("Tag already exists")
        run("gh", "release", "create", TAG, "-R", repo, "--draft", "--target", commit,
            "--title", f"Liji {TAG}", "--notes-file", str(body))
        current = release()
    if not (current and current["draft"] and current["author"]["login"] == user
            and current["target_commitish"] == commit
            and current["body"].replace("\r\n", "\n").strip() == notes().strip()):
        raise RuntimeError("Version exists or draft differs from this build")
    uploaded = {a["name"] for a in current["assets"]}
    missing = [str(dest / name) for name in hashes if name not in uploaded]
    if missing:
        run("gh", "release", "upload", TAG, *missing, "-R", repo)
    draft = release()
    actual = {a["name"]: (a["digest"], a["uploader"]["login"]) for a in draft["assets"]}
    if actual != {name: ("sha256:" + digest, user) for name, digest in hashes.items()}:
        raise RuntimeError("Check the draft assets and their uploader")
    run("gh", "release", "edit", TAG, "-R", repo, "--draft=false", "--latest")
    print(f"https://github.com/{repo}/releases/tag/{TAG}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id", type=int)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    main(args.run_id, args.publish)
