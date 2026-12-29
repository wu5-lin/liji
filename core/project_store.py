"""Portable, data-only project files. Never load executable objects or use stored output paths."""
from dataclasses import asdict
import hashlib
import json
from math import isfinite
import os
from pathlib import Path, PureWindowsPath
from tempfile import NamedTemporaryFile

from liji_version import __version__
from batch_plan import groups_for
from measurements import Measurement
from quality import Reference, relative

MAX_BYTES = 32 * 1024**2
FORMAT = "liji/1"
INVALID = "项目文件无效 / Invalid project file"


def require(condition):
    if not condition:
        raise ValueError(INVALID)


def number(value, low=0, high=float("inf"), *, integer=False):
    require(type(value) in ((int,) if integer else (int, float))
            and isfinite(value) and low <= value <= high)
    return value


def manifest(data):
    """Fingerprint the actual measurement pixels, including native depth and crop."""
    data.validate()
    result = []
    for index, (_, rgb, path, panel) in enumerate(data.entries):
        pixels = data.native_gray.get(index, rgb)
        digest = hashlib.sha256(pixels if pixels.flags.c_contiguous else pixels.tobytes())
        result.append(dict(file=path.name, panel=panel, shape=list(pixels.shape),
                           dtype=str(pixels.dtype), bounds=list(map(int, data.bounds.get(index, ()))),
                           bar=list(map(float, data.bars[index][0])) if data.bars else None,
                           sha256=digest.hexdigest()))
    return result


def document(source, data):
    require(source.name and source.name == source.name.strip())
    return dict(format=FORMAT, version=__version__, source=source.name, folder=source.is_dir(),
                panel_um=data.bars[0][0][0] if data.bars else None, images=manifest(data))


