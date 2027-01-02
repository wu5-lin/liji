# Liji releases · 版本记录

[Liji Next v1.4.0 · Rust 版本记录 / Rust changelog](rust/CHANGELOG.md)

**Python 版历史 / Python release history**

## v0.8.0 · 2026-12-29

### 批量分析模板与样品对比

- 打开图像后，在「粒径分析 → 批量」保存或应用 `.lijit` 模板。复用筛选、分割和阈值敏感性设置。模板不带标定、修正和样品信息。请先核对比例尺。
- 打开文件夹或组合图，为图片或子图分组，点击「对比并导出」。查看组间统计、逐图明细及 PNG/PDF 累积分布图。按筛选后颗粒数合并，未分组图片不会参与对比。分组随 `.liji` 项目保存。
- 对比复用已有测量。相邻阈值复算共享预处理并跳过不需要的形状指标。仍可离线使用，无新增运行依赖。

### Batch templates and sample comparison

- Under **Particles → Batch**, save or apply a `.lijit` template for filters, segmentation and sensitivity. Check calibration separately. Templates exclude scale, edits and sample data.
- Group folder images or panels and choose **Compare and export**. Review pooled particle statistics, image membership and cumulative distributions in PNG and PDF. Unassigned images are excluded from comparisons. Save a `.liji` project to retain assignments.
- Comparisons reuse the retained diameters. Threshold checks share preprocessing and skip unnecessary shape measurements. Fully offline with no new runtime dependencies.

运行新版安装程序或解压到新目录。Windows 未签名，macOS 未经 Developer ID 签名和公证，Linux 无独立签名。

