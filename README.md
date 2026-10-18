# liji · SEM 图像粒径分析（本地正式仪器）

这是 LW 用于论文数据的**确定性粒径测量工具**。与网页版（`ai-particle-size-analyzer`，浏览器 OpenCV.js）不同，本目录是**正式数据出处**：同一张图、同一组参数 → 同一个结果，可复现、可审计，适合写进 Materials & Methods。

## 分析引擎（当前约定）

| 引擎 | 文件（`core/`） | 状态 | 说明 |
|---|---|---|---|
| 经典阈值法 | `core/particle_analysis_cv.py` | ✅ **正式引擎** | Otsu 双阈值滞回 + 分水岭，秒级，合成真值验证 72/72、2249/2250 |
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
| `core/sci_figures.py` | SCI 出版级绘图：`setup_pub_style` / `pub_histogram` / `split_composite` / 组合图 / `compute_stats` |
| `core/select_scalebar.py` | 交互式标定（拖选标尺条 → um/px）+ `detect_scalebar_auto` 半高插值自动标定 |
| `core/provenance.py` | **溯源元数据**：git commit / 原图 SHA-1 / 标定 / 分割参数 → 嵌入结果 CSV 头部 |
| `core/refine_results.py` | 交互式精修（点选/框选剔除误检颗粒） |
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
# timestamp: 2026-10-17T00:11:52
# source_image: _test_fig.png
# source_sha1: 4a8019e1...
# scaling_um_per_px: 0.2
# mode: figure_panels
# panel_index: 1
...（分割参数全部记录）
```

任何进入论文的图/表，凭 CSV 头部即可回答"哪张原图（SHA-1）、哪版代码（commit）、什么参数、什么标定"。读取用 `provenance.read_result_csv()`（兼容新版 `#` 头与旧版 3 行头）。CSV 可直接整段粘贴到网页端科研图表生成器（research-charts）的「分布直方图」，自动识别 `equivalent_diameter_area` 列。

## 环境安装

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt   # Windows
```

注意：numpy 必须 1.26.4（2.0 与 pandas 2.2.2 的 wheel ABI 在本机不兼容，已钉版）。

## 用法

```bash
# 交互调参（单图，推荐先试这个）
python core/particle_analysis_cv.py <图片> --scaling 0.187

# 命令行批处理（文件夹，统一条件）
python core/batch_analyze.py <文件夹> --scaling 0.187 --max-d 20 --cols 2

# 论文插图模式（组合拼图逐 panel 自动标定）
python core/figure_panels.py <组合图> --bar-length 20 [--no-watershed] [--min-d 0.3] [--cal-unc 1.5]

# 自动标定单图标尺（半高插值）
python core/select_scalebar.py <图片> --length 20 --auto

# GUI 批处理（实时调参 + 点击剔除）
python core/batch_analyze_gui.py <文件夹> --scaling 0.187

# 标定比例尺（手动拖选兜底）
python core/select_scalebar.py <图片> --length 20
```

或直接双击 `粒径分析.bat`（单图） / `批量分析.bat`（文件夹）。

## 可复现基线

- 论文数据必须记录：**代码版本（git commit）+ scaling + min/max-d + 是否分水岭/反转**——已由 `provenance.py` 自动写入 CSV，无需手动记。
- 改算法后先在合成真值上回归：`python -m pytest tests/ -v`（GitHub push 时 Actions 自动跑）。
- 已知坑：阈值法定标误差 ~10%，标定一律走半高插值；断口面测得的是"表观晶粒尺寸"（非真实晶粒尺寸）；G 值仅对抛光截面晶粒图有意义。
