# Liji Next v0.5.0

An offline Windows x64 preview for calibrated microscopy, particle analysis, reversible edits and multi-field comparison. The new Cargo workspace is independent of the Python desktop app and the earlier Rust Lab experiments. The installer uses a separate application directory. This preview is unsigned.

## 开始使用

1. 打开 Liji-Next.exe，添加或拖入 PNG、TIFF、BMP 或 JPEG。建议使用原始无损图像。8 位图像支持颗粒分析，16 位无符号灰度图可做 ROI 和几何测量。自动拆分后核对整图与各面板的裁切坐标。
2. 检查金色标尺端点，输入标尺的实际长度（µm），点击确认。也可直接填写 µm/px。复核旧测量时按需要启用旧版插值。人工取点、仪器标定和样品制备误差需另行验证。
3. 在“图像测量”中切换 ROI 与几何或颗粒与粒径。颗粒模式分析当前整个视野。识别后可剔除、合并、切分、补画、重画。Ctrl+Z 撤销，Esc 取消取点。粒径为等效圆直径。
4. “批量与对比”按组名汇总勾选视野。合并统计按颗粒数加权，D10、D50、D90 按数量分位数线性插值。多个视野不等价于独立样品重复。可导出 CSV、JSON、3600 像素宽 PNG 和 SVG。

## 项目文件 .lijn

- 点击“保存项目”或按 Ctrl+S，首次指定新文件名。“另存为”适合保留多个实验阶段。退出时可选择保存。请先完成或取消当前取点及修正，并等待批处理结束。
- 使用“打开项目”或拖入单个 .lijn 文件。切换工作区时请先保存需要的内容。恢复期间程序会重新计算，核对通过后才替换当前工作区。损坏、截断、未知格式或结果不一致时会拒绝恢复。大项目保存、打开和计算期间界面可能短暂等待。
- 每个源图内嵌一份无损分析像素，包含 8 位 RGB 或 16 位灰度数据。项目同时保存原文件名、面板范围、标定模式、ROI、几何取点、颗粒参数、修正顺序、分组、选择状态和当前视野。重开后可继续撤销修正。不保留原始文件元数据、透明度和原文件二进制，请另存仪器原始文件。
- 项目包含科研图像和数据，未加密。CRC32 只用于检查意外损坏。项目不依赖原始路径，原图移动后仍可打开。请仅打开可信文件。此版本支持 Liji Next 格式 1，不能直接读取 Python .liji 项目或历史结果 JSON。
- 每张源图最多 6400 万像素，源图与裁切视野合计最多 2.56 亿像素，最多 4096 个视野。程序需保留内存中的图像和结果，建议按实验批次保存。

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
| liji-ui | Windows desktop, batch orchestration, replay and measurement verification |

## Build and verify

From the repository root, use a recent stable Rust toolchain on Windows x64. Packaging also requires Python and NSIS 3. Test input and reports stay local. Do not commit projects or original images.

```powershell
cargo test --manifest-path rust/Cargo.toml --workspace --release --locked
cargo run --manifest-path rust/Cargo.toml --release --locked -p liji-ui
python rust/package.py
```

For private regression supply a calibrated multi-panel PNG whose panels share a verified physical bar length. Set LAB_TEST_IMAGE and LAB_TEST_UM, then run the test command with `-- --include-ignored`. Run `python rust/check_session.py <exe> <image.png> <bar_um>` to verify separate-process recovery without the image and interchange with Python templates. The reference checks in experiments/rust-lab/check_particles.py, check_panels.py, check_batch.py and benchmark.py also accept the new executable.

MIT. See LICENSE and the packaged THIRD-PARTY.txt.
