# Liji Next

## Liji Next 1.5.0 · 抑制过分割与背景校正 / Guarded boundaries and illumination leveling

- 新增「抑制过分割」模式，检查相邻分区的连接宽度及界面灰度差。新增 8/16 位局部背景校正、半径调节及参数模板支持。两项功能独立开启，旧项目默认沿用旧算法。
- Guarded mode merges broad, weak interfaces after geodesic splitting. Leveling estimates the local background with a sliding window. Both run offline. Existing projects retain their algorithms. Use separate project copies when enabling new settings.
- On [EMPS](https://github.com/by256/emps/tree/dd8f86d714894fd08f3db80041893982ce058dd6), the split-reference count fell from 410 to 238 vs standard watershed. Matches at IoU > 0.5 rose from 1,244 to 1,398. Mean foreground Dice fell from 0.6880 to 0.6811. Review weak boundaries before accepting merges.

## Liji Next 1.4.0 · 自适应分析与多层扫描 / Segmentation recommendations and stack profiles

- 新增后台自动推荐、连续多层测厚、团聚候选分级、径向分布图及测量可信度检查。保留原有识别按钮和手动测厚。全程离线，无 AI。
- Compare global offsets, polarities and local Gaussian masks, then measure at original resolution. View direct and gap-inclusive grades, reliability flags and translation-corrected g(r). Scan layered films with three clicks and export missing sections explicitly.
- [EMPS](https://github.com/by256/emps/tree/dd8f86d714894fd08f3db80041893982ce058dd6) mean foreground Dice was 0.6880 with recommendations vs 0.5643 fixed dark (99 images). On [NanoAnalyzer](https://github.com/ExtraUnity/NanoAnalyzer/tree/a7ce5c2fdd4abaeaa1fb4e1ec6ca3fb4d6ed7360), it was 0.5346 vs 0.5440 (20 images). Review masks and counts before quantitative use.

## Liji Next 1.3.0 · 空间分布、团聚候选与多层测厚 / Spatial analysis and multilayer films

- 颗粒与晶界新增全视野 4 × 4 质心计数、最近邻距离和团聚候选连线。直接接触和允许 1 px 背景间隔的结果分开提供。材料分析新增多层测厚、分层占比及 CSV。所有计算在本机完成。
- Added full-field centroid maps, exact nearest neighbors, contact graphs and manual multilayer measurements. Spatial data is computed on demand and cached per segmentation. No AI or online processing.
- Validate segmentation first. Pixel adjacency depends on resolution and splitting. A connected group alone cannot establish physical agglomeration. Layer measurements require a correctly oriented normal and consistent calibration.

## Liji Next 1.2.0 · 样品统计与分布拟合 / Specimen statistics and distribution fits

在「批量与对比」中填写独立样品编号。同组、同一样品的多个视野使用相同编号。先合并该样品内的颗粒计算均值，再对独立样品等权汇总。可检查各样品的视野归属、SD、SE 和双侧 95% t 置信区间。旧项目的编号默认为空。

新增正态与对数正态拟合、AIC、累积分布最大差值 D、经验累积分布曲线及样品均值区间图。导出 HTML、CSV、JSON 和可编辑 SVG。拟合用于描述入选颗粒，不能证明组间显著性。

In Batch & Compare, reuse a specimen ID across fields from the same physical specimen within each group. Each specimen contributes one mean. Review field assignments and export SD, SE, two-sided 95% t intervals, empirical CDF plots and descriptive normal and lognormal fits. IDs remain blank for older projects.

Only assign separate IDs to independent specimens. Missing IDs, empty specimens or fewer than two valid specimens suppress the interval. Save a copy before migration.

## Liji Next 1.1.0 · 形貌与局部分析 / Morphology and local analysis

- 颗粒识别后打开「形貌明细表」。在查看模式点图选行，点击表格行定位颗粒。新增费雷特径、周长、长宽比、圆形度、实心度、偏心率、方向及等效椭圆轴长。
- 在 ROI 页分析矩形或多边形，保存当前 ROI 后绘制下一区域，点「刷新对比」。每个视野最多保存 32 个选区。各区独立计算阈值与面积率，颗粒统计沿用整图标签，可按质心或完整颗粒计数。重叠选区会重复统计。
- 在材料页确认目标为孔隙后查看完整孔径分布。连续膜厚扫描增加样本标准差、变异系数、极差和极值位置。材料报告增加 CSV 和 JSON 数据。
- 全程离线，无需 API。旧项目请另存副本，旧软件不能保留新增选区。

The offline NPZ writer now uses zip 9.10.1.

Select a particle in Inspect mode or click a morphology row to locate it. Pin up to 32 regions per field for local thresholding and area fractions. Count existing field particles by centroid or full containment. Overlapping regions count independently. Confirm the pore phase to see complete pore diameters. Film profiles now include sample SD, CV, range and extrema positions. Save project copies before opening them in older versions.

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
