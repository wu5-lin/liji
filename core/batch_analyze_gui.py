# -*- coding: utf-8 -*-
"""
批量粒径分析 —— 图形界面版（可切换查看不同图片、实时调参、点击剔除误检颗粒）

流程：
  1. 文本输入文件夹、统一比例尺（带校验）、最大粒径
  2. 组合电镜图自动切分为子图（黑色分隔沟道检测）
  3. GUI：左侧当前图标注预览，右侧粒径直方图（含 log-normal 拟合），
     底部滑块（阈值偏移 / 最小 / 最大粒径）+ 勾选（分水岭 / 反转 / 自适应 / 去边缘）
  4. 预览图上【左键点击】剔除误检颗粒（标尺、文字、污渍等），【右键】撤销
  5. “上一张 / 下一张”切换；“应用并导出全部”用统一参数导出：
      每张图 *_original.png / *_overlay.png（标注图）/ *_size_histogram.png（SCI 风格）/ *.csv / *.npz
      combined_figure.png（SCI 组合直方图）、combined_sem_figure.png（组合标注电镜图）、summary_stats.csv

用法:
  python batch_analyze_gui.py [文件夹] [--scaling 0.187] [--max-d 20]
  （直接拖文件夹到 批量分析.bat 即可启动本界面）
"""
import sys
import argparse
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("QtAgg")  # GUI 程序，确实需要交互后端
import matplotlib.pyplot as plt
from matplotlib.widgets import Slider, CheckButtons, Button
from PIL import Image

import particle_analysis_cv as cv
from batch_analyze import get_inputs as cv_get_inputs
from sci_figures import setup_cjk_font

setup_cjk_font()


def apply_point_removals(df, keep, pts):
    """按质心位置剔除手动点击的颗粒（点击点落在质心附近，半径按粒径自适应）。
    预览（_apply_removals）与导出（_apply_worker）共用，保证所见即所得。"""
    if not pts or len(df) == 0:
        return df, keep
    cy = df["centroid-0"].values
    cx = df["centroid-1"].values
    dpx = df["equivalent_diameter_area_px"].values.astype(float)
    drop = np.zeros(len(df), dtype=bool)
    for (ry, rx) in pts:
        dist = np.hypot(cy - ry, cx - rx)
        r = np.maximum(10.0, 0.6 * dpx)
        hit = np.where(dist <= r)[0]
        if len(hit):
            drop[hit[np.argmin(dist[hit])]] = True  # 只剔除最近的一个
    if drop.any():
        keep = keep.copy()
        keep[df["mask_index"].values[drop].astype(int)] = False
        df = df[~drop].reset_index(drop=True)
    return df, keep


