"""Calibration components are distinct from population spread and segmentation sensitivity."""
from dataclasses import dataclass, replace
from math import isfinite

from measurements import Measurement


def relative(percent, coverage=1):
    """Return a fraction. A missing or disabled contribution stays unknown."""
    if not isfinite(coverage) or coverage <= 0:
        raise ValueError("覆盖因子 k 必须为正数 / Coverage factor k must be positive")
    if percent is None or percent == 0:
        return None
    value = percent / 100 / coverage
    if not isfinite(value) or value <= 0:
        raise ValueError("标定不确定度必须为正数 / Enter a positive uncertainty")
    return value


def component(value, fraction, power=1):
    if value is None or not fraction:
        return None
    result = abs(value) * fraction * power
    if not isfinite(result):
        raise ValueError("标定分量超出范围 / Calibration component out of range")
    return result


@dataclass(frozen=True)
class Reference(Measurement):
    expected_um: float

    @classmethod
    def check(cls, line, expected_um):
        if line.kind != "length" or not isfinite(expected_um) or expected_um <= 0:
            raise ValueError("Invalid reference")
        return cls(line.kind, line.points, line.raw, expected_um)

    def deviations(self, scale):
        if scale is None:
            return None, None
        error = self.reading(scale)[0] - self.expected_um
        pct = error / self.expected_um * 100
        if not isfinite(pct):
            raise ValueError("参考值超出范围 / Reference out of range")
        return error, pct


def particle_report(stem, gray, df, settings):
    from statistics import median, stdev
    values = df["equivalent_diameter_area"].tolist()
    d50 = median(values)
    u = settings.cal_rel_unc
    row = dict(image=("'" if stem.lstrip().startswith(("=", "+", "-", "@")) else "") + stem,
               um_per_px=settings.scaling, n=len(values), d50_um=d50,
               sample_sd_um=stdev(values) if len(values) > 1 else None,
               cal_u_relative=u or None, cal_k=settings.cal_k if u else None,
               d50_cal_u_um=component(d50, u), offset=settings.offset,
               sensitivity="off", n_minus_1=None, d50_minus_1_um=None,
               n_plus_1=None, d50_plus_1_um=None)
    if not settings.sensitivity:
        return row
    if settings.adaptive or settings.edits or settings.removed:
        row["sensitivity"] = "adaptive" if settings.adaptive else "manual_edits"
        return row
    row["sensitivity"] = "otsu_offset"
    import particle_analysis_cv as cv
    prepared, _ = settings.prepare(gray)
    filtered = cv.preprocess(prepared)
    for delta, key in ((-1, "minus_1"), (1, "plus_1")):
        changed = replace(settings, offset=settings.offset + delta)
        labels = changed.segment(filtered)
        other, _ = cv.analyze(prepared, labels, settings.scaling, settings.min_d, settings.max_d,
                              drop_border=settings.drop_border, gray=prepared, diameters_only=True)
        row["n_" + key] = len(other)
        if len(other):
            row["d50_" + key + "_um"] = median(other["equivalent_diameter_area"])
    return row
