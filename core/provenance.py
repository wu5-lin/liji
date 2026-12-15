# -*- coding: utf-8 -*-
"""结果溯源元数据（provenance）：

每份结果 CSV 头部自动嵌入 # 注释行，记录这次测量是怎么来的：
  - git commit（代码版本）+ 工作区是否含未提交改动（git_dirty）
  - 原图路径 + SHA-1（数据血缘：结果 ↔ 原始图一一对应）
  - 标定 um/px 与全部分割参数
  - 时间戳

论文可追溯性约定：任何一张进入论文的图/表，其 CSV 头部即可回答
"哪张原图、哪版代码、什么参数、什么标定"。

CSV 头部格式（# 开头，pandas/Excel/网页图表工具都可自动跳过）：
    # liji-provenance v1
    # tool: liji 阈值法粒径分析
    # git_commit: 989db8f
    ...

read_result_csv() 兼容读取新版（# 注释头）与旧版（3 行非 # 头）两种格式。
"""
import datetime
import hashlib
import json
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import pandas as pd

from liji_version import __version__

PROVENANCE_TAG = "liji-provenance v1"


@lru_cache(maxsize=1)
def _packaged_build():
    # A bundled app must never identify itself with the user's current repository.
    try:
        return json.loads((Path(sys._MEIPASS) / "build-info.json").read_text(encoding="utf-8"))
    except (AttributeError, OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def get_git_commit():
    """当前仓库的短 commit hash（代码版本）；失败返回 'unknown'。
    结果进程内缓存，批量处理多张图时不再反复 spawn git 子进程。"""
    if getattr(sys, "frozen", False):
        return _packaged_build().get("commit", "unknown")
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=Path(__file__).resolve().parent,
            capture_output=True, text=True, timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    except Exception:
        pass
    return "unknown"


@lru_cache(maxsize=1)
def get_git_dirty():
    """工作区是否有未提交的已跟踪改动：'clean' / 'dirty' / 'unknown'。

    只统计已跟踪文件（--untracked-files=no）：未跟踪的结果目录、图片
    不算代码变更，但算法源码有改动时 commit 不足以代表本次结果。"""
    if getattr(sys, "frozen", False):
        return _packaged_build().get("dirty", "unknown")
    try:
        r = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=no"],
            cwd=Path(__file__).resolve().parent,
            capture_output=True, text=True, timeout=10)
        if r.returncode == 0:
            return "dirty" if r.stdout.strip() else "clean"
    except Exception:
        pass
    return "unknown"


def sha1_of_file(path, chunk=1 << 20):
    """原图 SHA-1（数据血缘锚点）；文件不可读返回 'n/a'。"""
    try:
        h = hashlib.sha1()
        with open(path, "rb") as f:
            while True:
                b = f.read(chunk)
                if not b:
                    break
                h.update(b)
        return h.hexdigest()
    except Exception:
        return "n/a"


def build_meta(image_path=None, scaling=None, params=None, extra=None):
    """组装溯源元数据 dict（有序）。params 传分割参数字典。"""
    meta = {
        "tool": "liji 阈值法粒径分析",
        "liji_version": __version__,
        "git_commit": get_git_commit(),
        "git_dirty": get_git_dirty(),
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    if image_path:
        meta["source_image"] = str(image_path)
        meta["source_sha1"] = sha1_of_file(image_path)
    if scaling is not None:
        meta["scaling_um_per_px"] = scaling
    if params:
        meta.update(params)
    if extra:
        meta.update(extra)
    return meta


def write_csv_with_meta(df, path, meta):
    """把 DataFrame 写成带溯源头部的 CSV（UTF-8-SIG，Excel 友好）。"""
    lines = [f"# {PROVENANCE_TAG}"]
    lines += [f"# {k}: {v}" for k, v in meta.items()]
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        f.write("\n".join(lines) + "\n")
        df.to_csv(f, index=False)


def read_result_csv(path):
    """读取 liji 结果 CSV，自动跳过溯源头部。

    兼容两种格式：新版 # 注释头（任意行数）与旧版 3 行非 # 头
    （filepath/image_filepath/title）。以真正的表头行 mask_index 为界。"""
    skip = 0
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            if line.lstrip().startswith("mask_index"):
                break
            skip += 1
    return pd.read_csv(path, skiprows=skip)
