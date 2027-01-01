"""Independent regression check for an exported comparison directory."""
import argparse
import csv
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
from scipy import stats


def verify(directory):
    fields = json.loads((directory / "fields.json").read_text("utf8"))["fields"]
    report = json.loads((directory / "study.json").read_text("utf8"))
    errors = []
    intervals = 0
    for group in report:
        pooled = []
        ids = {}
        missing = 0
        for field in fields:
            if field["group"] != group["group"]:
                continue
            with (directory / field["csv"]).open(encoding="utf8") as stream:
                sizes = [float(r["equivalent_diameter_um"]) for r in csv.DictReader(stream)]
            pooled.extend(sizes)
            if field["specimen"]:
                ids.setdefault(field["specimen"], []).extend(sizes)
            else:
                missing += 1
        assert missing == group["unassigned_fields"]
        assert sorted(ids) == [p["id"] for p in group["specimens"]]
        if missing or len(ids) < 2 or not all(ids.values()):
            assert group["ci95"] is None
        else:
            means = [np.mean(values) for values in ids.values()]
            margin = stats.t.ppf(0.975, len(means) - 1) * stats.sem(means)
            expected = np.mean(means) + np.array([-margin, margin])
            np.testing.assert_allclose(group["ci95"], expected, atol=1e-8)
            intervals += 1
        if len(pooled) < 3 or min(pooled) == max(pooled):
            assert group["normal"] is None and group["lognormal"] is None
            continue
        for name, model, kwargs in (("normal", stats.norm, {}),
                                    ("lognormal", stats.lognorm, {"floc": 0})):
            params = model.fit(pooled, **kwargs)
            loc, sd = params if name == "normal" else (np.log(params[2]), params[0])
            aic = 4 - 2 * model.logpdf(pooled, *params).sum()
            d = stats.kstest(pooled, model.cdf, args=params).statistic
            actual = np.array([group[name][k] for k in ("location", "sigma", "aic", "ks_distance")])
            target = np.array([loc, sd, aic, d])
            np.testing.assert_allclose(actual, target, rtol=1e-9, atol=1e-9)
            errors.append(abs(actual - target))
    for svg in directory.glob("*.svg"):
        ET.parse(svg)
    print("groups", len(report), "intervals", intervals, "fits", len(errors))
    if errors:
        print("max abs deltas (mu, sigma, AIC, D)", np.max(errors, axis=0))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    verify(parser.parse_args().directory)
