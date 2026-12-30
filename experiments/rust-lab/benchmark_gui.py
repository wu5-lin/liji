"""Windows desktop working sets, synthetic 2266 x 2207 PNG, no user files."""
import argparse
import ctypes as ct
from ctypes import wintypes as wt
import json
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

from PIL import Image


def sample(exe, path):
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    user = ct.windll.user32
    with subprocess.Popen([exe, path], startupinfo=si) as proc:
        try:
            time.sleep(10)
            if proc.poll() is not None:
                raise RuntimeError(f"{exe} closed early")
            handles = []

            @ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
            def window(hwnd, _):
                pid = wt.DWORD()
                user.GetWindowThreadProcessId(wt.HWND(hwnd), ct.byref(pid))
                if pid.value == proc.pid:
                    title = ct.create_unicode_buffer(256)
                    user.GetWindowTextW(wt.HWND(hwnd), title, 256)
                    if title.value.startswith("Liji"):
                        handles.append(hwnd)
                return True

            user.EnumWindows(window, 0)
            if not handles:
                raise RuntimeError("No Liji window")
            counters = (ct.c_size_t * 10)()
            size = ct.sizeof(counters)
            if not ct.windll.psapi.GetProcessMemoryInfo(ct.c_void_p(int(proc._handle)), counters, size):
                raise ct.WinError()
            for hwnd in handles:
                user.PostMessageW(wt.HWND(hwnd), 0x10, 0, 0)
            return dict(peak=counters[1], working=counters[2])
        finally:
            try:
                proc.wait(3)
            except subprocess.TimeoutExpired:
                proc.terminate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stable", type=Path)
    parser.add_argument("lab", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "fixture.png"
        im = Image.new("RGB", (2266, 2207), "#222222")
        im.paste("#eeeeee", (800, 600, 1400, 1200))
        im.save(path)
        apps = {"stable": args.stable, "rust": args.lab}
        runs = {k: [] for k in apps}
        for i in range(3):
            for name in (list(apps) if i % 2 == 0 else list(reversed(apps))):
                runs[name].append(sample(apps[name], path))
                print(name, runs[name][-1], flush=True)
        medians = {k: {m: statistics.median(r[m] for r in v) for m in ("peak", "working")}
                   for k, v in runs.items()}
        args.report.write_text(json.dumps(dict(runs=runs, summary=medians), indent=2), "utf8")