class BatchGUI:
    def __init__(self, folder, scaling, max_d):
        self.folder = Path(folder)
        self.scaling = scaling
        self.max_d = max_d

        # 收集图片（组合图自动切分为子图）
        from sci_figures import split_composite
        exts = ("*.png", "*.jpg", "*.jpeg", "*.tif", "*.tiff", "*.bmp")
        seen = set()
        files = []
        for ext in exts:
            for f in self.folder.glob(ext):
                if f not in seen:
                    seen.add(f)
                    files.append(f)
        files.sort(key=lambda x: x.name)
        if not files:
            print("该文件夹下未找到图片文件。")
            sys.exit(1)
        self.entries = []  # (stem, rgb, 源图路径, panel序号或None)
        for f in files:
            with Image.open(f) as im:
                rgb = np.array(im.convert("RGB"))
            panels = split_composite(rgb)
            if len(panels) > 1:
                print(f"组合图 {f.name}: 检测到 {len(panels)} 个子图，自动切分。")
                for i, (r0, r1, c0, c1) in enumerate(panels):
                    self.entries.append((f"{f.stem}_p{i + 1}",
                                         rgb[r0:r1, c0:c1].copy(), f, i + 1))
            else:
                self.entries.append((f.stem, rgb, f, None))

        self.idx = 0
        self.offset = 0
        self.min_d = 0.5
        self.watershed = True
        self.adaptive = False
        self.drop_border = True  # 剔除接触边缘的截断颗粒（统计更准）

        # 独立调参：勾选“仅调当前图”后，参数改动只对当前图生效（覆盖全局）
        self.independent = False
        self.per_image = {}  # idx -> {key: value} 覆盖参数

        # 手动剔除：每张图记录点击坐标 (row, col)，按位置匹配颗粒（重分割后仍有效）
        self.removed = {}  # idx -> [(row, col), ...]

        # 缓存：灰度+预处理按图缓存；分割结果按参数组合缓存（拖滑块不卡）
        self._img_cache = {}   # idx -> (gray, prep)
        self._seg_cache = {}   # (idx,offset,invert,adaptive,watershed) -> (gray, labels)

        # 电镜晶粒一般为亮色：默认亮色前景；暗颗粒图勾选“反转前景”
        self.invert = False

        self.results_dir = self.folder / "NP-SAM_results"
        self.results_dir.mkdir(parents=True, exist_ok=True)
        # 只清理本工具已知产物，避免误删用户放在该目录里的其他文件
        import shutil
        for name in ("data", "original", "overlay", "histogram"):
            shutil.rmtree(self.results_dir / name, ignore_errors=True)
        for name in ("summary_stats.csv",
                     "combined_figure.png", "combined_figure.pdf",
                     "combined_sem_figure.png", "combined_sem_figure.pdf",
                     "combined_sem_figure.tiff"):
            try:
                (self.results_dir / name).unlink()
            except (FileNotFoundError, OSError):
                pass

        self._build_fig()

    # ---------- 参数读写（统一入口，支持“仅调当前图”）----------

    def _get_param(self, key, i=None):
        i = self.idx if i is None else i
        if self.independent and i in self.per_image \
                and key in self.per_image[i]:
            return self.per_image[i][key]
        return getattr(self, key)

    def _set_param(self, key, value):
        if self.independent:
            ov = self.per_image.setdefault(self.idx, {})
            if value == getattr(self, key):
                ov.pop(key, None)  # 与全局一致时不留覆盖
                if not ov:
                    self.per_image.pop(self.idx, None)
            else:
                ov[key] = value
        else:
            setattr(self, key, value)

    # ---------- 计算当前图 ----------

    def _load(self, i):
        """按图缓存灰度图与预处理结果，避免每次重绘都读盘"""
        if i not in self._img_cache:
            gray = cv.to_grayscale(self.entries[i][1])
            self._img_cache[i] = (gray, cv.preprocess(gray))
        return self._img_cache[i]

    def _invert_for(self, i, gray):
        return bool(self._get_param("invert", i))

    def _seg_key(self, i=None):
        i = self.idx if i is None else i
        return (i, self._get_param("offset", i), self._get_param("invert", i),
                self._get_param("adaptive", i),
                self._get_param("watershed", i), self.independent,
                bool(self.per_image.get(i)))

    def _get_seg(self, i=None):
        """分割结果按参数组合缓存"""
        key = self._seg_key(i)
        hit = self._seg_cache.get(key)
        if hit is not None:
            return hit
        idx = self.idx if i is None else i
        gray, prep = self._load(idx)
        inv = self._invert_for(idx, gray)
        mask = cv.binary_mask(prep, offset=self._get_param("offset", idx),
                              use_adaptive=self._get_param("adaptive", idx),
                              invert=inv)
        labels = cv.split_connected(
            mask, use_watershed=self._get_param("watershed", idx),
            fill_holes=not self._get_param("adaptive", idx))
        res = (gray, labels)
        if len(self._seg_cache) > 32:
            self._seg_cache.clear()
        self._seg_cache[key] = res
        return res

    def _analyze_current(self, gray, labels):
        df, keep = cv.analyze(gray, labels, self.scaling,
                              self._get_param("min_d"),
                              self._get_param("max_d"),
                              drop_border=self._get_param("drop_border"),
                              gray=gray)
        df, keep = self._apply_removals(df, keep)
        return df, keep

    def _apply_removals(self, df, keep):
        """剔除手动点击的颗粒（与导出口径一致，见 apply_point_removals）"""
        return apply_point_removals(df, keep, self.removed.get(self.idx, []))

    def compute(self):
        gray, labels = self._get_seg()
        df, keep = self._analyze_current(gray, labels)
        return gray, labels, df, keep

    # ---------- 绘图 ----------
    def _build_fig(self):
        self.fig = plt.figure(figsize=(13, 8))
        self.ax_img = self.fig.add_axes([0.04, 0.32, 0.44, 0.60])
        self.ax_hist = self.fig.add_axes([0.54, 0.42, 0.42, 0.50])
        self.ax_info = self.fig.add_axes([0.54, 0.06, 0.42, 0.32])
        self.ax_info.axis("off")

        # 滑块
        self.ax_off = self.fig.add_axes([0.04, 0.22, 0.34, 0.03])
        self.s_off = Slider(self.ax_off, "阈值偏移", -60, 60, valinit=0, valstep=1)
        self.ax_mind = self.fig.add_axes([0.04, 0.16, 0.34, 0.03])
        self.s_mind = Slider(self.ax_mind, "最小粒径(um)", 0, 20, valinit=0.5, valstep=0.1)
        self.ax_maxd = self.fig.add_axes([0.04, 0.10, 0.34, 0.03])
        self.s_maxd = Slider(self.ax_maxd, "最大粒径(um)", 1, 200, valinit=self.max_d, valstep=1)

        # 勾选
        self.ax_ws = self.fig.add_axes([0.46, 0.22, 0.16, 0.03])
        self.cb_ws = CheckButtons(self.ax_ws, ["分水岭"], [self.watershed])
        self.ax_inv = self.fig.add_axes([0.64, 0.22, 0.16, 0.03])
        self.cb_inv = CheckButtons(self.ax_inv, ["反转前景(暗颗粒)"], [self.invert])
        self.ax_adp = self.fig.add_axes([0.82, 0.22, 0.16, 0.03])
        self.cb_adp = CheckButtons(self.ax_adp, ["自适应阈值"], [self.adaptive])
        self.ax_brd = self.fig.add_axes([0.64, 0.18, 0.20, 0.03])
        self.cb_brd = CheckButtons(self.ax_brd, ["去除边缘颗粒"], [self.drop_border])
        self.ax_ind = self.fig.add_axes([0.46, 0.18, 0.16, 0.03])
        self.cb_ind = CheckButtons(self.ax_ind, ["仅调当前图"], [self.independent])

        # 按钮
        self.ax_prev = self.fig.add_axes([0.46, 0.14, 0.10, 0.04])
        self.b_prev = Button(self.ax_prev, "上一张")
        self.ax_next = self.fig.add_axes([0.58, 0.14, 0.10, 0.04])
        self.b_next = Button(self.ax_next, "下一张")
        self.ax_undo = self.fig.add_axes([0.46, 0.09, 0.10, 0.04])
        self.b_undo = Button(self.ax_undo, "撤销剔除")
        self.ax_clear = self.fig.add_axes([0.58, 0.09, 0.10, 0.04])
        self.b_clear = Button(self.ax_clear, "恢复全部")
        self.ax_apply = self.fig.add_axes([0.70, 0.14, 0.22, 0.04])
        self.b_apply = Button(self.ax_apply, "应用并导出全部")
        self.ax_single = self.fig.add_axes([0.70, 0.09, 0.22, 0.04])
        self.b_single = Button(self.ax_single, "仅导出当前图")

        # 防抖：拖动阈值滑块时停顿 250ms 才重新分割
        self._timer = self.fig.canvas.new_timer(interval=250)
        self._timer.single_shot = True
        self._timer.add_callback(lambda: self._redraw())

        self.s_off.on_changed(self._on_offslider)
        self.s_mind.on_changed(self._on_size)
        self.s_maxd.on_changed(self._on_size)
        self.cb_ws.on_clicked(self._on_check)
        self.cb_inv.on_clicked(self._on_check)
        self.cb_adp.on_clicked(self._on_check)
        self.cb_brd.on_clicked(lambda _: self._toggle_border())
        self.cb_ind.on_clicked(lambda _: self._toggle_independent())
        self.b_prev.on_clicked(self._on_prev)
        self.b_next.on_clicked(self._on_next)
        self.b_undo.on_clicked(self._on_undo)
        self.b_clear.on_clicked(self._on_clear)
        self.b_apply.on_clicked(self._on_apply)
        self.b_single.on_clicked(lambda _: self._on_apply(None, only=self.idx))

        # 点击剔除：左键剔除最近颗粒，右键撤销
        self.fig.canvas.mpl_connect("button_press_event", self._on_click)

        self._redraw()
        plt.show()

    def _sync_checks(self):
        prev_inv = self._get_param("invert")
        self._set_param("watershed", self.cb_ws.get_status()[0])
        self._set_param("invert", self.cb_inv.get_status()[0])
        self._set_param("adaptive", self.cb_adp.get_status()[0])
        if prev_inv != self._get_param("invert"):
            self._seg_cache.clear()  # 反转值变化，分割缓存失效

    def _on_check(self, _=None):
        self._sync_checks()
        self._redraw()

    def _sync_widgets(self):
        """把控件显示同步为当前图的生效参数（set_val/set_active 会触发回调）"""
        self.s_off.set_val(self._get_param("offset"))
        self.s_mind.set_val(self._get_param("min_d"))
        self.s_maxd.set_val(self._get_param("max_d"))
        for cb, key in ((self.cb_ws, "watershed"), (self.cb_adp, "adaptive"),
                        (self.cb_brd, "drop_border")):
            if bool(self._get_param(key)) != cb.get_status()[0]:
                cb.set_active(0)
        inv = self._get_param("invert")
        if bool(inv) != self.cb_inv.get_status()[0]:
            self.cb_inv.set_active(0)

    def _toggle_independent(self):
        self.independent = self.cb_ind.get_status()[0]
        if self.independent:
            print("独立调参：当前改动只对当前图生效；导出时该图使用自己的参数。")
        self._sync_widgets()
        self._redraw()

    def _on_click(self, ev):
        if ev.inaxes is not self.ax_img or ev.xdata is None:
            return
        gray, labels = self._get_seg()
        r, c = int(round(ev.ydata)), int(round(ev.xdata))
        h, w = labels.shape
        if not (0 <= r < h and 0 <= c < w):
            return
        if ev.button == 1:  # 左键：剔除点击处颗粒
            lbl = labels[r, c]
            if lbl == 0:
                return
            ys, xs = np.where(labels == lbl)
            self.removed.setdefault(self.idx, []).append(
                (float(ys.mean()), float(xs.mean())))
            self._redraw()
        elif ev.button == 3:  # 右键：撤销最近一次剔除
            self._on_undo()

    def _on_undo(self, _=None):
        pts = self.removed.get(self.idx, [])
        if pts:
            pts.pop()
            self._redraw()

    def _on_clear(self, _=None):
        if self.removed.get(self.idx):
            self.removed[self.idx] = []
            self._redraw()

    def _on_offslider(self, _=None):
        self._set_param("offset", int(self.s_off.val))
        # 防抖：停顿后才重新分割
        t = self._timer
        if t.running:
            t.stop()
        t.start()

    def _on_size(self, _=None):
        """粒径滑块只影响过滤：分割有缓存时即时重绘，否则走防抖全刷"""
        self._set_param("min_d", float(self.s_mind.val))
        self._set_param("max_d", float(self.s_maxd.val))
        if self._seg_key() in self._seg_cache:
            gray, labels = self._seg_cache[self._seg_key()]
            df, keep = self._analyze_current(gray, labels)
            self._paint(gray, labels, df, keep)
        else:
            self._on_offslider()

    def _toggle_border(self):
        self._set_param("drop_border", self.cb_brd.get_status()[0])
        self._on_size()

    def _redraw(self, _=None):
        try:
            gray, labels, df, keep = self.compute()
        except Exception as e:
            self.ax_img.clear()
            self.ax_img.text(0.5, 0.5, f"处理出错: {e}", ha="center")
            self.fig.canvas.draw_idle()
            return
        self._paint(gray, labels, df, keep)

    def _on_prev(self, _=None):
        self.idx = (self.idx - 1) % len(self.entries)
        if self.independent:
            self._sync_widgets()
        self._redraw()

    def _on_next(self, _=None):
        self.idx = (self.idx + 1) % len(self.entries)
        if self.independent:
            self._sync_widgets()
        self._redraw()

    def _paint(self, gray, labels, df, keep):
        n = int(keep.sum())
        # 标注预览（轮廓线，与导出一致）
        try:
            from sci_figures import annotate_overlay
            keep_ids = (np.where(keep)[0] + 1).astype(int)
            ann = annotate_overlay(gray, labels, keep_ids)
        except Exception:
            ann = gray
        self.ax_img.clear()
        self.ax_img.imshow(ann, cmap="gray")
        n_rm = len(self.removed.get(self.idx, []))
        mark = " *" if self.idx in self.per_image else ""
        tip = "  左键剔除误检 / 右键撤销" if n_rm == 0 else f"  已剔除 {n_rm} 个"
        self.ax_img.set_title(f"{self.entries[self.idx][0]}{mark}  "
                              f"[{self.idx+1}/{len(self.entries)}]  颗粒: {n}{tip}",
                              fontsize=10)
        self.ax_img.axis("off")

        # 直方图（SCI 风格）
        self.ax_hist.clear()
        from sci_figures import pub_histogram
        if len(df) > 0:
            d = df["equivalent_diameter_area"].values.astype(float)
            pub_histogram(self.ax_hist, d)
        else:
            self.ax_hist.text(0.5, 0.5, "未识别到颗粒", ha="center",
                              transform=self.ax_hist.transAxes)
        plt.setp(self.ax_hist, xlabel="Equivalent diameter (um)")

        # 信息文本
        self.ax_info.clear()
        if len(df) > 0:
            d = df["equivalent_diameter_area"]
            txt = (f"当前: {self.entries[self.idx][0]}\n"
                   f"颗粒数: {len(d)}\n"
                   f"D50: {d.median():.3f} um    D10: {d.quantile(0.1):.3f}    D90: {d.quantile(0.9):.3f}\n"
                   f"平均: {d.mean():.3f} um    CV: {d.std()/d.mean()*100:.1f}%\n"
                   f"最大: {d.max():.3f} um")
        else:
            txt = f"当前: {self.entries[self.idx][0]}\n未识别到颗粒（可调整阈值偏移/反转）"
        self.ax_info.text(0.02, 0.98, txt, transform=self.ax_info.transAxes,
                          va="top", ha="left", fontsize=10,
                          bbox=dict(boxstyle="round,pad=0.4", fc="#FFF7E6", ec="#CCCCCC"))
        self.fig.canvas.draw_idle()

    def _on_apply(self, _=None, only=None):
        """后台线程导出（界面不卡顿）：进度经队列回传，主线程定时器轮询刷新
        only=None 导出全部；only=idx 仅导出当前图（不更新汇总/组合图）"""
        import threading
        import queue as _queue

        if getattr(self, "_applying", False):
            return
        self._applying = True
        self.b_apply.label.set_text("处理中...")
        self.b_single.label.set_text("处理中..." if only is not None
                                     else "仅导出当前图")
        self._q = _queue.Queue()

        t = threading.Thread(target=self._apply_worker, args=(self._q, only),
                             daemon=True)
        t.start()
        self._apply_thread = t

        if not hasattr(self, "_poll_timer"):
            self._poll_timer = self.fig.canvas.new_timer(interval=120)
            self._poll_timer.add_callback(self._poll_queue)
        self._poll_timer.start()

    def _apply_worker(self, q, only=None):
        """重活全在工作线程：只做计算与文件导出，绝不触碰 GUI 对象"""
        import json as _json

        # 参数快照（导出期间用户改动滑块不影响本次结果）
        snap = dict(scaling=self.scaling, offset=self.offset,
                    min_d=self.min_d, max_d=self.max_d,
                    invert=self.invert, adaptive=self.adaptive,
                    watershed=self.watershed, drop_border=self.drop_border,
                    independent=self.independent,
                    per_image={k: dict(v) for k, v in self.per_image.items()},
                    removed={k: list(v) for k, v in self.removed.items()})
        entries = self.entries

        def eff(key, k, ov):
            # 该图的生效参数：独立覆盖优先，否则全局
            return ov.get(key, snap[key])

        datas = []   # (stem, 粒径数组)
        anns = []    # (stem, 标注图 RGB)
        total = len(entries)
        for k, (stem, rgb, src_path, panel_idx) in enumerate(entries):
            if only is not None and k != only:
                continue
            ov = snap["per_image"].get(k, {}) if snap["independent"] else {}
            tag = " [独立参数]" if ov else ""
            q.put(("prog", f"处理中 {k+1}/{total}: {stem}{tag} ..."))
            try:
                gray, prep = self._load(k)
                inv = bool(eff("invert", k, ov))
                mask = cv.binary_mask(prep, offset=eff("offset", k, ov),
                                      use_adaptive=eff("adaptive", k, ov),
                                      invert=inv)
                labels = cv.split_connected(
                    mask, use_watershed=eff("watershed", k, ov),
                    fill_holes=not eff("adaptive", k, ov))
                # 单次 regionprops：先取全部候选（不设上限、不剔边缘），再本地按
                # max_d 与边缘规则过滤（与 batch_analyze CLI 口径一致）
                df_all, _ = cv.analyze(gray, labels, snap["scaling"],
                                       eff("min_d", k, ov), 1e9,
                                       drop_border=False, gray=gray)
                sel = df_all["equivalent_diameter_area"] <= eff("max_d", k, ov)
                if eff("drop_border", k, ov) and len(df_all):
                    sel &= ~df_all["touches_border"].astype(bool)
                df = df_all[sel].reset_index(drop=True)
                keep = np.zeros(int(labels.max()), dtype=bool)
                if len(df):
                    keep[df["mask_index"].to_numpy()] = True
                # 应用手动剔除（按质心位置匹配，与预览口径一致）
                df, keep = apply_point_removals(df, keep,
                                                snap["removed"].get(k, []))
                if len(df) == 0:
                    if len(df_all) > 0:
                        q.put(("log", f"[警告] {stem}: 分割 {len(df_all)} 个但全被"
                               f"粒径/边缘过滤（最大 {eff('max_d', k, ov)} um），"
                               f"可能比例尺偏大。"))
                    else:
                        q.put(("log", f"[警告] {stem}: 未识别到颗粒，跳过。"))
                    continue
                # 溯源元数据（与 CLI 导出同口径：源图/标定/全部分割参数）
                from provenance import build_meta
                extra = {"entry": stem}
                if panel_idx is not None:
                    extra["panel_index"] = panel_idx
                meta = build_meta(image_path=src_path,
                                  scaling=snap["scaling"], params={
                    "mode": "batch_gui",
                    "offset": eff("offset", k, ov),
                    "min_d_um": eff("min_d", k, ov),
                    "max_d_um": eff("max_d", k, ov),
                    "watershed": eff("watershed", k, ov),
                    "invert": inv,
                    "adaptive": bool(eff("adaptive", k, ov)),
                    "drop_border": bool(eff("drop_border", k, ov)),
                    "n_manual_removals": len(snap["removed"].get(k, [])),
                }, extra=extra)
                cv.export_results(self.results_dir, stem, gray, labels, df,
                                  keep, meta=meta)
                d = df["equivalent_diameter_area"].values.astype(float)
                datas.append((stem, d))
                try:
                    from sci_figures import annotate_overlay
                    keep_ids = (np.where(keep)[0] + 1).astype(int)
                    anns.append((stem, annotate_overlay(gray, labels, keep_ids)))
                except Exception:
                    pass
            except Exception as e:
                q.put(("log", f"[错误] {stem}: {e}"))

        msg = ""
        if datas:
            from sci_figures import make_summary_table
            if only is None:
                from sci_figures import (make_combined_histograms,
                                         make_combined_annotated)
                sumdf = make_summary_table(
                    datas, self.results_dir / "summary_stats.csv")
                q.put(("table", sumdf.to_string(index=False)))
                try:
                    make_combined_histograms(
                        datas, self.results_dir / "combined_figure.png",
                        cols=2)
                except Exception as e:
                    q.put(("log", f"[警告] 组合直方图生成失败: {e}"))
                if anns:
                    try:
                        make_combined_annotated(
                            anns, self.results_dir / "combined_sem_figure.png",
                            cols=2)
                    except Exception as e:
                        q.put(("log", f"[警告] 组合标注图生成失败: {e}"))
                # 记住比例尺（仅成功时）
                try:
                    cfg = {}
                    cp = Path(__file__).resolve().parent / "batch_config.json"
                    if cp.exists():
                        cfg = _json.loads(cp.read_text(encoding="utf-8"))
                    cfg["scaling"] = snap["scaling"]
                    cfg["max_d"] = snap["max_d"]
                    cp.write_text(_json.dumps(cfg, ensure_ascii=False, indent=2),
                                  encoding="utf-8")
                except Exception:
                    pass
                msg = (f"完成！共处理 {len(datas)}/{total} 个对象。\n"
                       f"结果在: {self.results_dir}\n"
                       f"  original/ overlay/ histogram/ data/\n"
                       f"  + combined_figure.png / combined_sem_figure.png")
            else:
                stem_done = datas[0][0]
                msg = (f"已导出当前图: {stem_done}\n"
                       f"（original/ overlay/ histogram/ data/ 已更新）\n"
                       f"汇总表与组合图未变动，如需更新请点“应用并导出全部”。")
        else:
            msg = "没有成功处理的图片，请调整参数后重试。"
        q.put(("done", msg))

    def _poll_queue(self):
        """主线程定时器：消费工作线程的进度/结果消息并刷新界面"""
        import queue as _queue
        q = getattr(self, "_q", None)
        if q is None:
            self._poll_timer.stop()
            return
        done_msg = None
        try:
            while True:
                item = q.get_nowait()
                kind, payload = item[0], item[1]
                if kind == "prog":
                    self.ax_info.clear()
                    self.ax_info.text(0.02, 0.98, payload,
                                      transform=self.ax_info.transAxes,
                                      va="top", fontsize=10)
                elif kind == "table":
                    print("\n========== 批量汇总 ==========")
                    print(payload)
                elif kind == "log":
                    print(payload)
                elif kind == "done":
                    done_msg = payload
        except _queue.Empty:
            pass
        if done_msg is not None:
            self._poll_timer.stop()
            self._applying = False
            self.b_apply.label.set_text("应用并导出全部")
            self.b_single.label.set_text("仅导出当前图")
            self.ax_info.clear()
            self.ax_info.text(0.02, 0.98, done_msg,
                              transform=self.ax_info.transAxes,
                              va="top", ha="left", fontsize=10,
                              bbox=dict(boxstyle="round,pad=0.4",
                                        fc="#E6F7E6", ec="#CCCCCC"))
        self.fig.canvas.draw_idle()


def main():
    parser = argparse.ArgumentParser(description="批量粒径分析（GUI）")
    parser.add_argument("folder", nargs="?", default=None)
    parser.add_argument("--scaling", default=None)
    parser.add_argument("--max-d", type=float, default=None)
    args = parser.parse_args()

    folder, scaling, max_d = cv_get_inputs(args)
    BatchGUI(folder, scaling, max_d)



if __name__ == "__main__":
    from batch_analyze import fix_stdio
    fix_stdio()
    main()
