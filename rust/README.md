# Liji Next v1.5.0

An offline Windows, macOS and Linux application for calibrated microscopy, particle analysis, reversible edits and multi-field comparison. The new Cargo workspace is independent of the Python desktop app and the earlier Rust Lab experiments. The installer uses a separate application directory. Windows builds are unsigned. macOS bundles have a local ad hoc signature and are not notarized.

## Liji Next 1.5.0 · 抑制过分割与背景校正 / Guarded boundaries and illumination leveling

- 新增「抑制过分割」模式，检查相邻分区的连接宽度及界面灰度差。新增 8/16 位局部背景校正、半径调节及参数模板支持。两项功能独立开启，旧项目默认沿用旧算法。
- Guarded mode merges broad, weak interfaces after geodesic splitting. Leveling estimates the local background with a sliding window. Both run offline. Existing projects retain their algorithms. Use separate project copies when enabling new settings.
- On [EMPS](https://github.com/by256/emps/tree/dd8f86d714894fd08f3db80041893982ce058dd6), the split-reference count fell from 410 to 238 vs standard watershed. Matches at IoU > 0.5 rose from 1,244 to 1,398. Mean foreground Dice fell from 0.6880 to 0.6811. Review weak boundaries before accepting merges.

### 推荐操作 / Workflow

1. **颗粒与晶界** 中先确定亮暗目标、标尺和粒径范围，使用原参数识别并保存项目副本。开启「拆分粘连」，选择「抑制过分割」后点击「识别颗粒」。结果需复核，尤其注意细颈、真实低对比晶界和相连的大区域。算法对比窗口中的 B 侧沿用当前的抑制设置。
2. 对照明不均的图像，选择「背景校正」。半径从 24 px 起，建议略大于目标半径且小于背景变化尺度。正偏移提高所需局部反差。此模式的「自动推荐并识别」只推荐亮暗方向，阈值偏移重置为零。大而均匀的颗粒可能仅剩轮廓，遇到这种情况可增大半径或改回全局模式。
3. 查看橙色接触界和青色外缘。直接接触与单像素间隙统计受分离算法影响，跨样品比较时请固定模式、半径和粒径范围。如果提取的是晶界线，请勿将线的连通域数量当成晶粒数。

**Guarded** uses the same geodesic basins as the previous enhanced mode. For each pair sharing pixel edges, it compares the maximum neck depth to the smaller peak distance and the mean absolute intensity step across the interface. It joins qualifying pairs transitively (depth ratio ≥0.82 and step <12 on 8-bit or <3,084 on 16-bit). These are empirical settings, sensitive to bit depth utilization and texture. Inspect potential false merges. Foreground is conserved before particle filters. Switching from standard watershed can increase the retained count.

**Leveling** uses the signed contrast of the blurred image against a cropped square window of radius 4–512 px. Excluded pixels do not enter the local mean. Otsu is applied to the positive residual with a user offset. Window sums use column buffers. New mode choices are saved with projects and templates. The previous global and Gaussian modes remain available. Leveling can lose broad interiors. Use it selectively.

### 交叉验证 / Cross-checks

Run the EMPS example below. Its diagnostics array follows the table order. All four runs use the same recommended polarity. Leveling uses R=24 px, zero offset and standard splitting. No size limits or border rejection were applied. Each overlap covering ≥10% of a reference instance is a link. Two or more links from one reference flag a possible split. Extra links per prediction flag possible merges. A match requires IoU strictly above 0.5. These diagnostics do not establish physical measurement accuracy.

| Mode | Split references | Extra merge links | IoU matches | Mean foreground Dice |
|---|---:|---:|---:|---:|
| Standard | 410 | 268 | 1,244 | 0.6880 |
| Geodesic | 439 | 209 | 1,282 | 0.6807 |
| Guarded | 238 | 237 | 1,398 | 0.6811 |
| Leveling | 315 | 30 | 783 | 0.4295 |

On 20 NanoAnalyzer pairs (source below), standard and guarded Dice were 0.5346 and 0.5384. Leveling reached 0.4544. On two [NIST GSAT examples](https://github.com/usnistgov/grain-size-analysis-tools/tree/850374de7460095d9e6fe41a118dc7ca981c0ee8/ex_segmentation), standard → leveling agreement with the supplied segmented images changed from 0.7500 to 0.8836 for highlighted steel and 0.2888 to 0.3372 for titanium alloy. These are algorithm comparisons with binary segmentation outputs, not independent grain labels. Convert each TIFF to grayscale and the corresponding *_segmented.tif to binary 0/1 16-bit PNG using the EMPS folder layout. Evaluate foreground overlap only for binary references.

## Liji Next 1.4.0 · 自适应分析与多层扫描 / Segmentation recommendations and stack profiles

- 新增后台自动推荐、连续多层测厚、团聚候选分级、径向分布图及测量可信度检查。保留原有识别按钮和手动测厚。全程离线，无 AI。
- Compare global offsets, polarities and local Gaussian masks, then measure at original resolution. View direct and gap-inclusive grades, reliability flags and translation-corrected g(r). Scan layered films with three clicks and export missing sections explicitly.
- [EMPS](https://github.com/by256/emps/tree/dd8f86d714894fd08f3db80041893982ce058dd6) mean foreground Dice was 0.6880 with recommendations vs 0.5643 fixed dark (99 images). On [NanoAnalyzer](https://github.com/ExtraUnity/NanoAnalyzer/tree/a7ce5c2fdd4abaeaa1fb4e1ec6ca3fb4d6ed7360), it was 0.5346 vs 0.5440 (20 images). Review masks and counts before quantitative use.

### 使用与判读 / Interpretation

1. 在颗粒与晶界中核对标尺和粒径范围，点击 **自动推荐并识别**。结果栏显示所选模式及颗粒数变化。复核漏分、过分割和暗亮方向，尤其是密集颗粒或纹理背景。原有识别按钮仍使用当前参数。保存项目或模板可复用所选参数。
2. 在材料分析中选择 **自动多层**。前两点沿法线跨过所有膜层，两端保留背景，第三点沿膜面指定扫描范围。首条截线需检测到 2–64 层，层厚至少 3 px。查看有效截线数及各层平均厚度，在材料报告中查阅 `stack.csv`。未标定时按像素输出。遇到模糊界面、截线倾斜或层数变化，请分段或改用手动测厚。旧版无法识别新测量记录，请另存项目。
3. 颗粒空间面板展开 **径向分布函数** 可悬停查看每个距离区间的点对数。材料或批量报告含 `rdf.csv`、`spatial.json`。分级仅用于筛查，不能确认物理团聚。可信度提示不等于准确率或置信区间。

**Recommend & detect** ranks masks by normalized between-class variance with penalties for foreground on the preview rim and total foreground coverage. It compares both polarities at Otsu and two offsets, plus local Gaussian on 8-bit images. The offset magnitude is 18% of the preview gray-level SD, rounded and bounded to 1–255 raw levels. The preview samples at most 320 pixels per axis. Size filters and splitting settings remain unchanged. Compare the resulting contours with the source, especially for dense fields.

**Auto stack** samples the normal at half-pixel spacing or finer by bilinear interpolation. Same-sign gradient runs above a relative and noise threshold give weighted interface positions. Each subsequent profile must match the initial edge count and polarity sequence within 20% of the line length. Invalid rows stay blank. The mean and sample SD of total thickness use valid transects only. At least two are required. The profile overlay shows up to 100 transects. Verify the first line and the actual surface normal. Recurring texture can mimic interfaces.

**Grouping and review** use retained particle counts. For both direct and inclusive graphs, A means <25% of particles belong to groups, B means 25% to below 60%, and C means ≥60%. These are heuristic cutoffs. Review flags mark fewer than 30 observations as limited. Otherwise a ≥10% share of tiny (<5 px²) particles or border particles, or a ≥20 percentage point change with gap inclusion, triggers review. Passing these checks cannot validate calibration or segmentation.

**Radial distribution** uses 20 half-open annuli from zero to half the short side for 2–6,000 centroids. Each unordered pair contributes twice the reciprocal of the overlap of the rectangle with its translated copy. Normalize by N(N−1) times annulus area divided by field area squared. The reference g=1 assumes uniform independent positions. Annotation exclusions, filtering and irregular observation windows can bias results. Outside this size range the CSV contains headers only.

### 验证 / Validation

Use the EMPS commands below. Each JSON line also includes `auto` and the preview choice. The external check used all 20 pairs from NanoAnalyzer images.zip. Sort image names, assign zero-padded 10-digit hexadecimal IDs starting at zero, convert palette and RGBA images to RGB and write binary masks as 16-bit PNG (0/1). Use the EMPS directory layout and run the same Rust example. Evaluate foreground Dice only for these binary masks. Physical size limits were disabled, borders included and no physical scale inferred. Both benchmarks used unweighted image averages. No masks were used in selection. The public data stays outside the release.

Known three-layer 8-bit and 16-bit fixtures measured 60, 120 and 100 px at 57 positions each. Real film accuracy still needs independent reference measurements.

## Liji Next 1.3.0 · 空间分布、团聚候选与多层测厚 / Spatial analysis and multilayer films

- 颗粒与晶界新增全视野 4 × 4 质心计数、最近邻距离和团聚候选连线。直接接触和允许 1 px 背景间隔的结果分开提供。材料分析新增多层测厚、分层占比及 CSV。所有计算在本机完成。
- Added full-field centroid maps, exact nearest neighbors, contact graphs and manual multilayer measurements. Spatial data is computed on demand and cached per segmentation. No AI or online processing.
- Validate segmentation first. Pixel adjacency depends on resolution and splitting. A connected group alone cannot establish physical agglomeration. Layer measurements require a correctly oriented normal and consistent calibration.

### 使用步骤 / Workflow

1. 在 **颗粒与晶界 → 识别颗粒** 后展开空间分布。金线表示共享水平或垂直像素边，蓝线表示隔一个背景像素的额外邻接。两种口径都排除角点接触，过滤掉的标签不会作为背景桥接。连通分量至少含两个颗粒才计作群。检查分水岭分隔线、图像边缘和标尺，尤其避免跨倍率直接比较 1 px 结果。
2. 在 **材料分析 → 多层测厚** 沿局部法线依次点击两侧外界面及其间的每个界面（按空间顺序，共 3–257 点），按 Enter。首末点确定投影轴，内部点投影必须严格递增。检查整图与自动子图范围，未标定时按 px 输出。倾斜截线会影响结果。新项目请另存，旧版本无法识别新记录。
3. 材料报告提供逐层长度、总厚度和百分比。空间结果随材料报告及多视野对比导出。每个视野独立计算，不合并图像坐标。

After particle detection, inspect the 4 × 4 raw centroid counts over the entire image and the nearest centroid distances (no edge correction, no ROI area normalization). Ties favor the lowest label. A single particle has no nearest distance. Contact groups use shared pixel edges. The inclusive graph also bridges one horizontal or vertical background pixel. Neither uses diagonal corners. In Materials → Layers, mark successive interfaces along the normal, then press Enter. Internal points project onto the first-to-last axis. Check the active crop and calibration before export.

- `spatial.csv` uses zero-based mask indices, the same pixel centers as the particle table, and µm distances. `component` and `near_component` identify the strict and inclusive components by a member ID. Singletons have size 1.
- `contacts.csv` gives shared grid-edge length in µm, sensitive to orientation. `gaps.csv` lists only the extra 1 px links. `spatial.json` summarizes the field. `spatial.svg` maps the links. Comparison files include a field prefix.
- `layers.csv` lists ordered thicknesses, totals and percentages per manual transect. Repeated layers are not independent specimens.

### Public validation / 公开数据验证

[EMPS test split](https://github.com/by256/emps/tree/dd8f86d714894fd08f3db80041893982ce058dd6) · 99 image/mask pairs. From the Rust directory, set DATA to a separate local folder containing test.csv and corresponding images/ and segmaps/ PNGs. Use Python with NumPy, SciPy and Pillow.

```sh
cargo run --locked --release -p liji-ui --example emps -- "$DATA" > "$DATA/output.jsonl"
python check_spatial.py emps "$DATA"
```

Reference labels gave 2,608 instances, 2,596 nearest distances (maximum absolute difference vs SciPy 0 px) and 2,117 contacting pairs. The 4 × 4 counts, shared edges, extra links and group sizes matched independent computations. On raw images, fixed bright and dark segmentation gave mean foreground Dice of 0.3181 and 0.5643 respectively. These are separate diagnostics. Reference-mask agreement does not measure automatic segmentation accuracy. 无可靠标尺时仅核验像素几何。标准图可验证投影计算，真实薄膜仍需人工标注或独立仪器对照。

## Liji Next 1.2.0 · 样品统计与分布拟合 / Specimen statistics and distribution fits

在「批量与对比」中填写独立样品编号。同组、同一样品的多个视野使用相同编号。先合并该样品内的颗粒计算均值，再对独立样品等权汇总。可检查各样品的视野归属、SD、SE 和双侧 95% t 置信区间。旧项目的编号默认为空。

新增正态与对数正态拟合、AIC、累积分布最大差值 D、经验累积分布曲线及样品均值区间图。导出 HTML、CSV、JSON 和可编辑 SVG。拟合用于描述入选颗粒，不能证明组间显著性。

In Batch & Compare, reuse a specimen ID across fields from the same physical specimen within each group. Each specimen contributes one mean. Review field assignments and export SD, SE, two-sided 95% t intervals, empirical CDF plots and descriptive normal and lognormal fits. IDs remain blank for older projects.

Only assign separate IDs to independent specimens. Missing IDs, empty specimens or fewer than two valid specimens suppress the interval. Save a copy before migration.

### 统计口径 / Methods

- 标识在组内有效，首尾空白忽略。例：样品 A 的两个视野均填 A，另一个独立样品填 B。不要按面板自动编号。不同组之间不执行配对检验。样品均值按该样品内所有入选颗粒计算，因此颗粒较多的视野权重较高。空视野保留记录，空样品无均值。
- SD 使用样品均值的样本标准差，SE = SD / √n。组均值双侧 95% 区间采用自由度 n−1 的 Student t 分位数。要求独立、近似正态的样品均值，样品很少时应谨慎解释。不截断负下限。缺编号、存在空样品或不足两个独立样品时不报告区间。
- 分布模型按组汇总颗粒，至少三个且不全相同。正态模型拟合直径（µm），对数正态模型拟合 ln(直径 / 1 µm)，位置偏移固定为 0。两者采用极大似然估计。AIC 在原始直径尺度计算，D 为经验分布与拟合分布的最大绝对差，不是 p 值。筛选范围、分割和同一样品内的相关性均影响解释。
- 导出 specimens.csv、intervals.csv、fits.csv 以及 study.json。G1、S1 等为导出序号，样品编号及对应的视野序号见 JSON 和 HTML。cdf-G*.svg 展示阶梯经验分布和拟合曲线，intervals-*.svg 展示样品均值、等权均值和区间。无样品编号时保留颗粒分析。
- Specimen IDs are group-local and trimmed. Pool particles within each specimen, then weight specimen means equally. Sample SD and SE describe specimen means. The two-sided Student t interval uses n−1 degrees of freedom and assumes independent, approximately normal specimen means. Negative bounds are retained. No automatic assignment or paired comparison.
- Both models use pooled retained diameters and maximum likelihood. Lognormal parameters describe natural logs of diameters in µm with zero shift. AIC includes the lognormal Jacobian. D is a descriptive CDF distance. Selection thresholds and within-specimen dependence limit interpretation. At least three observations with variation are required.
- For a local independent check, run `python rust/check_study.py <comparison-directory>` with NumPy and SciPy installed. Desktop builds need neither package.

## v1.1.0 定量分析 / Quantitative analysis

- 在颗粒页识别后打开形貌明细表。查看模式下点击颗粒跳转到对应行，点击行用金色圆圈定位质心。编号对应 CSV 的 mask_index，NPZ 标签比编号大 1。导出材料报告获取 morphology.csv，批量结果的 field-*.csv 同样含形貌列。
- 每个像素按单位正方形处理。最大和最小费雷特径取凸包最大点距与最小投影宽度。周长为外露像素边长之和，含孔洞，斜边有阶梯偏差。圆形度为 4πA/P²，实心度为面积与凸包面积之比。等效椭圆长短轴为二阶中心矩特征值平方根的四倍，含像素内方差 1/12。长宽比取长轴除以短轴，偏心率为 √(1−短轴²/长轴²)。方向自图像水平向右顺时针计算，范围 [0,180) 度，各向同性时留空。形貌方向不能代表晶体学取向。
- 在 ROI 页绘制矩形或多边形，设置排除框、极性和阈值，分析后保存当前 ROI。每个视野最多 32 个，保存在 .lijn。点刷新对比重新计算，载入可复核原位置。每个区域独立计算阈值、面积率和孔径。颗粒统计沿用整图识别与手动修正，默认按质心最近像素计入。完整模式排除接触图像边缘或部分落在无效区的颗粒。重叠区域各自统计。密度分母为有效面积。报告含 regions.csv 和 regions.json，按当前标定重算。
- 核实孔隙相后，面积率包含边界目标，等效孔径仅统计完整连通域。pores.csv 的 ROI 0 是当前选区，1 起为保存顺序。每区按自身最大孔径等分 10 组，末组含上限。无完整孔时不解释分位数。连续扫描的 uniformity.csv 含有效数、均值、样本 SD、CV = 100 × SD / 均值、极差和极值首次出现的位置。缺测不补零，少于两条有效线时 SD 和 CV 留空。
- Run segmentation before using the linked table in Inspect mode. Select a row to locate the centroid. Feret diameters use the convex hull of pixel squares. Exposed-edge perimeter includes holes and is grid dependent. Principal axes use area moments including within-pixel variance. Clockwise image angles start at the positive x-axis and are omitted for isotropic shapes.
- Analyze and pin up to 32 rectangles or polygons per field. Compare recalculates local fractions and confirmed pore sizes. Particle membership uses existing field labels by centroid or whole containment. Overlaps count independently. Pore histograms exclude truncated objects and use ten equal bins per region. ROI 0 denotes the active region. Film CV uses sample SD and valid positions only. Keep older projects and save a new copy before migration.

## v1.0.0 正式版 / Stable release

- 批处理最多并行 4 个视野。单个视野超过 400 万像素时独立处理，其他视野每批合计最多 600 万像素。彩色分割叠加图按需生成。更改分组、视野选择或粒径后刷新统计。
- 界面偏好保存在系统用户配置目录的 `Liji Next/preferences.json`，仅记录语言和主题。删除该文件可重置偏好。材料与分组 HTML 报告采用导出时的界面语言。
- 首次手动保存后才有自动恢复。正式升级前请用副本验证旧项目和导出结果。使用独立人工标注评估分割精度。
- Up to four fields run concurrently within a pixel budget. Segmentation overlays are drawn on demand. Group statistics reuse matching measurements. HTML reports follow the interface language.
- Only language and theme are persisted under the user configuration directory. Remove `Liji Next/preferences.json` to reset them. Save manually once to enable recovery. Verify project copies, exports, calibration and independent reference masks before switching workflows.

## 开始使用

1. 打开 Liji-Next.exe，添加或拖入 PNG、TIFF、BMP 或 JPEG。建议使用原始无损图像。8 位图像与 16 位无符号灰度图均可做颗粒、ROI 和几何测量。16 位颗粒分割使用 65536 级直方图和原生灰度偏移。相同偏移在两种位深下的意义不同，请分别复核阈值。自动拆分后核对整图与各面板的裁切坐标。
2. 检查金色标尺端点，输入标尺的实际长度（µm），点击确认。也可直接填写 µm/px。复核旧测量时按需要启用旧版插值。人工取点、仪器标定和样品制备误差需另行验证。
3. 在“图像测量”中切换 ROI 与几何或颗粒与粒径。颗粒模式分析当前整个视野。识别后可剔除、合并、切分、补画、重画。Ctrl+Z 撤销，Esc 取消取点。粒径为等效圆直径。
4. “批量与对比”按组名汇总勾选视野。合并统计按颗粒数加权，D10、D50、D90 按数量分位数线性插值。多个视野不等价于独立样品重复。可导出 CSV、JSON、3600 像素宽 PNG 和 SVG。

## v0.11.0 工作台 / Workbench

- 右上角切换中文或英文，以及深浅主题。语言和主题自动保存到当前用户的配置目录。已有文件名、组名、数据和导出格式保持不变，部分底层错误和报告仍使用中文。
- 左侧视野栏支持点击切换或 Page Up / Page Down。窄窗口和双算法对比会让出画布，保留顶部切换器。拖动侧栏分隔线调整宽度。在测量画布上用 Alt + 滚轮缩放，按 F 适应画布。底栏显示已有测量的摘要。ROI 占比和整个视野的颗粒统计使用不同的分析范围。
- 单视野分割和 A/B 对比在后台运行，等待期间可以缩放并选择丢弃结果。丢弃不会中断已经执行的计算。双算法共用只读原图，在多核设备上对不超过 400 万像素的视野并行执行，较大图像依次计算。批处理同样共享原图。标注画笔仅刷新受影响的显示区域。
- Use the header to switch languages and themes across sessions. Page Up / Page Down navigate fields. Alt + wheel zooms the measurement canvas and F fits the image. Drag the side dividers to resize. Background workers share the source image. Discarding an active job preserves prior measurements. Some diagnostics and report text remain in Chinese.

## v0.10.0 精度复核与恢复

- **自动保存**　首次保存 .lijn 后每 30 秒检查变更，批处理、绘制或未完成取点时推迟。草稿保存在同目录的「项目名.lijn.recovery/draft.lijn」，再次手动保存前备份原文件到 previous.lijn。草稿可能早于最后一次手动保存。重新打开原项目可选版本，恢复副本请另存。若手动项目丢失可直接打开恢复文件再另存。恢复文件也包含原图像素，请一并保护。首次保存前无草稿。
- **精度复核**　先测量独立标准件，再在侧栏输入已知长度（µm、nm 或 mm）。偏差为实测减参考，百分比以参考为分母。证书相对不确定度除以覆盖因子 k 得相对标准分量。未知时留空。论文图表中的 reference_checks.csv 输出几何记录、参考值及标定分量，面积按二次方传播，角度不受尺度影响。这里只计算固定轮廓的标定贡献。
- **自适应阈值**　仅限 8 位灰度分析，沿用 Python 的 5×5 预处理、51×51 高斯邻域和常数 15。默认选暗区，勾选反相选亮区。不使用全局偏移或小孔填充。报告中的局部模式以 settings.adaptive 识别，threshold 的 −1 为占位值。16 位图继续使用原生全局分割。
- **敏感性分析**　勾选全局阈值复算后，批量对比及论文图表导出 measurement_quality.csv，包含数量、D50、样本标准差、标定分量和偏移 ±1 的复算结果。自适应、手动修正、偏移达到界限时记录跳过原因。敏感性不能用于推断测量准确率。
- **数据交换**　NPZ 包含 int32 二维 labels 和一维 keep_ids。标签从 1 起，0 为背景，CSV 的 mask_index 加 1 对应标签。可用 NumPy 的 allow_pickle=False 读取。批量报告按 field 编号关联。
- Save a .lijn project once to enable periodic snapshots. Reopen it to choose a saved copy, draft or previous revision. Use a separate reference length to check calibration. NPZ archives contain labels and keep_ids. The adaptive mode follows the Python 8-bit Gaussian pipeline.

## v0.9.0 标注与质量核查

- 识别颗粒后，点「标注编辑器 / 算法对比 / 质量评价」。在原图上独立绘制前景、全轮廓或接触界，拖动笔刷或橡皮，半径 0 为单像素。支持撤销、重做、同尺寸 8 位二值 PNG 导入和另存。三层掩膜随 .lijn 保存，重开后需重新确认，笔画历史仅保留在会话中。请另存新版项目，避免旧程序忽略新字段。
- 仅在整个有效视野已完成独立标注后勾选确认。未画区域视为阴性。标尺屏蔽区按当前设置从两侧同时去除。可验证当前修正结果或比较两种自动算法。Dice、IoU 为严格像素重合，边界精确率、召回率与 F1 使用所选像素容差。空分母显示横线。历史算法输出仅用于回归核查。
- 同参数对比强制开启分离，分别运行标准分水岭和晶界增强，保留当前编辑结果。点击任一图定位，顶部同步缩放。检查触边数、保留数、D50 与数量差。无完整参考时不计算参考评分。质量报告包含 quality.json、两张原尺寸叠加图及确认过的参考。粒子数增多可能来自过分割。
- 在颗粒修正区选「移界」，先点接收晶粒，再点相邻晶粒，沿共享边界圈出局部区域后按 Enter。仅转移第二个晶粒在选区内的像素，双方均需保持八连通。前景不变，尺寸筛选可能改变入选数。Ctrl+Z 撤销。
- The annotation studio stores three independent binary masks per field. Review the full valid field before scoring. Compare both unedited algorithms at the same calibration and inspect sensitivity separately from agreement with an independent reference.

## v0.8.0 晶界、连续扫描与标注核验

**颗粒与晶界**　先标定，核对亮暗、粒径范围、边缘过滤与标注屏蔽。默认沿用旧版分水岭。勾选“拆分粘连”和“晶界增强”后重新识别。新模式按原始灰度梯度和路径长度，从距离峰向外分配区域。启用标注屏蔽时，预处理后再次清除此区域。在尺寸筛选前保留有效二值前景。相邻入选标签的四邻接接触像素用橙色表示，外缘用青色表示。边界位于两侧标签上，并非零宽度的物理晶界。缺少显著内部峰的区域可能无法分离，纹理和噪声也可能增加分割数。小于 100 像素、加边框后包围框超过 1600 万像素、缺少多个种子或存在小于 8 像素子区的连通域保持整块。使用手动修正工具复核。增强选项会随 .lijn 和 .lijit 保存，增强模板仅供新版使用。

**人工标注验证**　使用独立标注的当前面板图，保留方向与原始分辨率。导入单通道 8 位 PNG，白色 255 代表目标、黑色 0 代表背景。程序检查编码和尺寸，空间配准与参考质量需人工确认。判定范围为整幅当前视野，采用颗粒分析的标注屏蔽，不使用 ROI 选区。对照图中的绿、橙、蓝分别代表重合、多检、漏检。若只标注了部分视野，请先对图像和标注做相同裁切。

- 前景对应所有入选对象，全轮廓包括外缘与接触界，接触界只包含相邻入选标签间的边界。三者请使用对应类型的标注。
- TP、FP、FN、Dice、IoU 和差异图均逐像素精确计算。轮廓和接触界的精确率、召回率及 F1 支持 0–5 px 欧氏距离容差，双向计算最近邻命中，允许多对一。无定义的指标留空。它们不是逐晶粒配对准确率。
- “论文图表”导出三个二值 PNG、validation.json 和 validation.png。验证记录仅保留在当前会话，修改分割、更换目标或容差后需重新导入。请勿把程序输出当作人工真值。

**连续膜厚**　选“材料分析 → 连续扫描”。前两点垂直跨过单层膜，膜层位于线段中间，两端留背景。第三点沿膜面指定扫描方向与范围，使用其在垂直于首条截线方向的投影。步距按像素输入，包含起始位置，最多 4096 条截线。首条失败时重新取点，后续缺失不插值。平行剖面适用于近似平直的单层截面，弯曲、倾斜及多层结构应分段核对。位置从零起算。导出 profile-NNN.csv、SVG、PNG 及汇总统计。空间相邻测点不参与独立重复实验的不确定度计算。

**English** — The optional enhanced mode grows distance markers using grayscale gradients and path length. Orange indicates candidate contacts, not confirmed crystallographic boundaries. Import a co-registered binary grayscale PNG for foreground, contour or contact validation. The three-click profile tool scans parallel normals and leaves unresolved samples blank. Save validation exports before leaving the session.

## 材料分析与论文图表

在单图模式打开右侧“材料分析”。所有材料统计均针对当前视野。标定前的线性数据用 px，标定后用 µm。复核时请保留原图、独立样品信息及标定记录。

- **晶粒**　在“颗粒”中识别、核对并修正整幅视野的分割。确认每个入选区域确为单个晶粒后，在“材料分析”勾选确认。按入选对象面积计算等效圆直径，输出均值、样本标准差、最小值、最大值及按数量线性插值的 D10、D50、D90。未确认时仅标作颗粒。粘连拆分不能替代晶界标注。
- **晶界截线**　先输入人工复核的内部穿越次数，再点击线段两端。为避免计数歧义，请避开切点、三叉点及端点落在晶界上的情况。总线长除以总交点数得到平均截距。零交点线的长度参与汇总，全部为零时不计算截距。逐线分布仅绘制非零交点线。此功能不提供标准晶粒度评级。
- **薄膜**　截面图上沿膜层法线取两点。自动模式让单条亮带或暗带位于线段中部，两端留背景。按设定间距取 1、3、5、7 或 9 条平行剖面，使用半高交点定位两侧界面。中心线识别失败时拒绝本次测量，其他无效截线留空。每次以有效截线均值计一条记录。手动模式直接点选两侧界面，两种方法分别汇总。倾斜截面、相邻多层或模糊边界请先人工核对。
- **二维孔隙面积率**　在“ROI 与几何”设置选区、排除框、标注屏蔽和阈值。按孔隙对比度切换暗孔（灰度 ≤ 阈值）或亮孔（灰度 > 阈值），计算并对照原图。确认孔隙后才能作为二维孔隙面积率报告。分母是有效像素，分子包含边缘目标。阈值上下各移动一个灰度级（在位深边界截断）的结果用于敏感性检查。不能直接推断体积孔隙率。
- **膜厚均值的不确定度**　仅在有物理标定且每种方法至少有两次独立重复时使用。确认各次为同一被测量的独立重复、分量不相关后，输入标定相对标准不确定度 r（%）、未重复计入的其他合成标准分量 b（µm）和包含因子 k。缺项不计算。uA = s/√n，uc = √(uA² + (均值 × r/100)² + b²)，U = k × uc。相邻截线不作为独立重复，空间不均匀性请另行评估。软件不指定置信水平。参见 [NIST 合成方法](https://physics.nist.gov/cuu/Uncertainty/combination.html) 和 [包含因子](https://physics.nist.gov/cuu/Uncertainty/coverage.html)。
- **论文图表**　点“论文图表”，选择输出目录。新建的 Liji-materials-NNN 文件夹包含可编辑 SVG、3600 × 2200 PNG、绘图 CSV、逐次记录、截线有效性、JSON 参数及可打印的 report.html。直方图为从零到样本最大值的 12 个等宽区间，最后一区间包含最大值。材料数据与勾选状态随项目保存。旧版无法识别新测量类型，请另存项目副本。

## Materials workflow

Use the Materials panel for number-weighted grain equivalent diameters after segmentation review, manually counted line intercepts, single-layer profile or manual thickness, and 2D area fractions. Independent repeats and user-supplied standard uncertainty components are required for a thickness uncertainty budget. Export the current field as editable SVG, PNG and CSV with a traceable JSON record. Neither microstructure identity nor absolute measurement accuracy is inferred from pixel contrast.

## 项目文件 .lijn

- 点击“保存项目”或按 Ctrl+S，首次指定新文件名。“另存为”适合保留多个实验阶段。退出时可选择保存。请先完成或取消当前取点及修正，并等待批处理结束。
- 使用“打开项目”或拖入单个 .lijn 文件。切换工作区时请先保存需要的内容。恢复期间程序会重新计算，核对通过后才替换当前工作区。损坏、截断、未知格式或结果不一致时会拒绝恢复。大项目保存、打开和计算期间界面可能短暂等待。
- 每个源图内嵌一份无损分析像素，包含 8 位 RGB 或 16 位灰度数据。项目同时保存原文件名、面板范围、标定模式、ROI、几何取点、颗粒参数、修正顺序、分组、选择状态和当前视野。重开后可继续撤销修正。不保留原始文件元数据、透明度和原文件二进制，请另存仪器原始文件。
- 项目包含科研图像和数据，未加密。CRC32 只用于检查意外损坏。项目不依赖原始路径，原图移动后仍可打开。请仅打开可信文件。此版本支持 Liji Next 格式 1，可打开 v0.5.0 至 v0.7.0 的 .lijn。历史结果 JSON 不可直接作为项目打开。
- 每张源图最多 6400 万像素，源图与裁切视野合计最多 2.56 亿像素，最多 4096 个视野。程序需保留内存中的图像和结果，建议按实验批次保存。

## 迁移 Python 项目

请将 .liji 与同名原图或原图文件夹放在同一目录。点击“打开项目”，选取 .liji，然后另存为 .lijn。程序会验证 liji/1 的图像尺寸、位深和像素 SHA-256，核对自动标尺，回放修正前检查分割标签。若 JPEG 解码像素不同、缺图或校验不通过，请用 Python 版复核。请保留原始文件。

可选手动保存、草稿或上一版。迁移分组、标定、颗粒参数、ROI 及撤销历史、几何记录、参考长度、标定不确定度和可重现的颗粒修正。一次导入一个版本，请分别另存并保留原文件。未修正的视野需重新识别。为复现旧版，自动标尺沿用 Python 插值。对旧数据切换插值方式前请先另存。

## 批处理与科研报告

选择“批量与对比”，勾选已标定视野，确认组名后开始批量识别。程序按设备可用并行度运行至多四个任务，超过四百万像素的视野单独计算。“停止剩余任务”会取消排队任务，运行中的视野完成后保留结果。单图操作、项目打开与报告输出仍为同步。

“导出报告、图表与数据”会生成 report.html。用浏览器打开，可打印或另存 PDF。请将整份文件夹一起移动，图表和数据使用相对链接。报告含原文件名、分组及实验数据，分享前请核对。分组按颗粒汇总，请勿将同一样品的不同视野直接当成独立实验重复。

## 参数模板 .lijit

从“参数模板”保存当前颗粒设置，或将模板应用到当前或勾选视野。模板只含粒径范围、阈值偏移、亮暗方向、粘连拆分和触边过滤等设置。图像、标定、裁切、组名、ROI、修正和实验结果不写入模板。参数变化会清空对应的旧颗粒统计，请重新识别。已有手动修正或未完成取点时不会覆盖，批量应用前会检查全部目标。

兼容 Python v0.8.0 的 liji-particle-template/1 公共参数子集。粒径范围要求 0 ≤ 最小值 < 最大值 ≤ 1000000 µm，最多三位小数。偏移为 −255 至 255 的整数。支持自适应和敏感性设置。晶界增强为 Rust 扩展，交换给 Python 时请关闭。模板上限 16 KiB。

## Workspace

| Crate | Responsibility |
| --- | --- |
| liji-core | Image decoding, lossless pixel storage, panel detection and scale bars |
| liji-measure | ROI masks, geometry and width profiles |
| liji-particle | Segmentation, watershed, filtering and reversible edits |
| liji-project | Versioned project data, validation, atomic writes and Python-compatible templates |
| liji-report | Pooled statistics, percentiles and histograms |
| liji-export | Group CSV, SVG and high-resolution PNG rendering |
| liji-ui | Desktop UI, batch orchestration, replay and measurement verification |

## Build and verify

Use a recent stable Rust toolchain and Python 3 on the target platform. Windows x64 packaging requires NSIS 3. On macOS (Apple Silicon or Intel) extract the ZIP and open Liji Next.app. On Linux (x64 or arm64) install Noto Sans CJK, a desktop portal and OpenGL, extract the tar.gz and launch Liji-Next/liji-next. The GitHub Actions workflow lists build dependencies. Each build creates an archive and SHA256SUMS.txt under dist/liji-next/v1.5.0. Test input and reports stay local. Do not commit projects or original images.

```powershell
cargo test --manifest-path rust/Cargo.toml --workspace --release --locked
cargo run --manifest-path rust/Cargo.toml --release --locked -p liji-ui
python rust/package.py
```

For private regression supply a calibrated multi-panel PNG whose panels share a verified physical bar length. Set LAB_TEST_IMAGE and LAB_TEST_UM, then run the test command with `-- --include-ignored`. Run `python rust/check_session.py <exe> <image.png> <bar_um>` to exercise a Python-generated project including a real particle exclusion, separate-process recovery without the image and interchange with Python templates. The reference checks in experiments/rust-lab/check_particles.py, check_panels.py, check_batch.py and benchmark.py also accept the new executable.

MIT. See LICENSE and the packaged THIRD-PARTY.txt.
