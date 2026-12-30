# Liji Next v0.6.0

An offline Windows, macOS and Linux preview for calibrated microscopy, particle analysis, reversible edits and multi-field comparison. The new Cargo workspace is independent of the Python desktop app and the earlier Rust Lab experiments. The installer uses a separate application directory. Windows builds are unsigned. macOS bundles have a local ad hoc signature and are not notarized.

## 开始使用

1. 打开 Liji-Next.exe，添加或拖入 PNG、TIFF、BMP 或 JPEG。建议使用原始无损图像。8 位图像与 16 位无符号灰度图均可做颗粒、ROI 和几何测量。16 位颗粒分割使用 65536 级直方图和原生灰度偏移。相同偏移在两种位深下的意义不同，请分别复核阈值。自动拆分后核对整图与各面板的裁切坐标。
2. 检查金色标尺端点，输入标尺的实际长度（µm），点击确认。也可直接填写 µm/px。复核旧测量时按需要启用旧版插值。人工取点、仪器标定和样品制备误差需另行验证。
3. 在“图像测量”中切换 ROI 与几何或颗粒与粒径。颗粒模式分析当前整个视野。识别后可剔除、合并、切分、补画、重画。Ctrl+Z 撤销，Esc 取消取点。粒径为等效圆直径。
4. “批量与对比”按组名汇总勾选视野。合并统计按颗粒数加权，D10、D50、D90 按数量分位数线性插值。多个视野不等价于独立样品重复。可导出 CSV、JSON、3600 像素宽 PNG 和 SVG。

## 项目文件 .lijn

- 点击“保存项目”或按 Ctrl+S，首次指定新文件名。“另存为”适合保留多个实验阶段。退出时可选择保存。请先完成或取消当前取点及修正，并等待批处理结束。
- 使用“打开项目”或拖入单个 .lijn 文件。切换工作区时请先保存需要的内容。恢复期间程序会重新计算，核对通过后才替换当前工作区。损坏、截断、未知格式或结果不一致时会拒绝恢复。大项目保存、打开和计算期间界面可能短暂等待。
- 每个源图内嵌一份无损分析像素，包含 8 位 RGB 或 16 位灰度数据。项目同时保存原文件名、面板范围、标定模式、ROI、几何取点、颗粒参数、修正顺序、分组、选择状态和当前视野。重开后可继续撤销修正。不保留原始文件元数据、透明度和原文件二进制，请另存仪器原始文件。
- 项目包含科研图像和数据，未加密。CRC32 只用于检查意外损坏。项目不依赖原始路径，原图移动后仍可打开。请仅打开可信文件。此版本支持 Liji Next 格式 1，可打开 v0.5.0 的 .lijn。历史结果 JSON 不可直接作为项目打开。
- 每张源图最多 6400 万像素，源图与裁切视野合计最多 2.56 亿像素，最多 4096 个视野。程序需保留内存中的图像和结果，建议按实验批次保存。

## 迁移 Python 项目

请将 .liji 与同名原图或原图文件夹放在同一目录。点击“打开项目”，选取 .liji，然后另存为 .lijn。程序会验证 liji/1 的图像尺寸、位深和像素 SHA-256，核对自动标尺，回放修正前检查分割标签。若 JPEG 解码像素不同、缺图或校验不通过，请用 Python 版复核。请保留原始文件。

迁移范围包括 saved 版本、分组、标定、常用颗粒参数、当前 ROI、几何记录与可重现的颗粒修正。草稿、前一版本和 ROI 撤销历史留在原文件。参考量、不确定度、自适应阈值及敏感性分析暂不支持。未修正的视野需重新识别。为复现旧版，自动标尺沿用 Python 插值。对旧数据切换插值方式前请先另存。

## 批处理与科研报告

选择“批量与对比”，勾选已标定视野，确认组名后开始批量识别。程序按设备可用并行度运行至多三个任务，超过四百万像素的视野单独计算。“停止剩余任务”会取消排队任务，运行中的视野完成后保留结果。单图操作、项目打开与报告输出仍为同步。

“导出报告、图表与数据”会生成 report.html。用浏览器打开，可打印或另存 PDF。请将整份文件夹一起移动，图表和数据使用相对链接。报告含原文件名、分组及实验数据，分享前请核对。分组按颗粒汇总，请勿将同一样品的不同视野直接当成独立实验重复。

## 参数模板 .lijit

从“参数模板”保存当前颗粒设置，或将模板应用到当前或勾选视野。模板只含粒径范围、阈值偏移、亮暗方向、粘连拆分和触边过滤等设置。图像、标定、裁切、组名、ROI、修正和实验结果不写入模板。参数变化会清空对应的旧颗粒统计，请重新识别。已有手动修正或未完成取点时不会覆盖，批量应用前会检查全部目标。

兼容 Python v0.8.0 的 liji-particle-template/1 公共参数子集。粒径范围要求 0 ≤ 最小值 < 最大值 ≤ 1000000 µm，最多三位小数。偏移为 −255 至 255 的整数。启用自适应阈值或敏感性分析的模板将被拒绝。模板上限 16 KiB。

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

Use a recent stable Rust toolchain and Python 3 on the target platform. Windows x64 packaging requires NSIS 3. On macOS (Apple Silicon or Intel) extract the ZIP and open Liji Next.app. On Linux (x64 or arm64) install Noto Sans CJK, a desktop portal and OpenGL, extract the tar.gz and launch Liji-Next/liji-next. The GitHub Actions workflow lists build dependencies. Each build creates an archive and SHA256SUMS.txt under dist/liji-next/v0.6.0. Test input and reports stay local. Do not commit projects or original images.

```powershell
cargo test --manifest-path rust/Cargo.toml --workspace --release --locked
cargo run --manifest-path rust/Cargo.toml --release --locked -p liji-ui
python rust/package.py
```

For private regression supply a calibrated multi-panel PNG whose panels share a verified physical bar length. Set LAB_TEST_IMAGE and LAB_TEST_UM, then run the test command with `-- --include-ignored`. Run `python rust/check_session.py <exe> <image.png> <bar_um>` to exercise a Python-generated project including a real particle exclusion, separate-process recovery without the image and interchange with Python templates. The reference checks in experiments/rust-lab/check_particles.py, check_panels.py, check_batch.py and benchmark.py also accept the new executable.

MIT. See LICENSE and the packaged THIRD-PARTY.txt.
