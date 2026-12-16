# liji · SEM 粒径分析与二维图像测量

[下载桌面版](https://github.com/wu5-lin/liji/releases/latest) · [English](README.md) · [版本记录](CHANGELOG.md) · [MIT License](LICENSE) · [反馈问题](https://github.com/wu5-lin/liji/issues)

liji 在本地处理扫描电镜图像，支持颗粒分割、ROI 面积占比、截面测宽和几何测量。可交互标定、批量处理、剔除误检并导出论文插图。颗粒测量结果写入 CSV，分割标签保存为 NPZ。

## 下载桌面版

打开 [最新正式版](https://github.com/wu5-lin/liji/releases/latest)，在页面下方的 Assets 中选择对应平台的文件，无需另装 Python。

| 系统 | 下载与启动 |
|---|---|
| Windows x64 | 下载以 `Windows-x64-Setup.exe` 结尾的安装包，安装后从桌面或开始菜单启动。也可以完整解压 `Windows-x64-portable.zip`，双击 `Liji.exe`，保留旁边的 `_internal` 文件夹。 |
| macOS | Apple 芯片选择 `macOS-arm64.zip`，Intel 芯片选择 `macOS-x64.zip`，解压后打开 `Liji.app`。 |
| Linux | 根据架构下载 `Linux-x64.tar.gz` 或 `Linux-arm64.tar.gz`，解压后运行 `Liji`。分别在 Ubuntu 22.04 x64 和 24.04 ARM64 构建。 |

Windows 和 macOS 版本没有商业代码签名或 Apple 公证，系统可能提示风险或阻止启动。发布页提供 SHA-256 校验文件。

![使用仓库内的合成晶粒测试图预览粒径分割](docs/desktop-zh.png)

1. 拖入图片或文件夹。若组合图的每个子图都有标尺，点击“组合图”并输入各标尺共同的物理长度。
2. 输入实测的 µm/px，或点击“识别标尺”“标记两端”，核对黄色标记线后输入标尺标注值。文件夹模式要求所有图片共用同一比例尺。
3. 点击“预览当前图”。可切换“原图”和“分割图”，用滚轮或加减按钮缩放，拖动平移。点击轮廓内的颗粒可剔除误检，也可以撤销。颗粒数、D10、D50、D90 和粒径分布随之更新。拉宽窗口，在分布图上悬停可查看各粒径区间的颗粒数。调整参数后请重新预览。
4. 点击“分析并导出”，完成后点击“打开结果”。每次都会在图片旁或指定位置的 `Liji-results/` 下新建时间戳目录。CSV 记录版本和构建提交。

## 裂纹宽度、涂层厚度与纤维直径

![合成纤维测试图上的三组截线。图中数值仅用于演示。](docs/width-zh.png)

1. 打开原图，进入 **几何测量 → 测宽**。沿目标的局部法线点击两侧平坦的背景，让线段中点落在目标内部。只跨过一条连续亮带或暗带，线段至少长 8 px，两端各留超过 2 px 的背景。
2. 默认测量 5 条间距为 4 px 的平行截线。可改为 1、3、5、7 或 9 条，设置对下一组生效。弯曲处可选单线。未标定时读数为 px，输入可靠比例尺后自动换算为 µm。
3. 黄色线段表示中心线的两处边界之间的宽度，青色为其他有效截线，红色虚线表示已剔除的截线。点击测宽记录查看中心线灰度曲线，悬停查看各线读数、剔除原因及样本标准差。请核对边界，必要时撤销后重测。
4. **导出测量 CSV** 将有效宽度的算术平均值、有效数、总数和样本标准差写入 `measurements.csv`。仅一条有效时标准差留空。用原图、子图编号和记录编号关联 `width_profiles.csv`，复核各线的搜索范围、交点、灰度、阈值和宽度。被剔除的截线只记原因，宽度留空。

**计算规则**　原图像素中心从 (0.5, 0.5) 开始。按不超过 0.25 px 的步距双线性采样，保留单通道无符号 16 位灰度。取线段中点前后各 0.5 px 内的灰度中位数为目标参考，两端各 2 px 内的中位数为背景参考。两侧分别取目标与对应背景灰度的中间值，在线性插值后定位交点。对比度须至少为 4 个原始灰度级且不低于对应背景标准差的 4 倍。

中心线越界、边界不唯一或宽度小于 2 px 时不生成记录。其他截线还需与中心线的明暗方向一致。插值不增加光学分辨率。斜切、离焦、重叠或纹理都可能影响结果。这里测得的是二维投影宽度，只有视角和切面合适时才能解释为厚度或直径。截线间的离散程度不能代替仪器不确定度。请用独立的已知尺寸样品验证。

## ROI 局部分析与面积占比

![合成晶粒测试图的多边形选区，青色显示计入面积的目标](docs/roi-zh.png)

1. 打开图片并切换到 **ROI**。矩形点两个对角，多边形按顺序取点再点击“闭合选区”。默认使用全图。每张图独立保留一个选区，重新画选区会重置排除框。可撤销，按 Esc 取消取点。
2. 用“排除框”框住标尺、文字和其他无效区域，可以画多个。组合图模式默认排除各子图顶部 16% 以及标尺附近的标注矩形，可取消。普通图片需自行排除。重叠处只扣一次。
3. 点击“预览面积占比”。切换原图与分割图检查青色目标，选区外和被排除部分会变暗。默认选亮区，测暗孔可选“暗色为目标”。自动模式只用有效像素计算 Otsu 阈值，灰度单一时请改用手动阈值。对比不同样品时，请核对成像条件和阈值是否可比。
4. “导出当前 ROI”把当前预览保存至独立的 `Liji-results/<时间戳>-ROI/`。在换图或修改前导出需要保留的结果。修改选区、标定或阈值后需重新预览。

**面积占比 = 目标像素数 ÷ 有效像素数 × 100%。** 有效像素以原图像素中心是否落入选区为准，扫描线规则含左上边界、不含右下边界。亮区灰度 > 阈值，暗区 ≤ 阈值。无平滑、填洞或分水岭处理。普通图片按导入的 RGB 转 8 位灰度，单通道无符号 16 位 PNG/TIFF 在 ROI 中按原始灰度计算，显示单独拉伸。请先将有符号或浮点图像按明确的灰度范围转换为无符号格式。

面积占比无需标定。标定后，面积等于像素数乘以比例尺的平方。跨边界的目标只计有效区内的面积。**局部粒径**按八连通域计算，触及图像、选区或排除框边界的连通域不计入粒径统计。相连目标算一个连通域，这一页独立于“粒径分析”的分水岭和尺寸筛选。请核对目标边界，二维阈值面积占比无法直接给出三维孔隙率。

| 导出文件 | 复核方法 |
|---|---|
| `roi.csv` | 查看选区和排除框坐标、原图哈希、阈值、面积、粒径分位数以及阈值上下各调一级时的目标像素数。阈值在灰度范围内截断。 |
| `components.csv` | 每个连通域一行，含区内面积和触边标志。触边粒径留空。 |
| `valid.png`、`target.png` | 分别统计两张原尺寸掩膜的白色像素，后者除以前者即可复算占比。 |
| `overlay.png` | 查看目标与原图的叠加效果。 |

## 几何测量

选择右侧的“几何测量”，可以跳过颗粒分割直接取点。量涂层厚度时沿界面的法线取两点，量间距时注意区分边缘间距和中心距。

| 工具 | 取点方法 | 结果 |
|---|---|---|
| 长度 | 点击两个端点 | 直线距离，px 或 µm |
| 夹角 | 依次点击端点、顶点、另一端点 | 较小夹角，0° 至 180° |
| 面积 | 沿边界按顺序点选至少三个点，点击“闭合并计算面积” | 二维多边形面积，px² 或 µm² |

![在合成测试图上演示三种取点方法](docs/measure-zh.png)

比例尺留空时只显示像素单位，输入或修正后读数自动换算。文件夹内各图共用比例尺，组合图各子图独立标定。按 Esc 取消未完成的取点，点击“撤销”回退一个点或一条记录。

“导出测量 CSV”会将本次打开的各图中已完成的记录汇总至新建的 `Liji-results/<时间戳>/measurements.csv`。文件记录原图哈希、尺寸、子图范围、取点坐标、原始读数、比例尺、单位及版本。坐标以原图或裁剪后子图左上角为原点，x 向右，y 向下。打开其他数据前请先导出。

测量要求横纵像素的物理尺寸一致，标尺与目标位于同一平面，图像无明显透视畸变。请用另一段已知尺寸独立核验。放大便于取点，无法提高原图分辨率。二维投影无法直接给出深度、体积或三维孔隙率。

以下是源码运行和旧版命令行说明。示例参数只演示命令格式，请按实际图片校准。

## 分析引擎（当前约定）

| 引擎 | 文件（`core/`） | 状态 | 说明 |
|---|---|---|---|
| 经典阈值法 | `core/particle_analysis_cv.py` | ✅ **正式引擎** | Otsu 双阈值滞回 + 分水岭，[合成晶粒回归测试](tests/test_regression.py) |
| 批处理（CLI） | `core/batch_analyze.py` | ✅ 正式 | 统一条件处理整个文件夹，组合图自动切分子图 |
| 批处理（GUI） | `core/batch_analyze_gui.py` | ✅ 正式 | 实时调参 + 点击剔除误检 |
| 论文插图模式 | `core/figure_panels.py` | ✅ 正式 | SEM 组合拼图（2×2 等）逐 panel 自动标定+分割+汇总 |

> 约定：**正式数据一律用阈值法**（`particle_analysis_cv` / `batch_analyze` / `figure_panels`）。

## 文件清单与职责

| 文件 | 职责 |
|---|---|
| `core/particle_analysis_cv.py` | 核心算法：灰度化、Otsu 滞回二值化、分水岭分离粘连、`analyze()` 统计、导出 |
| `core/figure_panels.py` | 论文插图模式：白/黑分隔条拆 panel → 每 panel 半高插值自动标定 → 屏蔽标注区 → 分割 → 汇总 |
| `core/batch_analyze.py` | 命令行批处理：文件夹 → 切分组合图 → 统一条件分析 → 汇总表 + 组合图 |
| `core/batch_analyze_gui.py` | 图形界面批处理：实时调参、点击剔除、后台线程导出 |
| `core/batch_pipeline.py` | 批处理公共逻辑，统一预览和导出的分割、筛选、手动剔除及溯源记录 |
| `core/batch_output.py` | 将已生成的结果写入正式目录，处理旧产物和替换失败时的恢复 |
| `core/sci_figures.py` | SCI 出版级绘图：`setup_pub_style` / `pub_histogram` / `split_composite` / 组合图 / `compute_stats` |
| `core/select_scalebar.py` | 交互式标定（拖选标尺条 → um/px）+ `detect_scalebar_auto` 半高插值自动标定 |
| `core/provenance.py` | **溯源元数据**：git commit / 原图 SHA-1 / 标定 / 分割参数 → 嵌入结果 CSV 头部 |
| `core/refine_results.py` | 交互式精修（点选/框选剔除误检颗粒） |
| `core/result_masks.py` | 为精修和可视化读取二维标签图，核对 CSV 颗粒编号，兼容旧版掩膜 |
| `core/make_summary.py` / `core/visualize_results.py` | 结果汇总表 / 可视化报告 |
| `tests/` | 合成真值 pytest 回归（Voronoi 晶粒 + 固定 seed） |
| `requirements.txt` / `requirements-dev.txt` | 运行依赖 / 开发依赖（pytest） |
| `run.ps1` / `粒径分析.bat` / `批量分析.bat` | 启动入口（根目录） |

> 所有 Python 源模块集中在 **`core/`**；根目录只保留启动入口、配置与数据。

## 核心公式与默认参数

- **等效直径**：`D_eq = 2√(A/π)`，A 为颗粒像素面积；换算 `D_eq(um) = D_eq(px) × scaling`。
- **比例尺** `scaling`（um/px）：默认 `0.187`，支持 `20μm` / `50 nm` 等带单位输入。自动标定（`--auto` / `figure_panels`）用**半高插值亚像素定边**——标尺白板是饱和平台，阈值法定边会被 JPEG 振铃带偏 ~10%，半高插值才是稳定口径。
- **二值化**：全局 Otsu + 双阈值滞回（`binary_mask`，`hysteresis=True`）；光照不均时用 `--adaptive`。
- **分水岭**：仅对面积 > 800 px² 的大区域局部拆分（`split_connected`），默认开；保留 <1 μm 细颗粒时用 `--no-watershed`。
- **过滤默认值**：最小粒径 `--min-d 0.5` um；最大粒径 `--max-d 20` um（用于排除标尺/标签大块）；默认剔除接触图像边缘的截断颗粒（`--keep-border` 可保留）。
- **统计量**：D10/D50/D90、平均、σ(n-1)、CV%、95% 置信区间（t 分布，见 `sci_figures.compute_stats`）。
- **合成不确定度**（`--cal-unc`，默认 1.5%）：标定相对不确定度 `u_cal` 传播到所有长度量——`u_c = √(u_stat² + (u_cal·x)²)`，`U95 = 2·u_c`（k=2）。其中 mean 的 `u_stat = σ/√n`，D50 的 `u_stat ≈ 1.2533·σ/√n`（大样本正态中位数标准误）。**G 值**：面积法 `N_A ∝ 1/scaling²`、截距法 `l̄ ∝ scaling`，两者 `u(G) = 2.885·u_cal`（`G = a·log10(X) + b` 的导数系数 `a/ln10`）。标定 1.5% 时 `u(G) ≈ 0.043`。
- **晶粒度（ASTM E112）**：抛光截面晶粒图额外报告晶粒度 G 值——面积法 `G = 3.321928·log10(N_A) - 2.954`（N_A 晶粒/mm²）与 Heyn 截距法 `G = -6.643856·log10(l̄/1000) - 3.288`（l̄ 平均截距 µm，测试线穿过每颗晶粒计 2 个晶界交点）。仅对抛光截面晶粒有意义，粉末/断口图该值只反映颗粒截面尺寸。

## 结果溯源（provenance）

每份 `data/*.csv` 头部自动嵌入 `#` 注释行：

```
# liji-provenance v1
# tool: liji 阈值法粒径分析
# git_commit: 989db8f
# git_dirty: clean
# timestamp: 2026-10-17T00:11:52
# source_image: _test_fig.png
# source_sha1: 4a8019e1...
# scaling_um_per_px: 0.2
# mode: figure_panels
# panel_index: 1
...（分割参数全部记录）
```

任何进入论文的图/表，凭 CSV 头部即可回答"哪张原图（SHA-1）、哪版代码（commit，`git_dirty=clean` 才说明 commit 完整代表本次结果）、什么参数、什么标定"。读取用 `provenance.read_result_csv()`（兼容新版 `#` 头与旧版 3 行头）。CSV 可直接整段粘贴到网页端科研图表生成器（research-charts）的「分布直方图」，自动识别 `equivalent_diameter_area` 列。

## 环境安装

推荐使用 Python 3.12。以下命令在项目根目录运行。

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

**Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

依赖文件已固定 NumPy、pandas 和 PySide6 Essentials 的版本。使用全新虚拟环境，在项目根目录运行 `python core/desktop.py` 即可打开桌面版。

## 用法

```bash
# 交互调参（单图，推荐先试这个）
python core/particle_analysis_cv.py <图片> --scaling 0.187

# 命令行批处理（文件夹，统一条件；颗粒偏暗/偏亮时加 --offset 微调阈值）
python core/batch_analyze.py <文件夹> --scaling 0.187 --max-d 20 --cols 2

# 论文插图模式（组合拼图逐 panel 自动标定）
python core/figure_panels.py <组合图> --bar-length 20 [--no-watershed] [--min-d 0.3] [--cal-unc 1.5]

# 自动标定单图标尺（半高插值）
python core/select_scalebar.py <图片> --length 20 --auto

# GUI 批处理（实时调参 + 点击剔除）
python core/batch_analyze_gui.py <文件夹> --scaling 0.187 --max-d 20

# 标定比例尺（手动拖选兜底）
python core/select_scalebar.py <图片> --length 20
```

或直接双击 `粒径分析.bat`（单图） / `批量分析.bat`（文件夹）。

## 旧版批处理结果管理

- 同一文件夹中的图片应使用同一比例尺。光照不均时可以给 `batch_analyze.py` 添加 `--adaptive`，对应界面的“自适应阈值”。`--offset` 只在全局 Otsu 模式下生效。
- 输入文件名去掉扩展名后应保持唯一。例如 `a.png` 和 `a.tif` 会产生同名结果。遇到重名、与自动切分的子图重名或使用精修专用后缀 `_refined` 时，程序会提示先重命名。
- 打开界面和预览不会清理旧结果。“仅导出当前图”更新该图的文件，保留其他图和原汇总。要同步汇总表和组合图，请选“应用并导出全部”。
- 批次先写入临时目录。若没有有效颗粒或生成图表时发生错误，原结果保持不变。整批导出成功后，同名文件会被替换，未在新批次中生成的旧产物移至 `NP-SAM_results/previous/`。手动精修的 `*_refined.csv` 和 `*_refined.npz` 原位保留。需要保留同名历史版本时，请在重跑前另行备份。
- `data/`、`original/`、`overlay/` 和 `histogram/` 是输出专用目录。公开结果前请检查 CSV 头部的本机路径和原图信息。

## 可复现基线

在已安装运行依赖的虚拟环境中执行以下命令。测试使用固定种子的合成图和临时目录，无需提供研究原图。

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests/ -q
```

- 论文数据必须记录：**代码版本（git commit）+ scaling + min/max-d + 是否分水岭/反转**——已由 `provenance.py` 自动写入 CSV，无需手动记。
- GitHub Actions 在推送和提交 Pull Request 时分别在 Windows 和 Ubuntu 上运行测试。
- 已知坑：阈值法定标误差 ~10%，标定一律走半高插值；断口面测得的是"表观晶粒尺寸"（非真实晶粒尺寸）；G 值仅对抛光截面晶粒图有意义。

## 反馈与贡献

欢迎提交 Issue 或 Pull Request。报告问题时请注明操作系统、Python 版本、复现步骤和实际结果。请使用可公开的示例图，移除日志和 CSV 中的私人路径与研究信息。

## 许可证

liji 自有代码采用 [MIT 许可证](LICENSE)。请参阅 [第三方依赖说明](tools/THIRD_PARTY.md) 和 [版本发布流程](docs/RELEASING.md)。
