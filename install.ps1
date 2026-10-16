# -*- coding: utf-8 -*-
# NP-SAM 粒径分析环境一键安装（由 install_env.bat 调用）

$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$pyexe = Join-Path $scriptDir ".venv\Scripts\python.exe"

Write-Host "=========================================="
Write-Host "   NP-SAM 粒径分析环境一键安装"
Write-Host "=========================================="
Write-Host ""

function Fail($msg) {
    Write-Host $msg -ForegroundColor Red
    Write-Host ""
    Read-Host "按回车键退出"
    exit 1
}

# ---- 1. 选择 Python（3.10 ~ 3.12，推荐 3.11）----
$pybase = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    $out = & py -0p 2>$null
    foreach ($line in $out) {
        if ($line -match '3\.(10|11|12)') {
            $parts = $line -split '\s+'
            if ($parts.Count -ge 2) { $pybase = $parts[$parts.Count - 1] -replace '"', '' }
            break
        }
    }
}
if (-not $pybase) {
    if (Get-Command python -ErrorAction SilentlyContinue) {
        $pybase = (Get-Command python).Source
    }
}
if (-not $pybase) { Fail "错误：未找到 Python，请先安装 Python 3.11（勾选 Add to PATH）。" }

$ver = & $pybase -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
if ($ver -notmatch '^(3\.10|3\.11|3\.12)$') {
    Fail "错误：需要 Python 3.10 ~ 3.12（找到 $ver）。请安装 Python 3.11 后重试。"
}
Write-Host "[1/4] 使用 Python: $pybase (版本 $ver)"

# ---- 2. 创建虚拟环境 ----
if (-not (Test-Path $pyexe)) {
    Write-Host "      创建虚拟环境 .venv ..."
    & $pybase -m venv (Join-Path $scriptDir ".venv")
    if ($LASTEXITCODE -ne 0) { Fail "错误：创建虚拟环境失败" }
} else {
    Write-Host "[1/4] 虚拟环境已存在，跳过创建"
}

# ---- 3. 安装依赖 ----
Write-Host "[2/4] 安装 PyTorch CPU 版 ..."
& $pyexe -m pip install --upgrade pip *> $null
& $pyexe -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
if ($LASTEXITCODE -ne 0) {
    Write-Host "提示：PyTorch 官方源下载失败，可手动下载 CPU 版 wheel：" -ForegroundColor Yellow
    Write-Host "  https://download.pytorch.org/whl/cpu/"
    Write-Host "  或阿里云镜像: https://mirrors.aliyun.com/pytorch-wheels/cpu/"
    Write-Host "  下载后执行: .venv\Scripts\python -m pip install torch-***+cpu-*.whl torchvision-***+cpu-*.whl"
    Fail "错误：PyTorch 安装失败"
}

Write-Host "      安装 NP-SAM 及依赖（可能需要几分钟）..."
$wheel = Get-ChildItem (Join-Path $scriptDir "pip\npsam-*.whl") -ErrorAction SilentlyContinue | Select-Object -First 1
if ($wheel) {
    Write-Host "      使用本地 wheel: $($wheel.Name)"
    & $pyexe -m pip install $wheel.FullName --no-deps
    if ($LASTEXITCODE -ne 0) { Fail "错误：npsam 安装失败" }
    & $pyexe -m pip install numba==0.60.0 opencv-python==4.10.0.84 pandas==2.2.2 matplotlib==3.8.4 scikit-image==0.24.0 scipy tifffile requests tqdm PyQt6 IPython matplotlib_scalebar ultralytics==8.3.27 hyperspy==2.1.1 -i https://mirrors.aliyun.com/pypi/simple
    if ($LASTEXITCODE -ne 0) { Fail "错误：依赖安装失败，可更换镜像源（如 https://pypi.tuna.tsinghua.edu.cn/simple）后重试" }
} else {
    Write-Host "      未找到本地 wheel，从 PyPI 安装 npsam ..."
    & $pyexe -m pip install npsam==3.2.3 -i https://mirrors.aliyun.com/pypi/simple
    if ($LASTEXITCODE -ne 0) { Fail "错误：npsam 安装失败" }
}

# ---- 4. 下载模型权重 ----
Write-Host "[3/4] 检查模型权重 ..."
$npDir = Join-Path (Join-Path $scriptDir ".venv\Lib\site-packages\npsam") ""
$fastPt = Join-Path $npDir "FastSAM.pt"
$basePth = Join-Path $npDir "sam_vit_b_01ec64.pth"

if (-not (Test-Path $fastPt)) {
    Write-Host "      下载 FastSAM 权重（约 144 MB，快速模式需要）..."
    & curl.exe -L --retry 5 -o $fastPt "https://ghproxy.net/https://github.com/ultralytics/assets/releases/download/v8.3.0/FastSAM-x.pt"
    if ($LASTEXITCODE -ne 0) { Fail "提示：FastSAM 权重下载失败，可手动下载后放到 $fastPt`n  备用地址: https://osf.io/download/p7kmb/" }
} else {
    Write-Host "      FastSAM 权重已存在"
}

if (-not (Test-Path $basePth)) {
    Write-Host "      下载 SAM vit_b 权重（约 366 MB，高精度模式需要）..."
    & curl.exe -L --retry 5 -o $basePth "https://dl.fbaipublicfiles.com/segment_anything/sam_vit_b_01ec64.pth"
    if ($LASTEXITCODE -ne 0) { Fail "提示：SAM 权重下载失败，可手动下载后放到 $basePth`n  备用地址: https://osf.io/download/k6ce8/" }
} else {
    Write-Host "      SAM vit_b 权重已存在"
}

# ---- 5. 验证 ----
Write-Host "[4/4] 验证安装 ..."
& $pyexe -c "import npsam; print('npsam import OK')"
if ($LASTEXITCODE -ne 0) { Fail "错误：npsam 导入失败，请查看上面的报错信息" }

Write-Host ""
Write-Host "=========================================="
Write-Host "   环境安装完成！现在可以运行 粒径分析.bat"
Write-Host "=========================================="
