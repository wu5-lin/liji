"""Exercise maintainer release checks without using the network or Git credentials."""
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import publish_desktop as publish
sys.path.pop(0)


@pytest.mark.parametrize("problem", ["", "commit", "user", "hash", "uploader", "draft"])
def test_maintainer_publish(tmp_path, monkeypatch, problem):
    monkeypatch.setattr(publish, "ROOT", tmp_path)
    names = [f"Liji-{publish.TAG}-{suffix}" for suffix in publish.ASSETS]
    files = {name: name.encode() for name in names}
    manifest = "".join(f"{hashlib.sha256(files[name]).hexdigest()}  {name}\n" for name in names)
    files["SHA256SUMS.txt"] = manifest.encode()
    drafts, changes = [], []

    def fake(*args):
        if args[:2] == ("git", "rev-parse"):
            return "abc"
        if args[0] == "git":
            return ""
        if args[:2] == ("gh", "repo"):
            return "maintainer/project"
        if args[:2] == ("gh", "api"):
            if args[2] == "user":
                return "maintainer"
            if "actions/runs" in args[2]:
                return json.dumps(dict(path=".github/workflows/desktop.yml", head_branch="main",
                                       head_sha="wrong" if problem == "commit" else "abc",
                                       actor={"login": "other" if problem == "user" else "maintainer"},
                                       conclusion="success"))
            return json.dumps(drafts)
        if args[:3] == ("gh", "run", "download"):
            group = args[args.index("--name")+1]
            folder = Path(args[-1])
            for name, content in files.items():
                if group == "release-checks" and name == "SHA256SUMS.txt":
                    (folder / name).write_bytes(content)
                elif name.startswith(group.replace("Liji-", f"Liji-{publish.TAG}-")):
                    (folder / name).write_bytes(b"damaged" if problem == "hash" else content)
            return ""
        assert args[:2] == ("gh", "release")
        changes.append(args[2])
        if args[2] == "create":
            drafts.append(dict(tag_name=publish.TAG, draft=True, target_commitish="abc",
                               author={"login": "bot" if problem == "draft" else "maintainer"},
                               body=publish.notes(), assets=[]))
        if args[2] == "upload":
            for path in map(Path, args[4:-2]):
                drafts[0]["assets"].append(dict(name=path.name, digest="sha256:" + publish.sha(path),
                                                uploader={"login": "bot" if problem == "uploader" else "maintainer"}))
        return ""

    monkeypatch.setattr(publish, "run", fake)
    if problem:
        with pytest.raises((ValueError, RuntimeError)):
            publish.main(123, True)
        assert "edit" not in changes
        if problem in ("commit", "user", "hash"):
            assert not changes
    else:
        publish.main(123, False)
        assert not changes
        publish.main(123, True)
        assert changes == ["create", "upload", "edit"]
        assert len(drafts[0]["assets"]) == 7
