# Liji Rust Lab v0.4.0

独立的 Windows x64 离线实验版，验证颗粒分析、ROI 和几何测量的精度与资源开销。不会升级或覆盖 Liji 正式版。当前构建未签名。请保留原图和正式版，先用已知尺寸的标准样品核对标定。

## 快速上手

1. 运行 Liji-Rust-Lab.exe，打开或拖入单张 PNG、TIFF、BMP 或 JPEG。推荐无损灰度图。支持 8 位图和 16 位无符号单通道灰度图，最多 6400 万像素。拼图在打开时自动检测。
2. 核对整图和 P1、P2 等子图。金色端点应对准白色标尺两端。每张子图分别填入标尺所代表的实际长度（µm），点击“确认标定”。例如标注为 500 nm 时填 0.5。软件只测像素宽度，不猜测文字、单位或倍率。未识别或位置有误时可直接手填 µm/px，留空按像素计量。更改标定会更新几何读数并使旧 ROI 结果失效。
3. 默认分析整图。矩形和排除框各点两个对角，多边形顺序取点后按 Enter，Esc 取消当前取点。重画选区会清空排除框。分析前请排除标尺和文字。“排除顶部 16% 和标尺区”按原版规则屏蔽对应像素，默认关闭。请检查暗区是否符合实验需要。
4. 选择亮色或暗色目标，使用自动阈值或手填原始灰度阈值，点击“分析选区”。青色显示目标，暗区为排除区。亮色取大于阈值的像素，暗色取小于等于阈值的像素。占比用目标像素数除以有效像素数。触边区域计入占比，完整连通域的等效直径统计排除触边区域。
5. 长度点两端，夹角点三次且第二点为顶点，面积按多边形闭合。测宽时垂直跨过单条亮带或暗带，两侧留足背景，选择 1、3、5、7 或 9 条平行截线。检查金色线段和有效条数。图像边缘、低对比度或多重边缘可能导致截线被拒绝。
6. “导出全部子图”在选择的目录下新建独立文件夹，保存无标记 PNG。8 位输出 RGB，16 位灰度保留原始位深，透明度和元数据不保留。导出当前面板的测量 JSON 到新文件。结果含原图文件名、标定、选区和取点位置，分享前检查内容。关闭前先导出，实验版不自动保存。

显示缩放不改变原图分析分辨率。压缩图像可能存在解码差异。未验证仪器误差、像素各向异性、样品倾斜或人工取点偏差。尚未迁移自适应局部阈值、项目管理和批量模板。

## 批量与对比

1. 用“添加图像”多选文件，或一起拖入。切换到“批量与对比”，核对纳入的视野。已拆分的整图默认不纳入，不允许同时选择整图及其子图。重复添加同一路径会被拒绝。请自行核对不同文件是否包含重复视野。
2. 在“图像测量”逐个检查金色端点、标注屏蔽和裁切范围。自动分隔依赖整幅图，重新拼接可能改变边界。可在“复核子图边界”输入原图起止行列（终点不含），应用后该视野的标定、ROI 和分析重置，需重新确认。相邻子图不得重叠。
3. 逐图标定。只有实际标尺长度全部相同时才可用“确认勾选图的标尺同长并补齐”。它只补齐空值，每个视野仍按各自标尺像素宽度换算。无可用标尺时请手动标定。组名相同的视野合并，区分大小写，去除首尾空白。
4. 可选择统一分割参数，保留各图比例尺和屏蔽设置。点击“开始批量识别”，逐视野运行并保留已有结果，支持在两个视野之间停止。完成后查看并按需修正。程序将打开的图像和结果保存在内存中，大批高分辨率文件建议分批处理。
5. 点击“导出高清图表与数据”，每次在所选目录下新建编号文件夹。包含 3600 像素宽 PNG、SVG 矢量图（每页最多六组）、逐视野颗粒 CSV、summary.csv、distribution.csv、summary.json 和 fields.json。G 编号与组名对应见 JSON。导出前复核组名、文件名和图表，不要公开私有信息。

组间比较使用每颗粒一个观测值的描述性统计。D10、D50、D90 采用线性插值，组间直方图使用从零到所有入选颗粒最大直径的统一范围。不同于单视野的筛选区间直方图。没有入选颗粒的视野计入视野数，空组不计算均值和分位数。视野数和颗粒数均不可当作独立样品重复数，不提供显著性推断。

## 手动修正

完成颗粒识别后，在“轮廓修正”选择工具。剔除点一枚颗粒，合并点两枚相邻颗粒（允许一像素间隔，不补造像素），切分先点颗粒再点横穿颗粒的两个端点。补画沿轮廓取点，重画先选颗粒再取点。Enter 闭合，Esc 清除待处理取点，Ctrl+Z 撤销取点或上一步修正。系统会拒绝越界、覆盖其他标签或穿入已屏蔽区的手绘轮廓。

修正会重算当前视野的筛选结果与组统计。剔除会将该标签置为背景。屏蔽区、标定和分割参数在修正期间锁定，全部撤销后再修改。JSON 记录操作和坐标，当前不支持重新导入会话。数据仅保留在内存，退出前导出。

## 颗粒与粒径

