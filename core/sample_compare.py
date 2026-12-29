"""Number-weighted particle distributions from the exact arrays retained by batch export."""
import csv
from collections import defaultdict

import numpy as np

from batch_plan import csv_text
from sci_figures import _agg_figure, compute_stats


def comparison(rows):
    """rows are (image, group, scale, diameters). Keep skipped and unassigned fields visible."""
    members = []
    groups = defaultdict(list)
    for image, name, scale, values in rows:
        if name:
            groups[name].append(values)
        members.append(dict(image=csv_text(image), group=csv_text(name), um_per_px=scale,
                            particles=len(values), d50_um=float(np.median(values)) if len(values) else None,
                            status="unassigned" if not name else "included" if len(values) else "empty"))
    summary, curves = [], []
    for index, (name, arrays) in enumerate(groups.items(), 1):
        values = np.concatenate(arrays)
        stats = compute_stats(values)
        n = stats["n"]
        code = f"G{index}"
        summary.append(dict(id=code, group=csv_text(name), images=len(arrays),
                            images_used=sum(bool(len(a)) for a in arrays), particles=n,
                            d10_um=stats.get("d10"), d50_um=stats.get("d50"), d90_um=stats.get("d90"),
                            mean_um=stats.get("mean"), sample_sd_um=stats.get("std") if n > 1 else None,
                            cv_percent=stats.get("cv") if n > 1 else None))
        if n:
            x, counts = np.unique(values, return_counts=True)
            curves.append((code, n, x, np.cumsum(counts) * 100.0 / n))
    return members, summary, curves


def export_comparison(folder, rows):
    members, summary, curves = comparison(rows)
    for name, data in (("sample_members.csv", members), ("sample_comparison.csv", summary)):
        with (folder / name).open("x", encoding="utf-8-sig", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)
    if len(curves) < 2:
        return False
    # Stable IDs keep names in the UTF-8 table, even on systems without CJK fonts.
    fig = _agg_figure((8.4, max(4.4, 1.2 + .23 * min(len(curves), 40))))
    try:
        ax = fig.add_subplot(111)
        end = max(x[-1] for _, _, x, _ in curves) * 1.04
        for i, (code, n, x, y) in enumerate(curves):
            ax.step(np.r_[0, x, end], np.r_[0, y, 100], where="post",
                    linestyle=("-", "--", "-.", ":")[(i // 10) % 4], linewidth=1.5,
                    label=f"{code}  (n={n})")
        ax.set(xlim=(0, end), ylim=(0, 102), xlabel=r"Equivalent diameter ($\mu$m)",
               ylabel="Cumulative particle count (%)", title="Particle size by sample")
        ax.grid(alpha=.2)
        ax.legend(loc="center left", bbox_to_anchor=(1, .5), frameon=False, fontsize=9)
        fig.tight_layout()
        for ext in ("png", "pdf"):
            fig.savefig(folder / ("sample_comparison." + ext), dpi=180, facecolor="white")
    finally:
        fig.clear()
    return True
