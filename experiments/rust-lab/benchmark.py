"""Local Windows benchmark. No images, coordinates or masks leave the temporary directory."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core"))


def reference(folder):
    import numpy as np
    import cv2
    from PIL import Image
    if (folder / "kernel.py").exists():
        sys.path.insert(0, str(folder))
        from kernel import Region, analyze
    else:
        from desktop_jobs import open_data
        from roi_analysis import Region, analyze
    from measurements import Measurement
    from width_profile import measure_width

    task = json.loads((folder / "task.json").read_text("utf8"))
    rows = []
    for i, case in enumerate(task["images"]):
        data = None
        if (folder / "kernel.py").exists():
            with Image.open(folder / case["file"]) as im:
                if im.mode == "I;16":
                    gray = np.array(im)
                    display = cv2.normalize(gray, None, 0, 255, cv2.NORM_MINMAX, cv2.CV_8U)
                    rgb = cv2.cvtColor(display, cv2.COLOR_GRAY2RGB)
                else:
                    rgb = np.array(im.convert("RGB"))
                    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        else:
            data = open_data(folder / case["file"])
            gray = data.gray_for(0)
            rgb = data.entries[0][1]
        annotation = None
        if case["annotation"]:
            annotation = np.fromfile(folder / case["annotation"], dtype=bool).reshape(gray.shape)
        params = case["region"].copy()
        scale = params.pop("scale")
        region = Region(**params, mask_panel=annotation is not None)

        def roi():
            try:
                return analyze(gray, region, scale, annotation, rgb)
            except ValueError:
                return None

        def readings():
            results = []
            for q in case["queries"]:
                try:
                    if q["kind"] == "width":
                        item = measure_width(gray, *q["points"], count=q["count"], spacing=q["spacing"])
                        edges = [s.edges or None for s in item.sections]
                        sd = item.sd * (scale or 1) if item.sd is not None else None
                    else:
                        item = Measurement.make(q["kind"], q["points"])
                        edges, sd = [], None
                    results.append({"Ok": dict(value=item.reading(scale)[0], sections=edges, sd=sd)})
                except ValueError:
                    results.append({"Err": "invalid"})
            return results

        rt, gt = [], []
        for k in range(task["repeat"] + 1):
            start = time.perf_counter_ns()
            roi()
            elapsed = (time.perf_counter_ns() - start) / 1e6
            start = time.perf_counter_ns()
            for _ in range(task["loops"]):
                readings()
            if k:
                rt.append(elapsed)
                gt.append((time.perf_counter_ns() - start) / 1e6)
        result = roi()
        stats = None
        if result is not None:
            for key in ("valid", "target", "overlay"):
                getattr(result, key).tofile(folder / f"{i}.py.{key}")
            stats = dict(selected=result.selected_px, valid=result.valid_px, target=result.target_px,
                         threshold=result.threshold, percent=result.percent, adjacent=result.adjacent_counts,
                         area=None if scale is None else result.target_px * scale**2,
                         components=list(zip(result.sizes.tolist(), result.edge.tolist())),
                         diameters=result.diameters.tolist())
        rows.append(dict(stats=stats, geometry=readings(), roi_ms=rt, geometry_ms=gt))
        del data, gray, rgb, result, annotation
    (folder / "reference.json").write_text(json.dumps(rows), encoding="utf8")


def test_inputs(folder, source, bar):
    from PIL import Image
    import numpy as np
    images = []

    def add(pixels, points=(), exclusions=(), dark=False, threshold=None, scale=None, mask=None, queries=None):
        i = len(images)
        name = f"field{i}.png"
        Image.fromarray(pixels).save(folder / name)
        annotation = None
        if mask is not None:
            annotation = f"{i}.mask"
            mask.tofile(folder / annotation)
        region = dict(points=points, exclusions=exclusions, dark=dark, threshold=threshold, scale=scale)
        images.append(dict(file=name, region=region, annotation=annotation, queries=queries or []))

    def q(kind, *points, count=5):
        return dict(kind=kind, points=points, count=count, spacing=4)

    if source:
        from desktop_jobs import open_data
        from figure_panels import build_valid_mask
        data = open_data(source, bar)
        for i, (_, rgb, _, _) in enumerate(data.entries):
            h, w = rgb.shape[:2]
            mask, scale = None, None
            if data.bars:
                b = data.bars[i][0]
                mask = build_valid_mask(h, w, dict(row=b[2], left=b[3], right=b[4]))
                scale = data.scale_for(i, None)
            # Reproducible image-boundary checks, not sample annotations.
            a, b, c, d = (0, 0), (w, 0), (w, h), (0, h)
            add(data.native_gray.get(i, rgb), scale=scale, mask=mask,
                queries=[q("length", a, c), q("angle", a, b, c), q("area", a, b, c, d)])
        return images
    # Exact test fixtures only. Never use generated inputs as experimental observations.
    gray = np.full((51, 80), 30, np.uint8)
    gray[:, 30:50] = 210
    queries = [q("length", (0, 0), (3, 4)), q("angle", (3, 5), (0, 0), (5, 1)),
               q("area", (1, 1), (1, 9), (4, 6), (8, 9), (8, 1)),
               q("area", (1, 1), (3, 3), (1, 3), (3, 1)), q("length", (0, 0), (0, 0)),
               q("width", (20, 5), (60, 45), count=1), q("width", (10, 25), (70, 25)),
               q("width", (70, 4.5), (10, 4.5)), q("width", (0, 0), (2, 2))]
    polygon = [(0.5, 0.5), (72.2, 4.5), (60, 39), (34.25, 25.5), (8, 50)]
    holes = [[(10, 4), (10, 20), (40, 20), (40, 4)], [(25, 8), (46, 8), (46, 19), (25, 19)]]
    add(gray, polygon, holes, scale=0.1, queries=queries)
    add(255-gray, polygon[::-1], holes, dark=True, threshold=140, queries=queries)
    native = np.full(gray.shape, 30000, np.uint16)
    native[:, 30:50] += 8
    native[0, :2] = 0, 65535
    add(native, threshold=30004, queries=queries)
    add(native, polygon, queries=queries)
    add(gray, [(0, 0), (8, 8), (8, 0), (0, 8)])
    add(np.zeros_like(gray))
    add(gray, exclusions=[[(0, 0), (80, 0), (80, 51), (0, 51)]])
    rng = np.random.default_rng(800)
    for i in range(48):
        pixels = rng.integers(0, 256, (51, 80, 3) if i % 3 == 0 else (51, 80), dtype=np.uint8)
        if i % 3 == 2:
            pixels = pixels.astype(np.uint16)*257
        add(pixels, polygon if i % 2 else (), holes if i % 5 == 0 else (), bool(i % 2),
            threshold=None if i % 4 else 127, queries=queries[:5])
    return images


def run_child(command):
    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32)] + [
            (name, ctypes.c_size_t) for name in ("peak", "working", "p1", "p2", "p3", "p4", "page", "peakpage")]
    start = time.perf_counter()
    with subprocess.Popen(command, creationflags=subprocess.CREATE_NO_WINDOW) as p:
        try:
            if p.wait(timeout=240):
                raise RuntimeError(f"worker failed {p.returncode}")
        except subprocess.TimeoutExpired:
            p.kill()
            raise
        elapsed = time.perf_counter() - start
        m = Counters()
        m.cb = ctypes.sizeof(m)
        if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(int(p._handle)), ctypes.byref(m), m.cb):
            raise ctypes.WinError()
        assert m.peak > 0
    return dict(seconds=elapsed, peak_bytes=m.peak)


def compare(folder, py, rs):
    import numpy as np
    report = dict(fields=len(py), valid_roi=0, rejected_roi=0, components=0, geometry_ok=0,
                  geometry_rejected=0, max_abs_delta=0., different_pixels=dict(valid=0, target=0, overlay=0))
    def close(a, b):
        if a is None or b is None:
            assert a == b
            return
        np.testing.assert_allclose(a, b, rtol=1e-12, atol=1e-10)
        if np.size(a):
            report["max_abs_delta"] = max(report["max_abs_delta"], float(np.max(np.abs(np.asarray(a)-b))))
    for i, (a, b) in enumerate(zip(py, rs, strict=True)):
        for l, r in zip(a["geometry"], b["geometry"], strict=True):
            assert l.keys() == r.keys(), (i, l, r)
            if "Ok" in l:
                report["geometry_ok"] += 1
                for key in ("value", "sd"):
                    close(l["Ok"][key], r["Ok"][key])
                for s, t in zip(l["Ok"]["sections"], r["Ok"]["sections"], strict=True):
                    close(s, t)
            else:
                report["geometry_rejected"] += 1
        x, y = a["stats"], b["stats"]
        if x is None or y is None:
            assert x is y, i
            report["rejected_roi"] += 1
            continue
        report["valid_roi"] += 1
        for key in ("threshold", "adjacent", "selected", "valid", "target"):
            assert x[key] == y[key], (i, key, x[key], y[key])
        assert sorted(x["components"]) == sorted(y["components"]), i
        report["components"] += len(x["components"])
        close(sorted(x["diameters"]), sorted(y["diameters"]))
        for key in ("area", "percent"):
            close(x[key], y[key])
        for k in report["different_pixels"]:
            v = np.fromfile(folder / f"{i}.py.{k}", dtype=np.uint8)
            w = np.fromfile(folder / f"{i}.{k}", dtype=np.uint8)
            assert v.shape == w.shape
            delta = int(np.count_nonzero(np.any((v != w).reshape(-1, 3), axis=1) if k == "overlay" else v != w))
            report["different_pixels"][k] += delta
            assert not delta, (i, k, delta)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("exe", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--bar-um", type=float)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--slim", action="store_true")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run without -O")
    real = bool(args.source)
    repeat, loops, rounds = (9, 1000, 3) if real else (1, 1, 1)
    os.environ["MPLBACKEND"] = "Agg"
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        if args.slim:
            # Preserve the original kernel verbatim, omit GUI and export dependencies.
            src = (ROOT / "core/roi_analysis.py").read_text("utf8").split("def preview(")[0]
            lines = [line for line in src.splitlines() if not line.startswith(
                ("from batch_output ", "from provenance ", "from liji_version "))]
            (folder / "kernel.py").write_text("\n".join(lines), encoding="utf8")
        images = test_inputs(folder, args.source, args.bar_um)
        task = dict(images=images, repeat=repeat, loops=loops)
        (folder / "task.json").write_text(json.dumps(task), encoding="utf8")
        # Windows venv python.exe can be a redirector. Measure the interpreter itself.
        import sysconfig
        os.environ["PYTHONPATH"] = sysconfig.get_paths()["purelib"]
        cmds = {"python": [sys._base_executable, "-s", __file__, "--worker", tmp], "rust": [args.exe, "--bench", tmp]}
        runs = {k: [] for k in cmds}
        for trial in range(rounds):
            for name in (list(cmds) if trial % 2 == 0 else list(reversed(cmds))):
                info = run_child(cmds[name])
                output = "out.json" if name == "rust" else "reference.json"
                rows = json.loads((folder / output).read_text("utf8"))
                for key in ("roi_ms", "geometry_ms"):
                    info[key] = [sum(s) for s in zip(*(r[key] for r in rows), strict=True)]
                runs[name].append(info)
            checked = compare(folder, json.loads((folder / "reference.json").read_text("utf8")),
                              json.loads((folder / "out.json").read_text("utf8")))
        print(checked)
        summary = {}
        for name, group in runs.items():
            summary[name] = {key: statistics.median([v for g in group for v in g[key]]) for key in ("roi_ms", "geometry_ms")}
            summary[name]["peak_bytes"] = statistics.median(g["peak_bytes"] for g in group)
        print(summary)
        args.report.write_text(json.dumps(dict(slim=args.slim, kind="source" if real else "fixtures", repeat=repeat, loops=loops,
                                checks=checked, summary=summary, runs=runs), indent=2), encoding="utf8")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        reference(Path(sys.argv[2]))
    else:
        main()