Run the installer or extract to a new folder. Windows builds are unsigned. macOS builds lack Developer ID signing and notarization. Linux archives have no detached signature. Verify `SHA256SUMS.txt`. [Code signing policy](https://github.com/wu5-lin/liji/blob/main/CODE_SIGNING.md) · [Privacy](https://github.com/wu5-lin/liji/blob/main/PRIVACY.md)

## v0.7.2 · 2026-12-29

- 混合分析 8 位和 16 位图像时，ROI 自动或手动阈值按位深分别保留。修复在其他标签页切图后项目可能无法重开的情况。旧版项目中误留在 8 位图上的高阈值会恢复到 16 位图，8 位图改用自动阈值。请复核后导出。
- 关闭或切换图片前可直接保存实验进度。未画完的取点仍需先完成或取消。自动保存失败会在标题栏提示，另存时默认使用副本名。分离项目版本管理与界面逻辑，检查磁盘冲突时无需重复解析整个项目。
- ROI threshold modes and values now persist separately for 8-bit and 16-bit images. Switching images outside the ROI tab no longer leaves a project unreadable. For affected legacy mixed-depth projects, Liji moves out-of-range thresholds back to 16-bit images and uses automatic thresholding for 8-bit images. Review before export.
- Save completed work before closing or switching sources. Finish or cancel pending points first. The title bar flags failed auto-saves. Save As suggests a separate copy. Revision management is independent of the UI, and conflict checks avoid reparsing the entire file.

运行新版安装程序或解压到新目录。Windows 未签名，macOS 未经 Developer ID 签名和公证，Linux 无独立签名。

Run the installer or extract to a new folder. Windows builds are unsigned. macOS builds lack Developer ID signing and notarization. Linux archives have no detached signature. Verify `SHA256SUMS.txt`. [Code signing policy](https://github.com/wu5-lin/liji/blob/main/CODE_SIGNING.md) · [Privacy](https://github.com/wu5-lin/liji/blob/main/PRIVACY.md)

## v0.7.1 · 2026-12-26

- 桌面安装包和源码环境升级到 Pillow 13.0.0，修复多项图像处理安全问题。建议旧版用户更新，测量方法保持不变。
- Desktop builds and source installs use Pillow 13.0.0 to address image processing security issues. We recommend updating older installations. Measurement methods are unchanged.
- 修复 Windows 上快速连续导出偶尔出现的目录重名问题。颗粒、测量和 ROI 导出均保留独立结果。
- Prevent folder name collisions when exporting particles, measurements or ROI results in quick succession on Windows.

## v0.7.0 · 2026-12-19

### 实验项目与精度复核

- 在「项目」中保存或打开 `.liji` 文件。首次保存后，完成的测量、ROI、逐图颗粒修正和参数会自动记入草稿。可恢复手动保存的状态、查看上一版。项目只引用原图，请保留原图和文件名。重新打开时核对像素和子图范围。
- 在「几何测量」中测量独立参考物，点「精度复核」填写已知长度，查看带正负号的偏差。可逐图填写标定不确定度及覆盖因子。取消旧版默认的 1.5%，缺失时留空。
- 粒径导出增加 `measurement_quality.csv`，可选择复算阈值偏移 ±1 后的颗粒数和 D50。自适应阈值及人工修正图跳过复算。ROI 增加相邻阈值的面积占比。标定分量只描述比例尺的影响，不能代表总误差。

### Experiment projects and measurement checks

- Save a `.liji` project to resume measurements, ROI outlines, particle edits and settings. The first save enables automatic drafts. Restore the manual save or review the previous revision. Keep the original images and filenames. Liji checks image pixels and panel bounds before loading.
- Measure an independent reference and enter its known length under **Checks** to see signed deviation. Enter calibration uncertainty and a coverage factor per image when available. The old 1.5% default has been removed.
- Particle exports include `measurement_quality.csv` with optional count and D50 checks at offsets ±1. Edited and adaptive segmentations skip this step. ROI exports include area fractions at adjacent thresholds. The scale contribution alone cannot establish overall accuracy.

**下载 / Downloads** · Windows x64 (`Setup.exe` or `portable.zip`), macOS (Apple silicon `arm64` or Intel `x64`), Linux (`x64` or `arm64`). [使用说明](https://github.com/wu5-lin/liji/blob/v0.7.0/README.zh-CN.md) · [Guide](https://github.com/wu5-lin/liji/blob/v0.7.0/README.md)

安装版运行新版安装程序，便携版请解压到新目录。Windows 版未签名，macOS 版未经 Developer ID 签名或公证，Linux 版无独立签名。系统可能提示或阻止启动。

Run the new installer or extract to a new folder. Windows builds are unsigned. macOS builds lack Developer ID signing and notarization. Linux packages have no detached signature. Check downloads against `SHA256SUMS.txt`. [Code signing policy](https://github.com/wu5-lin/liji/blob/main/CODE_SIGNING.md) · [Privacy](https://github.com/wu5-lin/liji/blob/main/PRIVACY.md)

## v0.6.0 · 2026-12-17

### 手动修正颗粒边界

- 在粒径分析的分割图下方选择剔除、拆分、合并、重绘或补画。逐图保留修改，支持撤销。修正后重新计算面积、等效粒径和分布。
- 拆分和合并保留原有前景像素。合并不会填补间隙。多边形以像素中心为准，拒绝交叉轮廓和覆盖其他颗粒的修改。剔除按实际选中的颗粒编号执行。
- 导出前核对初始分割，CSV 记录操作坐标和标签图哈希，NPZ 保存修正后的标签图及保留编号。请核对轮廓与筛选条件，关闭前导出。

### Particle boundary corrections

- Preview particle outlines, then exclude, split, merge, redraw or add a particle. Undo per image and review the updated measurements and size distribution.
- Splits and merges preserve foreground pixels. Merging leaves gaps unfilled. Polygon edits use pixel centres and reject overlapping particles. Exclusions use exact particle IDs.
- Export checks the starting segmentation, logs edits and map hashes in the CSV header, and saves the corrected labels and retained IDs in NPZ. Inspect the outlines and filters before exporting.

**下载 / Downloads** · Windows x64 (`Setup.exe` or `portable.zip`), macOS (Apple silicon `arm64` or Intel `x64`), Linux (`x64` or `arm64`). [使用说明](https://github.com/wu5-lin/liji/blob/v0.6.0/README.zh-CN.md) · [Guide](https://github.com/wu5-lin/liji/blob/v0.6.0/README.md)

安装版运行新版安装程序，便携版请解压到新目录。Windows 无发布者签名，macOS 无 Developer ID 签名和公证，系统可能提示或阻止启动。Run the installer or unpack into a new folder. Windows builds are unsigned. macOS builds lack Developer ID signing and notarization. Check downloads against `SHA256SUMS.txt`.

## v0.5.0 · 2026-12-16

### 截面测宽

- 在 **几何测量 → 测宽** 点击单条裂纹、涂层或纤维两侧的背景。可用 1 至 9 条奇数条平行截线测量局部投影宽度。未标定时使用像素。
- 查看中心线灰度曲线与边界，复核有效截线、平均值和样本标准差。支持原始 16 位灰度。导出增加逐线明细 `width_profiles.csv`，保留剔除原因。
- 仅适用于可分辨的单条明带或暗带。请垂直取线并用已知尺寸样品验证。中心线不合格时不生成读数。
- Windows 包精简了重复的图片解码插件和备用渲染插件。

### Transverse width measurements

- In **Measure → Width**, click across a crack, layer or fibre. Inspect the centre intensity trace and check the detected edges on up to nine parallel lines.
- Review the mean, sample standard deviation and accepted count. Export per-line crossings, thresholds and exclusions in `width_profiles.csv`. Native unsigned 16-bit grayscale is supported.
- Use one distinct band and cross it at a right angle. Check projected widths against a known dimension. An invalid centre line produces no reading.
- Trimmed duplicate image decoders and an alternate rendering plugin from Windows builds.

**下载 / Downloads** · Windows x64 (`Setup.exe` or `portable.zip`), macOS (Apple silicon `arm64` or Intel `x64`), Linux (`x64` or `arm64`). [使用说明](https://github.com/wu5-lin/liji/blob/v0.5.0/README.zh-CN.md) · [Guide](https://github.com/wu5-lin/liji/blob/v0.5.0/README.md)

安装版运行新版安装程序，便携版请解压到新目录。Windows 无发布者签名，macOS 无 Developer ID 签名和公证，系统可能提示或阻止启动。Run the installer or unpack into a new folder. Windows builds are unsigned. macOS builds lack Developer ID signing and notarization. Check downloads against `SHA256SUMS.txt`.

## v0.4.0 · 2026-12-16

### ROI 局部分析与二维面积占比

- 在 **ROI** 页按两个对角点画矩形，沿边界画多边形，或直接使用全图。用排除框去掉标尺和文字。各图独立保留选区，导出针对当前图。
- 在有效选区计算 Otsu 阈值，或手动设置灰度阈值并切换明暗。面积占比无需比例尺。触边目标只计选区内面积，局部等效粒径只统计不触边的连通域。
- ROI 支持原始无符号 16 位单通道 PNG 和 TIFF 灰度。导出包含阈值、原图哈希、有效像素、目标像素、面积占比、连通域统计及可复核的掩膜。
- 精简未使用的图像处理模块、示例数据和 Windows Qt 网络组件，调整 Windows 安装包压缩设置。

### Regions of interest and 2D area fraction

- Select a rectangle, a polygon or the full field. Exclude labels or scale bars, preview light or dark targets, and export the current ROI as two tables, two binary masks and an overlay.
- Automatic thresholding uses only valid pixels. ROI analysis preserves unsigned 16-bit grayscale samples. Boundary objects contribute clipped area but do not enter the size distribution.
- Reduced bundled dependencies and tuned Windows installer compression.

**下载 / Downloads** · Windows x64 (`Setup.exe` or `portable.zip`), macOS (Apple silicon `arm64` or Intel `x64`), Linux (`x64` or `arm64`). [使用说明](https://github.com/wu5-lin/liji/blob/v0.4.0/README.zh-CN.md) · [Guide](https://github.com/wu5-lin/liji/blob/v0.4.0/README.md)

安装版运行新版安装程序，便携版请解压到新目录。Windows 无发布者签名，macOS 无 Developer ID 签名和公证，系统可能提示或阻止启动。Run the installer or unpack into a new folder. Windows builds are unsigned. macOS builds lack Developer ID signing and notarization. Check downloads against `SHA256SUMS.txt`.

## v0.3.0 · 2026-12-16

### 几何测量与桌面包精简

- 选择“几何测量”，可在图上量两点距离、三点夹角和多边形面积。支持撤销、逐图记录和独立导出 CSV。保留原有粒径分析流程。
- 未标定时长度和面积保留像素单位。标定后按原始坐标换算。请核对标尺、成像角度和像素比例，使用独立的已知尺寸检查准确度。
- 精简未使用的视频解码、AVIF、软件 OpenGL 和其他语言资源。继续支持 PNG、JPEG、TIFF 和 BMP 输入，保留论文图表导出。

### Manual measurements and smaller desktop packages

- Choose **Measure** to record distances, angles and polygon areas without segmentation. Undo points, review numbered overlays and export measurements with coordinates and calibration to CSV.
- Uncalibrated distances and areas stay in pixels. Check calibrated results against an independent reference. The particle analysis algorithm is unchanged.
- Removed unused desktop components while retaining PNG, JPEG, TIFF and BMP input and publication figure exports.

**下载 / Downloads** · Windows x64 (`Setup.exe` or `portable.zip`), macOS (Apple silicon `arm64` or Intel `x64`), Linux (`x64` or `arm64`). [使用说明](https://github.com/wu5-lin/liji/blob/v0.3.0/README.zh-CN.md) · [Guide](https://github.com/wu5-lin/liji/blob/v0.3.0/README.md)

安装版运行新版安装程序，便携版请解压到新目录。Windows 无发布者签名，macOS 无 Developer ID 签名和公证，系统可能提示或阻止启动。Run the installer or unpack into a new folder. Windows builds are unsigned. macOS builds lack Developer ID signing and notarization. Check downloads against `SHA256SUMS.txt`.

## v0.2.0 · 2026-12-15

### 桌面界面与粒径分布

- 新的拖放首页、图标和参数布局。小窗口也能直接操作预览和导出。
- 原图和分割图可以一键切换。新增缩放按钮、缩放比例、图片尺寸和阈值滑块，仍可精确输入数值。
- 预览时显示当前筛选结果的粒径分布，悬停查看各区间颗粒数。剔除、撤销后同步更新，参数变化时清空旧结果。小窗口隐藏分布图，拉宽窗口即可查看。
- 分割算法和导出格式保持不变。安装版可运行新版安装程序，便携版请解压到新文件夹。无需安装 Python。

### Desktop refresh and size distribution

- Drop files onto a new start screen, switch between the original image and particle outlines, and zoom with buttons or the mouse wheel. The offset slider and numeric input stay in sync.
- On wider windows, hover over a histogram bar to inspect its diameter range and particle count. Excluding or restoring a particle updates the distribution. Changing settings clears the old preview.
- The segmentation algorithm and export formats are unchanged. Run the new installer or unpack a portable copy into a new folder. No Python installation is needed.

**下载 / Downloads** · Windows x64 (`Setup.exe` or `portable.zip`), macOS (Apple silicon `arm64` or Intel `x64`), Linux (`x64` or `arm64`). [使用说明](https://github.com/wu5-lin/liji/blob/v0.2.0/README.zh-CN.md) · [Guide](https://github.com/wu5-lin/liji/blob/v0.2.0/README.md)

Windows 版本未做发布者签名，macOS 版本未使用 Developer ID 签名或公证，系统可能提示风险或阻止启动。可用 `SHA256SUMS.txt` 核对下载文件。Windows builds have no publisher signature. Mac builds lack Developer ID signing and notarization. System policies may warn or block launch.

## v0.1.0 · 2026-12-15

### 首个桌面版

- 支持拖入图片或文件夹，也可打开组合图逐个子图标定。可随时切换中英文界面。
- 支持自动检测标尺、手动标记两端、缩放、对比原图、剔除颗粒和撤销。
- 预览显示颗粒数与 D10、D50、D90。每次导出都会在 `Liji-results` 中新建独立目录。
- CSV 记录程序版本、构建提交、原图哈希、标定及分割参数。旧版命令行入口继续可用。

**Windows x64** 请下载 `Setup.exe` 结尾的安装包，或完整解压 `portable.zip` 后打开 `Liji.exe`。**macOS** 请按芯片选择 arm64 或 x64，解压后打开 Liji.app。**Linux** 请按架构下载 tar.gz，解压后运行 Liji 文件。无需安装 Python。桌面包没有商业代码签名或 Apple 公证，操作系统可能显示警告或阻止启动。

### First desktop release

Open an image, a folder or a multi-panel figure. Calibrate in µm/px, review particle outlines, exclude false positives, and export measurements and plots to a separate folder for each run. English and Chinese interfaces are included.

- **Windows x64** — run the Setup EXE or extract the entire portable ZIP and open `Liji.exe`.
- **macOS** — use arm64 for Apple silicon or x64 for Intel. Extract the ZIP and open `Liji.app`.
- **Linux** — extract the archive and launch `Liji` in the extracted folder. Builds target Ubuntu 22.04 x64 and Ubuntu 24.04 ARM64.

No separate Python installation is required. The builds have no commercial code signing or Apple notarization. Your OS may warn or block launch. Compare downloads against `SHA256SUMS.txt`. The GitHub source archives are for developers.
