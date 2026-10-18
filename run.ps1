# -*- coding: utf-8 -*-
# SEM 粒径分析工具主逻辑（阈值法，由 粒径分析.bat 调用）
param([string]$ImageArg = "")

$ErrorActionPreference = "Stop"
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$pyexe = Join-Path $scriptDir ".venv\Scripts\python.exe"

# 预读取外部重定向的 stdin（自动化场景），键盘交互时为空
$script:stdinQueue = New-Object System.Collections.Queue
try { foreach ($_l in $input) { $script:stdinQueue.Enqueue([string]$_l) } } catch {}

function Prompt-Input([string]$prompt) {
    Write-Host $prompt -NoNewline
    if ($script:stdinQueue.Count -gt 0) {
        return [string]$script:stdinQueue.Dequeue()
    }
    if ([Console]::IsInputRedirected) {
        return $null
    }
    try {
        $line = $host.UI.ReadLine()
        if ($null -ne $line) { return $line }
    } catch {}
    try {
        return [Console]::In.ReadLine()
    } catch {
        return $null
    }
}

if (-not (Test-Path $pyexe)) {
    Write-Host "错误：未找到虚拟环境 Python (.venv\Scripts\python.exe)" -ForegroundColor Red
    Write-Host "请先创建虚拟环境并安装依赖："
    Write-Host "  python -m venv .venv"
    Write-Host "  .venv\Scripts\pip install -r requirements.txt"
    Read-Host "按回车键退出"
    exit 1
}

Write-Host "=========================================="
Write-Host "   SEM 图像粒径分析工具（阈值法）"
Write-Host "=========================================="
Write-Host ""

# 获取图片路径（支持拖拽）
$image = $ImageArg.Trim().Trim('"')
if ($image -eq "") {
    $image = (Prompt-Input "请输入图片路径（或将图片直接拖到本窗口后回车）").Trim().Trim('"')
}
if (-not (Test-Path -LiteralPath $image)) {
    Write-Host "错误：找不到图片 `"$image`"" -ForegroundColor Red
    exit 1
}
Write-Host "已选择图片：$image"
Write-Host ""

# 比例尺设置方式
Write-Host "比例尺设置方式："
Write-Host "  [1] 直接输入 um/px 数值"
Write-Host "  [2] 输入标尺物理长度 + 在图上框选标尺条（自动计算 um/px）"
$modeRaw = Prompt-Input "请输入 1 或 2（直接回车默认 1）"
$mode = if ($null -eq $modeRaw) { "" } else { $modeRaw.Trim() }

if ($mode -eq "2") {
    # ---- 方式 2：标尺长度 + 图上框选 ----
    $scaleLen = ""
    for ($tries = 0; $tries -lt 3; $tries++) {
        $raw = Prompt-Input "标尺条代表的物理长度（如 20μm、50 nm，直接回车默认 1μm）"
        if ($null -eq $raw) { break }
        $scaleLen = $raw.Trim()
        if ($scaleLen -eq "") { $scaleLen = "1"; break }
        if ($scaleLen -match '^[+-]?\d+(\.\d+)?(e[+-]?\d+)?') { break }
        Write-Host "输入无效（需要数字，可带 um/nm/mm 单位），请重新输入。" -ForegroundColor Yellow
    }
    if (-not ($scaleLen -match '^\d|^\.\d')) { $scaleLen = "1" }

    $outFile = Join-Path $env:TEMP "scalebar_$PID.txt"
    Write-Host "正在打开图片窗口：在图上按住鼠标左键，从标尺条一端拖到另一端（或框住标尺条）..."
    & $pyexe (Join-Path $scriptDir "core\select_scalebar.py") $image "--length" $scaleLen "--out" $outFile
    if (Test-Path $outFile) {
        $scaling = (Get-Content $outFile -Raw).Trim()
        Remove-Item $outFile -ErrorAction SilentlyContinue
        Write-Host "自动计算比例尺: $scaling um/px" -ForegroundColor Green
    } else {
        Write-Host "标定失败（未框选标尺条），使用默认比例尺 0.187 um/px" -ForegroundColor Yellow
        $scaling = "0.187"
    }
} else {
    # ---- 方式 1：直接输入数值 ----
    $scaling = ""
    for ($tries = 0; $tries -lt 3; $tries++) {
        $raw = Prompt-Input "请输入比例尺 um/px（直接回车默认 0.187，可带单位如 20μm）"
        if ($null -eq $raw) { break }
        $scaling = $raw.Trim()
        if ($scaling -eq "") { $scaling = "0.187"; break }
        if ($scaling -match '^([+-]?\d+(?:\.\d+)?(?:e[+-]?\d+)?)\s*(\S*)$') {
            $val = [double]$matches[1]
            $unit = $matches[2].ToLower()
            if ($unit.EndsWith("nm")) { $val = $val / 1000 }
            elseif ($unit.EndsWith("mm")) { $val = $val * 1000 }
            $scaling = $val
            break
        }
        Write-Host "输入无效（需要数字，可带 um/nm/mm 单位），请重新输入。" -ForegroundColor Yellow
    }
    if (-not ($scaling -is [double])) {
        Write-Host "未输入有效比例尺，使用默认值 0.187 um/px" -ForegroundColor Yellow
        $scaling = "0.187"
    }
}

Write-Host ""

# ===== 阈值法：交互调参窗口，关闭后导出 =====
Write-Host "正在打开阈值调参窗口："
Write-Host "  滑块：阈值偏移 / 最小粒径 / 最大粒径（排除标签标尺）"
Write-Host "  勾选：分水岭（分离粘连）/ 反转前景（暗色颗粒用）/ 自适应阈值（光照不均用）"
Write-Host "  调节到分割满意后直接关闭窗口，结果将自动保存。"
Write-Host ""
& $pyexe (Join-Path $scriptDir "core\particle_analysis_cv.py") $image --scaling $scaling
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "分析失败，请检查图片格式和参数。" -ForegroundColor Red
    exit 1
}
Write-Host ""
Write-Host "=========================================="
Write-Host "    分析完成！"
Write-Host "    结果保存在图片所在文件夹的 NP-SAM_results 目录"
Write-Host "    （含 CSV 数据表、分割叠加图、粒径分布图）"
Write-Host "=========================================="
exit 0
