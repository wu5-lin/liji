# -*- coding: utf-8 -*-
"""端到端 smoke 测试：batch_analyze CLI 与 figure_panels 主流程真跑一遍。

合成图（暗背景 + 亮圆盘 + 白色标尺条）→ 跑完整导出管线 → 断言产物齐全、
CSV 带溯源头部且可被 read_result_csv 读回。防止入口脚本改动把流程弄断。
"""
import sys

import cv2
import numpy as np
import pytest
from PIL import Image

import batch_analyze as ba
import figure_panels as fp
import particle_analysis_cv as cv
from provenance import read_result_csv

BG = 60       # 背景灰度（< dark_thr=60 不会被当成黑色分隔沟道）
PARTICLE = 200  # 颗粒灰度（< bright_thr=232 不会干扰标尺白板检测）
BAR = 255     # 标尺白板灰度（饱和平台）


def _draw_particles(img, rng, centers, r_range=(12, 20)):
    for (cy, cx) in centers:
        r = rng.randint(r_range[0], r_range[1] + 1)
        cv2.circle(img, (cx, cy), r, PARTICLE, -1)


def _make_single_image(path, seed=7):
    """合成单张 SEM 风格图：暗背景 + 8 个亮圆盘（不触边）。"""
    rng = np.random.RandomState(seed)
    img = np.full((480, 640), BG, np.uint8)
    centers = [(120, 100), (120, 300), (120, 500),
               (300, 100), (300, 300), (300, 500),
               (420, 200), (420, 420)]
    _draw_particles(img, rng, centers)
    Image.fromarray(img).save(path)
    return img