1. 打开 8 位图并确认当前子图的 µm/px。切换到“颗粒与粒径”。颗粒模式按当前整张子图统计，与 ROI 面积占比互相独立。16 位图保留原有 ROI 和几何测量功能，不会静默降低位深做颗粒分析。
2. 核对标注屏蔽范围。自动拆分且检测到标尺的面板默认屏蔽顶部和标尺，按正式版规则用其余像素平均值填充。该处理不等于严格排除像素，请检查标注区附近的分割。默认筛选 0.5 至 20 µm 的亮颗粒，排除触及图像边缘的标签。可以改选暗色颗粒、调整阈值偏移或关闭粘连拆分。
3. 点击“识别颗粒”。青色轮廓标记筛选结果，悬停查看从 0 起的 mask_index、等效直径和像素面积。按原图复核噪声、孔隙和团聚体，尤其注意过分割与漏分割。改变参数需重新识别。
4. 等效直径按 2 × √(像素面积 / π) × µm/px 计算。D10、D50、D90 按颗粒数量线性插值。直方图覆盖筛选范围，按等宽 10 组计数，只有末组含右端点。CSV 导出当前面板入选颗粒，质心坐标按子图像素中心索引，x 为列、y 为行。JSON 同时保存标定、设置、统计和颗粒数据。关闭或退出前导出。

分割顺序为高斯去噪、Otsu 双阈值滞回、填补至多 256 px² 的内部小孔、8 连通标记。对超过 800 px² 的连通区域可按距离峰值和分水岭拆分，再按 4 连通编号。按正式版规则过滤高亮细长实心标记。实心矩形完全填满外接框时缺少内部背景，实验版保留该区域交给粒径等条件筛选，避免旧版分水岭在这个特例丢失整个区域。标定准确性和分割准确性需要分别评估。

## 标尺与拆图规则

- 自动检测先找白色分隔带，再找黑色沟道。白色规则按每个方向最长的一条分隔带拆分，子图最小边长 120 px。黑色规则支持多条连续沟道，子图最小边长 200 px，可能裁掉外围黑边。仅支持轴对齐拼图，复杂布局或大面积亮暗背景可能误判。可切回整图。切换面板保留当前会话的独立标定与记录。
- 在子图下方 45% 搜索连续至少 80 px 的亮条，计算多行平均灰度剖面的半高交点。触及左右边缘、对比度不足或未能夹住交点时放弃自动标定。16 位图使用全图归一化显示亮度定位，测量仍使用原灰度。
- 默认按灰度上升方向线性插值左端。复现 v0.8.0 的历史结果时，先勾选旧版插值，再确认标定。旧版把左端所在像素间距内的插值比例反向使用。切换模式将清除先前自动标定，不会重写已有项目。相同图像可能得到不同长度和面积。
- JSON 的 panel_index 为 0 时表示整图，子图从 1 开始按行编号。矩形范围为原图行起止、列起止，终点不含。标尺端点以子图像素中心索引表示，几何和 ROI 取点以像素外边界为原点。bar_candidate 是候选结果，实际使用的标定见 calibration、bar_um、um_per_px 和 edge_mode。

## Development and reproduction

Run from the repository root on Windows x64 with Rust, Python 3.12 and the Liji desktop dependencies. The package script runs release tests and builds the desktop executable. Supply NSIS 3 on PATH or pass the path to makensis.exe. Packages are written to dist/rust-lab/v0.4.0. Uninstall with Uninstall.exe in the application directory.

```powershell
python experiments/rust-lab/package.py
$exe = "dist/rust-lab/v0.4.0/Liji-Rust-Lab/Liji-Rust-Lab.exe"
python experiments/rust-lab/benchmark.py $exe --report build/rust-lab/fixtures.json
python experiments/rust-lab/benchmark_gui.py dist/Liji/Liji.exe $exe build/rust-lab/gui.json
```

For a direct comparison from an unsplit image, run `python experiments/rust-lab/check_panels.py <exe> <figure> <bar_um> <private-report.json>`. Use a positive common physical bar length only if every panel shares that label. This checks crop pixels, exported PNGs, both interpolation modes, masks, calibrated ROI and component results. It requires a detectable bar on every panel.

For measurements with benchmark.py add `--source <local-image> --bar-um <actual-bar-length>` and select a distinct private report path. Standard Liji prepares panel inputs and calibration once. Both processes receive identical lossless fields and masks. The optional `--slim` mode copies the original Python ROI kernel into a temporary directory without desktop or export dependencies. Geometry uses the original Python modules. Keep local input and benchmark reports out of Git.

The harness compares masks and overlays byte for byte, exact integer counts, sorted component area/border pairs, and numeric readings at absolute tolerance 1e-10 plus relative tolerance 1e-12. Real-image timings sum per-field kernel times, excluding file I/O, after a warm-up. Geometry repeats boundary length, angle and area queries 1000 times per field, including result construction. Width is checked separately on fixtures. Process peaks include imports, decoding and output. The GUI script samples process working sets 10 seconds after launch with a generated test PNG. It does not measure GPU memory. The two desktop builds have different feature sets.

MIT license. Refer to the repository LICENSE and packaged THIRD-PARTY.txt.


For particle regression on a private 8-bit SEM figure run `python experiments/rust-lab/check_particles.py <exe> <figure> <bar_um> <private-report.json>`. This checks both calibration modes against fresh reference labels, accepted particle IDs, areas, equivalent diameters, histogram and number percentiles. Optional flags include `--dark`, `--offset 3`, and `--no-split`. The reference requires a common physical bar length and a detectable bar in each panel. Timing fields are single-run diagnostics with different output preparation, not controlled speed benchmarks.


Use `python experiments/rust-lab/check_batch.py <exe> <local-four-panel.png> <bar_um>` to validate CSV and chart exports with two temporary test groups. The grouping is solely for regression. For a local undo test, set LAB_TEST_IMAGE and LAB_TEST_UM, then run `cargo test --release --locked local_edit_roundtrip -- --ignored` from this directory. No sample image is distributed.
