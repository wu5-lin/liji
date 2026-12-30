# Changelog

## 0.2.0

- Detect white or dark separators on opening an SEM figure. Switch between the source and individual panels and export unmarked PNG crops.
- Detect horizontal white scale bars, preview endpoints and confirm the physical length separately on each panel. Optionally mask the top label band and bar for ROI.
- Correct the rising half-height interpolation. A compatibility option preserves v0.8.0 interpolation for accepted detections. Exports include calibration source, edge mode, candidate edges and panel coordinates.
- Compare both modes with Python on local input, including independent interpolation checks. The experimental Windows build remains separate from stable Liji.

## 0.1.0

- Introduced an isolated Windows desktop prototype for ROI analysis, geometry, multi-section widths and JSON export.
- Added deterministic measurement tests, Python comparison harnesses and per-user packaging.
