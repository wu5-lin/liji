# -*- coding: utf-8 -*-
"""合成致密晶粒 SEM 图生成器（Voronoi + Lloyd 松弛），带 ground truth。

移植自网页端 .workbuddy/test-assets/gen_grain_sample.py，供 pytest 回归使用。
固定 seed 可复现；真值口径 = 完整 Voronoi cell（含晶界一半）的等效圆直径。
"""
import numpy as np
import cv2
from scipy.spatial import cKDTree

H, W = 600, 800
N_GRAINS = 160
UM_PER_PX = 0.025


def build_voronoi(rng):
    seeds = np.column_stack([rng.uniform(0, W, N_GRAINS),
                             rng.uniform(0, H, N_GRAINS)])
    yy, xx = np.mgrid[0:H, 0:W]
    pts = np.column_stack([xx.ravel(), yy.ravel()]).astype(np.float64)
    for _ in range(2):
        tree = cKDTree(seeds)
        _, idx = tree.query(pts)
        flat = idx.reshape(H, W).ravel()
        for i in range(N_GRAINS):
            m = flat == i
            if m.sum() > 0:
                seeds[i] = pts[m].mean(axis=0)
    tree = cKDTree(seeds)
    d, idx = tree.query(pts, k=2)
    return (d[:, 0].reshape(H, W), d[:, 1].reshape(H, W),
            idx[:, 0].reshape(H, W), xx, yy)


def render(rng, dist1, dist2, lab, xx, yy, hard=False, bmode="dark"):
    gap = dist2 - dist1
    boundary = gap < 3.0
    sigma_base = 12 if hard else 20
    base = np.clip(rng.normal(172, sigma_base, N_GRAINS), 112, 214)
    gx = rng.normal(0, 1.0, N_GRAINS)
    gy = rng.normal(0, 1.0, N_GRAINS)
    field = (gx[lab] * (xx - W / 2) / W * 14.0 + gy[lab] * (yy - H / 2) / H * 14.0)
    lowfreq = cv2.GaussianBlur(rng.normal(0, 9, (H, W)).astype(np.float32), (0, 0), 6.0)
    img = base[lab] + field + lowfreq
    if bmode == "bright":
        img[boundary] = 236.0 + rng.normal(0, 5, int(boundary.sum()))
    else:
        img[boundary] = 74.0 + rng.normal(0, 4, int(boundary.sum()))
    if hard:
        drop = (rng.random((H, W)) < 0.25) & boundary
        approx = cv2.medianBlur(np.clip(img, 0, 255).astype(np.uint8), 15).astype(np.float32)
        img[drop] = approx[drop]
    tri = cv2.dilate(boundary.astype(np.uint8), np.ones((3, 3), np.uint8))
    core = cv2.erode(boundary.astype(np.uint8), np.ones((5, 5), np.uint8))
    if core.sum() > 0:
        hot = (tri > 0) & (core == 0)
        img[hot] += rng.normal(-14, 6, int(hot.sum()))
    vig = 1.0 - 0.10 * (((xx - W / 2) / (W / 2)) ** 2
                        + ((yy - H / 2) / (H / 2)) ** 2) / 2
    img = img * vig
    img = img + rng.normal(0, 9.5 if hard else 6.5, (H, W))
    img = cv2.GaussianBlur(img, (0, 0), 0.7)
    img = np.clip(img, 0, 255).astype(np.uint8)
    return img, boundary


def ground_truth(lab, boundary):
    recs = []
    for i in range(N_GRAINS):
        m_full = (lab == i)
        cnts, _ = cv2.findContours(m_full.astype(np.uint8),
                                   cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        if not cnts:
            continue
        c = max(cnts, key=cv2.contourArea)
        area_full = float(cv2.contourArea(c))
        if area_full < 50:
            continue
        x, y, bw, bh = cv2.boundingRect(c)
        touches = (x <= 1 or y <= 1 or x + bw >= W - 1 or y + bh >= H - 1)
        recs.append({
            "id": i,
            "areaPx": round(area_full, 1),
            "equivD": round(2 * np.sqrt(area_full / np.pi), 2),
            "touchesBorder": bool(touches),
        })
    return recs


def generate(seed=20260911, hard=False, bmode="dark"):
    """生成合成晶粒图，返回 (img_gray, boundary, lab, truth_dict)。"""
    rng = np.random.default_rng(seed)
    dist1, dist2, lab, xx, yy = build_voronoi(rng)
    img, boundary = render(rng, dist1, dist2, lab, xx, yy, hard=hard, bmode=bmode)
    recs = ground_truth(lab, boundary)
    inner = [r for r in recs if not r["touchesBorder"]]
    truth = {
        "umPerPx": UM_PER_PX,
        "imageWH": [W, H],
        "nGrainsTotal": N_GRAINS,
        "nGrainsInner": len(inner),
        "innerEquivD_median": round(float(np.median([r["equivD"] for r in inner])), 3),
        "innerEquivD_mean": round(float(np.mean([r["equivD"] for r in inner])), 3),
        "innerAreaTotalPx": int(sum(r["areaPx"] for r in inner)),
    }
    return img, boundary, lab, truth
