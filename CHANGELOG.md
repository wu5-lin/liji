# Liji releases · 版本记录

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
