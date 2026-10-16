# liji · SEM 图像粒径分析（本地正式仪器）

这是 LW 用于论文数据的**确定性粒径测量工具**。与网页版（`ai-particle-size-analyzer`，浏览器 OpenCV.js）不同，本目录是**正式数据出处**：同一张图、同一组参数 → 同一个结果，可复现、可审计，适合写进 Materials & Methods。

## 分析引擎（当前约定）

| 引擎 | 文件 | 状态 | 说明 |
|---|---|---|---|
| 经典阈值法 | `particle_analysis_cv.py` | ✅ **正式引擎** | Otsu 双阈值滞回 + 分水岭，秒级，合成真值验证 72/72、2249/2250 |
| 批处理（CLI） | `batch_analyze.py` | ✅ 正式 | 统一条件处理整个文件夹，组合图自动切分子图 |
| 批处理（GUI） | `batch_analyze_gui.py` | ✅ 正式 | 实时调参 + 点击剔除误检 |

> 约定：**正式数据一律用阈值法**（`particle_analysis_cv` / `batch_analyze`）。

## 文件清单与职责

| 文件 | 职责 |
|---|---|
| `particle_analysis_cv.py` | 核心算法：灰度化、Otsu 滞回二值化、分水岭分离粘连、`analyze()` 统计、导出 |
| `batch_analyze.py` | 命令行批处理：文件夹 → 切分组合图 → 统一条件分析 → 汇总表 + 组合图 |
| `batch_analyze_gui.py` | 图形界面批处理：实时调参、点击剔除、后台线程导出 |
| `sci_figures.py` | SCI 出版级绘图：`setup_pub_style` / `pub_histogram` / `split_composite` / 组合图 |
| `select_scalebar.py` | 交互式标定（拖选标尺条 → um/px） |
| `refine_results.py` | 交互式精修（点选/框选剔除误检颗粒） |
| `make_summary.py` / `visualize_results.py` | 结果汇总表 / 可视化报告 |
| `requirements.txt` | Python 依赖清单（numpy/pandas/scipy/scikit-image/opencv-python/matplotlib/Pillow） |
| `run.ps1` / `粒径分析.bat` / `批量分析.bat` | 启动入口 |

## 核心公式与默认参数

- **等效直径**：`D_eq = 2√(A/π)`，A 为颗粒像素面积；换算 `D_eq(um) = D_eq(px) × scaling`。
- **比例尺** `scaling`（um/px）：默认 `0.187`，支持 `20μm` / `50 nm` 等带单位输入。
- **二值化**：全局 Otsu + 双阈值滞回（`binary_mask`，`hysteresis=True`）；光照不均时用 `--adaptive`。
- **分水岭**：仅对面积 > 800 px² 的大区域局部拆分（`split_connected`），默认开；保留 <1 μm 细颗粒时用 `--no-watershed`。
- **过滤默认值**：最小粒径 `--min-d 0.5` um；最大粒径 `--max-d 20` um（用于排除标尺/标签大块）；默认剔除接触图像边缘的截断颗粒（`--keep-border` 可保留）。
- **统计量**：D10/D50/D90、平均、σ(n-1)、CV%、95% 置信区间（t 分布）。
- **晶粒度（ASTM E112）**：抛光截面晶粒图额外报告晶粒度 G 值——面积法 `G = 3.321928·log10(N_A) - 2.954`（N_A 晶粒/mm²）与 Heyn 截距法 `G = -6.643856·log10(l̄/1000) - 3.288`（l̄ 平均截距 µm）。仅对抛光截面晶粒有意义，粉末/断口图该值只反映颗粒截面尺寸。

## 环境安装

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt   # Windows
```

## 用法

```bash
# 交互调参（单图，推荐先试这个）
python particle_analysis_cv.py <图片> --scaling 0.187

# 命令行批处理（文件夹，统一条件）
python batch_analyze.py <文件夹> --scaling 0.187 --max-d 20 --cols 2

# GUI 批处理（实时调参 + 点击剔除）
python batch_analyze_gui.py <文件夹> --scaling 0.187

# 标定比例尺（拖选标尺条）
python select_scalebar.py <图片> --length 20
```

或直接双击 `粒径分析.bat`（单图） / `批量分析.bat`（文件夹）。

## 可复现基线

- 论文数据必须记录：**代码版本（git commit）+ scaling + min/max-d + 是否分水岭/反转**。
- 改算法后先在合成真值上回归：`python -m pytest tests/ -v`（Voronoi 合成晶粒 + 固定 seed，验证晶粒数与 D50 不跑偏）。
- 已知坑：磁壁近似不适用此场景；阈值法定标误差 ~10%，自动标定走半高插值（见网页端 `detectScaleBar`）。