# ==========================================================================
# batch_analyze CLI 全流程
# ==========================================================================
def test_batch_analyze_end_to_end(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "imgs"
    folder.mkdir()
    _make_single_image(folder / "a.png", seed=7)
    _make_single_image(folder / "b.png", seed=8)

    monkeypatch.setattr(ba, "CONFIG_PATH", tmp_path / "cfg.json")
    monkeypatch.setattr(sys, "argv", [
        "batch_analyze.py", str(folder),
        "--scaling", "0.1", "--max-d", "20", "--offset", "0",
    ])
    ba.main()  # 不应抛异常

    out = folder / "NP-SAM_results"
    # 产物齐全（含投稿级 PDF 矢量 / TIFF 位图副本）
    assert (out / "summary_stats.csv").is_file()
    assert (out / "combined_figure.png").is_file()
    assert (out / "combined_figure.pdf").is_file()
    assert (out / "combined_sem_figure.png").is_file()
    assert (out / "combined_sem_figure.pdf").is_file()
    assert (out / "combined_sem_figure.tiff").is_file()
    for stem in ("a", "b"):
        csv_path = out / "data" / f"{stem}.csv"
        assert csv_path.is_file(), f"缺少 {csv_path}"
        assert (out / "data" / f"{stem}.npz").is_file()
        assert (out / "original" / f"{stem}.png").is_file()
        assert (out / "overlay" / f"{stem}.png").is_file()
        assert (out / "histogram" / f"{stem}.png").is_file()
        # CSV 带溯源头部
        head = csv_path.read_text(encoding="utf-8-sig").splitlines()
        assert any("liji-provenance" in l for l in head)
        assert any("mode: batch_folder" in l for l in head)
        assert any("source_image" in l for l in head)
        # 可读回且识别到颗粒
        df = read_result_csv(csv_path)
        assert len(df) >= 6
        assert df["equivalent_diameter_area"].between(1.0, 8.0).all()
        # 压缩存储的紧凑 NPZ 能还原出与 CSV 行数一致的掩膜栈
        masks = cv.load_masks_npz(out / "data" / f"{stem}.npz")
        assert masks.shape[0] == len(df)
    # 记住的配置写到 tmp（不污染真实 batch_config.json）
    assert (tmp_path / "cfg.json").is_file()


def test_batch_analyze_cleans_only_known_artifacts(tmp_path, monkeypatch):
    """结果目录里用户自放文件不被清理，旧的本工具产物会被清理。"""
    folder = tmp_path / "imgs"
    folder.mkdir()
    _make_single_image(folder / "a.png", seed=7)
    out = folder / "NP-SAM_results"
    (out / "data").mkdir(parents=True)
    (out / "data" / "stale.csv").write_text("x", encoding="utf-8")
    keep_me = out / "my_notes.txt"
    keep_me.write_text("用户自己的文件", encoding="utf-8")

    monkeypatch.setattr(ba, "CONFIG_PATH", tmp_path / "cfg.json")
    monkeypatch.setattr(sys, "argv", [
        "batch_analyze.py", str(folder),
        "--scaling", "0.1", "--max-d", "20",
    ])
    ba.main()

    assert not (out / "data" / "stale.csv").is_file()  # 旧产物被清
    assert keep_me.read_text(encoding="utf-8") == "用户自己的文件"


# ==========================================================================
# figure_panels（2×2 白分隔组合图 + 逐 panel 自动标定）全流程
# ==========================================================================
def _make_composite(path):
    """840×840 白底组合图：4 个 400×400 panel（暗背景 + 圆盘 + 底部白色标尺条）。

    标尺条宽 120px（> min_run=80）、灰度 255（> bright_thr=232）、
    背景对比度 195（> min_contrast=40），满足 detect_scalebar_auto。"""
    rng = np.random.RandomState(42)
    canvas = np.full((840, 840), 255, np.uint8)  # 白底 = 分隔条
    for r0 in (0, 440):
        for c0 in (0, 440):
            panel = np.full((400, 400), BG, np.uint8)
            centers = [(110, 90), (110, 200), (110, 310),
                       (230, 90), (230, 200), (230, 310)]
            _draw_particles(panel, rng, centers)
            panel[355:365, 140:260] = BAR  # 标尺白板（bar=20um → 0.1667 um/px）
            canvas[r0:r0 + 400, c0:c0 + 400] = panel
    Image.fromarray(canvas).save(path)


def test_figure_panels_end_to_end(tmp_path):
    img_path = tmp_path / "composite.png"
    _make_composite(img_path)

    out_dir = tmp_path / "fig_results"
    fp.analyze_figure(img_path, bar_um=20.0,
                      min_d=0.5, max_d=20.0,
                      out_dir=out_dir, cols=2)

    # 4 个 panel 的 CSV 全部产出，溯源含 panel_index 与自动标定信息
    csvs = sorted((out_dir / "data").glob("composite_p*.csv"))
    assert len(csvs) == 4
    for p in csvs:
        head = p.read_text(encoding="utf-8-sig").splitlines()
        assert any("liji-provenance" in l for l in head)
        assert any("mode: figure_panels" in l for l in head)
        assert any(l.startswith("# panel_index:") for l in head)
        assert any(l.startswith("# bar_width_px:") for l in head)
        df = read_result_csv(p)
        assert len(df) >= 5
        # 标尺 120px 对应 20um → scaling≈0.1667；r=12~20px → D≈4~6.7um
        assert df["equivalent_diameter_area"].between(2.0, 9.0).all()
    assert (out_dir / "summary_stats.csv").is_file()
    assert (out_dir / "combined_histograms.png").is_file()
    assert (out_dir / "combined_sem_figure.png").is_file()


def test_figure_panels_scalebar_width_accuracy(tmp_path):
    """自动标定精度：合成标尺宽 120px、物理 20um → scaling 应接近 1/6 um/px。"""
    img_path = tmp_path / "composite.png"
    _make_composite(img_path)
    from select_scalebar import detect_scalebar_auto
    import particle_analysis_cv as cv
    from PIL import Image as _Image
    gray = np.array(_Image.open(img_path).convert("L"))
    panel = gray[0:400, 0:400]
    bar = detect_scalebar_auto(panel)
    assert bar is not None
    # 半高插值定边：宽 120px 误差应 < 1px（<1%）
    assert abs(bar["width_px"] - 120.0) < 1.0
    scaling = 20.0 / bar["width_px"]
    assert abs(scaling - 1 / 6) < 0.002