def read(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    require(len(raw) <= MAX_BYTES)
    doc = json.loads(raw.decode("utf8"))
    require(isinstance(doc, dict) and doc.get("format") == FORMAT and isinstance(doc.get("saved"), dict))
    name = doc["source"]
    require(isinstance(name, str) and name not in ("", ".", "..") and name == name.strip()
            and not any(c in name for c in "/\\:\0") and not PureWindowsPath(name).is_reserved()
            and type(doc["folder"]) is bool)
    if doc["panel_um"] is not None:
        require(not doc["folder"] and number(doc["panel_um"]) > 0)
    return doc, hashlib.sha256(raw).digest()


def revision(document, state, *, draft):
    """Build a new revision without changing the in-memory baseline on write failure."""
    validate_scale(state)
    result = dict(document, version=__version__)
    result.pop("draft", None)
    if draft:
        if state != document["saved"]:
            result["draft"] = state
    else:
        if "saved" in document and state != document["saved"]:
            result["previous"] = document["saved"]
        result["saved"] = state
    return result


def unchanged(path, token):
    try:
        with path.open("rb") as stream:
            return (os.fstat(stream.fileno()).st_size <= MAX_BYTES
                    and hashlib.file_digest(stream, "sha256").digest() == token)
    except FileNotFoundError:
        return False


def write(path, doc, token=None):
    require(path.suffix.lower() == ".liji")
    raw = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    require(len(raw) <= MAX_BYTES)
    return atomic_write(path, raw, token)


def atomic_write(path, raw, token=None):
    f = NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp")
    tmp = Path(f.name)
    try:
        with f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        if token is not None and not unchanged(path, token):
            raise ValueError("磁盘上的项目已改变，请另存为 / Project changed on disk. Save as a new file.")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return hashlib.sha256(raw).digest()


def record(item):
    obj = dict(kind=item.kind, points=item.points)
    if item.kind == "width":
        n = len(item.sections)
        obj.update(count=n, spacing=int(item.sections[-1].offset / (n // 2)) if n > 1 else 1)
    if isinstance(item, Reference):
        obj["expected_um"] = item.expected_um
    return obj


def snapshot(h):
    p, m, r = h.project, h.measure, h.roi
    images = {}
    for i in set(m.records) | set(r.history) | set(h.editor.history) | set(p.calibration):
        signature, edits = h.editor.history.get(i, ("", ()))
        if m.records.get(i) or r.history.get(i) or edits or i in p.calibration:
            images[str(i)] = dict(measures=[record(x) for x in m.records.get(i, ())],
                                  roi=r.history.get(i, ()), digest=signature,
                                  edits=[asdict(x) for x in edits], calibration=p.calibration.get(i))
    state = dict(index=h.index, mode="roi" if h.roi_btn.isChecked() else
                 "geometry" if h.geometry_btn.isChecked() else "grains",
                 scale="" if h.data.bars else h.scale.text().strip(), images=images,
                 min_d=h.min_d.value(), max_d=h.max_d.value(), offset=h.offset.value(),
                 ws=h.ws.isChecked(), invert=h.invert.isChecked(), adaptive=h.adaptive.isChecked(),
                 border=h.border.isChecked(), sensitivity=p.sensitivity, lines=m.lines.currentIndex(),
                 spacing=m.spacing.value(), auto=r.auto.isChecked(), dark=r.dark.isChecked(),
                 panel_mask=r.panel_mask.isChecked(), level=None if r.auto.isChecked() else r.level.value(),
                 measure_tool=m.kind, roi_tool=r.tool, particle_tool=h.editor.kind)
    if p.groups:
        state["groups"] = list(p.groups)
    if r.other_level is not None and 0 < len(h.data.native_gray) < len(h.data.entries):
        state["other_level"] = r.other_level
    # Detach mutable undo stacks and normalize tuples to their on-disk JSON representation.
    return json.loads(json.dumps(state, allow_nan=False))


def validate_scale(state):
    from particle_analysis_cv import parse_scaling
    require(type(state["scale"]) is str and len(state["scale"]) <= 256)
    return parse_scaling(state["scale"]) if state["scale"] else None


def restore(data, doc, key):
    from particle_edits import Edit
    from width_profile import measure_width
    if manifest(data) != doc["images"]:
        raise ValueError("原图或子图已改变，未载入项目 / Source images or panels changed. Project not loaded.")
    state = doc[key]
    groups_for(state.get("groups", ()), len(data.entries))
    last = len(data.entries) - 1
    active = number(state["index"], 0, last, integer=True)
    require(state["mode"] in ("grains", "geometry", "roi") and
            state["measure_tool"] in ("length", "angle", "width", "area") and
            state["roi_tool"] in ("rect", "poly", "exclude") and
            state["particle_tool"] in ("exclude", "merge", "split", "redraw", "add"))
    scale = validate_scale(state)
    for name in ("ws", "invert", "adaptive", "border", "sensitivity", "auto", "dark", "panel_mask"):
        require(type(state[name]) is bool)
    number(state["min_d"], 0, 1e6)
    number(state["max_d"], 0, 1e6)
    number(state["offset"], -255, 255, integer=True)
    number(state["lines"], 0, 4, integer=True)
    number(state["spacing"], 1, 999, integer=True)
    if not state["auto"]:
        native = active in data.native_gray
        if not native and "other_level" not in state and number(state["level"], 0, 65535, integer=True) > 255:
            # Older builds could leave a 16-bit value on an 8-bit image in another tab.
            # Preserve that value and require a fresh threshold for the active image.
            require(state["mode"] != "roi" and data.native_gray)
            state = dict(state, auto=True, other_level=state["level"], level=None)
        else:
            number(state["level"], 0, 65535 if native else 255, integer=True)
    if "other_level" in state:
        number(state["other_level"], 0, 255 if active in data.native_gray else 65535, integer=True)

    records, regions, history, calibration = {}, {}, {}, {}
    for name, image in state["images"].items():
        i = number(int(name), 0, last, integer=True)
        require(str(i) == name)
        height, width = data.entries[i][1].shape[:2]
        factor = data.scale_for(i, scale)

        def points(seq):
            require(len(seq) <= 4096)
            return tuple((number(x, 0, width), number(y, 0, height)) for x, y in seq)

        def polygon(seq):
            return Measurement.make("area", points(seq)).points

        if image["calibration"] is not None:
            pct, k = image["calibration"]
            require(relative(number(pct), number(k)) is not None)
            calibration[i] = (pct, k)
        for obj in image["measures"]:
            pts = points(obj["points"])
            if obj["kind"] == "width":
                require(len(pts) == 2)
                item = measure_width(data.gray_for(i), *pts, count=number(obj["count"], 1, 9, integer=True),
                                     spacing=number(obj["spacing"], 1, 999, integer=True))
            else:
                item = Measurement.make(obj["kind"], pts)
            if "expected_um" in obj:
                item = Reference.check(item, number(obj["expected_um"]))
                item.deviations(factor)
            item.reading(factor)
            records.setdefault(i, []).append(item)
        for outline, exclusions in image["roi"]:
            regions.setdefault(i, []).append((polygon(outline) if outline else (),
                                              tuple(polygon(p) for p in exclusions)))
        if image["edits"]:
            edits = tuple(Edit(e["kind"], number(e["target"], integer=True), points(e["points"]),
                               number(e["other"], integer=True)) for e in image["edits"])
            digest = image["digest"]
            require(isinstance(digest, str) and len(digest) == 64)
            # The segmentation digest is checked by replay on every preview and export.
            for edit in edits:
                size = len(edit.points)
                require({"exclude": size == 1, "merge": size == 2, "split": size == 3,
                         "add": size >= 3, "redraw": size >= 4}.get(edit.kind))
            history[i] = (digest, edits)
    return state, records, regions, history, calibration
