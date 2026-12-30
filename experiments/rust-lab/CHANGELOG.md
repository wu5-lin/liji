# Changelog

## 0.4.0

- Add multi-file analysis, per-field calibration, manual crop review, pooled sample groups and progress controls.
- Add reversible exclusion, merge, split, redraw and missing-particle tools with recalculated statistics.
- Export per-field and group data, shared-bin histograms, 3600 px PNG and vector SVG comparisons.
- Refresh the Windows workspace and add local batch regression tests.

## 0.3.0

- Add native 8-bit particle segmentation with hysteresis, small-hole filling, local watershed and filtering. Keep fully rectangular components intact before filtering.
- Preview retained outlines and inspect particles by hovering. Export calibrated particle CSV, settings, distribution and measurements in JSON.
- Add number-weighted quantiles, histogram and local comparison of both calibration modes against Python. Keep ROI coverage independent of segmentation.

## 0.2.0

- Detect white or dark separators on opening an SEM figure. Switch between the source and individual panels and export unmarked PNG crops.
- Detect horizontal white scale bars, preview endpoints and confirm the physical length separately on each panel. Optionally mask the top label band and bar for ROI.
- Correct the rising half-height interpolation. A compatibility option preserves v0.8.0 interpolation for accepted detections. Exports include calibration source, edge mode, candidate edges and panel coordinates.
- Compare both modes with Python on local input, including independent interpolation checks. The experimental Windows build remains separate from stable Liji.

## 0.1.0

- Introduced an isolated Windows desktop prototype for ROI analysis, geometry, multi-section widths and JSON export.
- Added deterministic measurement tests, Python comparison harnesses and per-user packaging.
