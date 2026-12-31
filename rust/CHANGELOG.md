# Liji Next

## 1.0.0 · 2026-12-31

First stable Rust desktop release for Windows x64, macOS and Linux (x64 and arm64). The installer uses a separate directory. The analysis algorithms and project format are unchanged from RC1.

首个 Rust 桌面正式版。支持 SEM 拆图与标定、ROI 与几何测量、颗粒和晶粒统计、膜厚和二维孔隙分析、人工标注复核及分组报告。请保留原始图像和旧项目，在副本中复核标尺与分割结果。

## 1.0.0-rc.1

- Persist language and theme independently of projects. Localize materials and comparison HTML reports without rewriting sample names.
- Build particle overlays on demand, bound concurrent fields by pixel count and cache exact group statistics.
- Test process exit after a draft checkpoint, malformed preferences, changed diameters and repeated-field project replay. Keep the previous Windows installation separate.

## 0.11.0

- Added a resizable field browser, live result strip, bilingual controls, light and dark themes and keyboard navigation.
- Moved single-field segmentation and paired comparisons to background workers. Shared source frames across workers and limited concurrent processing for large fields.
- Retained only reports, scores and RGB overlays for paired results. Updated annotation textures locally and released display caches on field changes.
- Added tests for serial and background equivalence, discarded results, texture updates and locale-independent measurements.

## 0.10.0

- Added Python-compatible 8-bit Gaussian adaptive segmentation, template switches, global threshold sensitivity and NPZ label export.
- Added independent length checks, calibration components and per-field quality tables.
- Added atomic sidecar drafts and previous-save recovery after the first explicit project save.
- Imported Python saved, draft and previous states with ROI history, reference values and calibration records. Preserved the active tool on reopening native projects.

## 0.9.0

- Added a three-layer annotation editor with PNG interchange, undo/redo and compact project storage.
- Added reversible polygon transfers along shared grain boundaries with connectivity checks and replay.
- Added linked algorithm views, calibration and sampling checks, reference metrics and a JSON/PNG quality export.
- Kept earlier projects readable and isolated the Windows installation from v0.8.

## 0.8.0

- Add optional gradient-guided separation with foreground conservation, explicit annotation exclusion and candidate contact overlays. Keep the default segmentation path for reproduction.
- Compare independent binary PNGs with the selected foreground, contours or contacts. Export exact overlap metrics, tolerance-based boundary scores and a difference image.
- Scan parallel film profiles with a three-point tool. Plot resolved sections and gaps, export positions and thickness and replay scans in projects.
- Keep Windows installation and shortcuts separate from earlier previews.

## 0.7.0

- Add a materials panel with reviewed grain distributions, manual grain-boundary counts, area fraction threshold sensitivity and separate automatic and manual film thickness measurements.
- Compute combined and expanded thickness uncertainties from independent repeat measurements and supplied components. Keep missing inputs blank.
- Export 180 mm vector figures, 3600 × 2200 PNGs, plot data, per-section validity and an offline report. Retain compatibility with earlier Liji Next projects.
- Center the image canvas and keep the new Windows installation separate from earlier versions.

## 0.6.0

- Import the saved Python liji/1 revision with verified source pixels, panel calibration, measurements, groups and reproducible edits. Preserve original files and the v0.5.0 project format.
- Segment unsigned 16-bit grayscale directly, use double precision when mapping clicks to image coordinates and run batch segmentation in bounded background workers.
- Add a calibration status bar, color-coded comparison plots and offline printable HTML reports with links to source tables and vector charts.
- Package Windows x64 separately from v0.5.0 and add native macOS and Linux builds for x64 and arm64.

## 0.5.0

- Establish seven independent Cargo workspace crates based on Rust Lab 0.4.0. Keep the Python application and all lab sources in their original locations.
- Save and open self-contained .lijn projects with lossless source pixels, calibrated fields, geometry, ROI, groups and replayable particle edits. Verify recomputed measurements before replacing the open session.
- Add compatible .lijit particle settings for single and batch use. Reject unsupported settings and protect manual edits.
- Install under Liji Next on Windows. Include regression checks for 16-bit images, corrupted saves, undo history, private SEM data and separate-process restoration.
