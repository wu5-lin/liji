# Liji Rust Lab v0.1.0

独立的 Windows x64 离线实验版，验证 ROI 和几何测量的精度与资源开销。不会升级或覆盖 Liji 正式版。当前构建未签名。请保留原图和正式版，先用已知尺寸的标准样品核对标定。

## 快速上手

1. 运行 Liji-Rust-Lab.exe，打开或拖入单张 PNG、TIFF、BMP 或 JPEG。推荐无损灰度图。支持 8 位图和 16 位无符号单通道灰度图，最多 6400 万像素。多面板图请先拆分。
2. 标定框填入每像素的微米数，等于标尺实际微米数除以其像素长度。留空用像素计量。更改标定会更新几何读数并使旧 ROI 结果失效。
3. 默认分析整图。矩形和排除框各点两个对角，多边形顺序取点后按 Enter，Esc 取消当前取点。重画选区会清空排除框。分析前请排除标尺和文字。
4. 选择亮色或暗色目标，使用自动阈值或手填原始灰度阈值，点击“分析选区”。青色显示目标，暗区为排除区。亮色取大于阈值的像素，暗色取小于等于阈值的像素。占比用目标像素数除以有效像素数。触边区域计入占比，完整连通域的等效直径统计排除触边区域。
5. 长度点两端，夹角点三次且第二点为顶点，面积按多边形闭合。测宽时垂直跨过单条亮带或暗带，两侧留足背景，选择 1、3、5、7 或 9 条平行截线。检查金色线段和有效条数。图像边缘、低对比度或多重边缘可能导致截线被拒绝。
6. 导出 JSON 到新文件。结果含原图文件名、标定、选区和取点位置，分享前检查内容。更换图片或关闭前先导出，实验版不自动保存。

显示缩放不改变原图分析分辨率。压缩图像可能存在解码差异。未验证仪器误差、像素各向异性、样品倾斜或人工取点偏差。尚未迁移自动拆图、自动标定、完整颗粒分割、项目管理、批量模板及样品对比。

## Development and reproduction

Run from the repository root on Windows x64 with Rust, Python 3.12 and the Liji desktop dependencies. The package script runs release tests and builds the desktop executable. Supply NSIS 3 on PATH or pass the path to makensis.exe. Packages are written to dist/rust-lab. Uninstall with Uninstall.exe in the application directory.

```powershell
python experiments/rust-lab/package.py
$exe = "dist/rust-lab/Liji-Rust-Lab/Liji-Rust-Lab.exe"
python experiments/rust-lab/benchmark.py $exe --report build/rust-lab/fixtures.json
python experiments/rust-lab/benchmark_gui.py dist/Liji/Liji.exe $exe build/rust-lab/gui.json
```

For measurements add `--source <local-image> --bar-um <actual-bar-length>` and select a distinct private report path. Standard Liji prepares panel inputs and calibration once. Both processes receive identical lossless fields and masks. The optional `--slim` mode copies the original Python ROI kernel into a temporary directory without desktop or export dependencies. Geometry uses the original Python modules. Keep local input and benchmark reports out of Git.

The harness compares masks and overlays byte for byte, exact integer counts, sorted component area/border pairs, and numeric readings at absolute tolerance 1e-10 plus relative tolerance 1e-12. Real-image timings sum per-field kernel times, excluding file I/O, after a warm-up. Geometry repeats boundary length, angle and area queries 1000 times per field, including result construction. Width is checked separately on fixtures. Process peaks include imports, decoding and output. The GUI script samples process working sets 10 seconds after launch with a generated test PNG. It does not measure GPU memory. The two desktop builds have different feature sets.

MIT license. Refer to the repository LICENSE and packaged THIRD-PARTY.txt.
