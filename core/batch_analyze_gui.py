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
  python batch_analyze_gui.py [文件夹] [--scaling 0.187] [--max-d 20] [--cal-unc 1.5]
  （直接拖文件夹到 批量分析.bat 即可启动本界面）
"""
import sys
import argparse
from pathlib import Path

import numpy as np
import matplotlib
import matplotlib.pyplot as plt
from matplotlib.widgets import Slider, CheckButtons, Button

import particle_analysis_cv as cv
from batch_analyze import get_inputs, collect_entries, remember_inputs
from batch_output import RESULTS_NAME
from batch_pipeline import BatchSettings, apply_point_removals, run_batch
from sci_figures import setup_cjk_font


class BatchGUI:
    def __init__(self, folder, scaling, max_d, cal_unc=0.0):
        self.folder = Path(folder)
        self.scaling = scaling
        self.max_d = max_d
        self.cal_unc = cal_unc

        # 收集图片（组合图自动切分为子图）
        self.entries = collect_entries(self.folder)
        if not self.entries:
            print("该文件夹下未找到图片文件。")
            sys.exit(1)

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

        # 仅保留当前图的预处理、分割和形状测量结果，避免大图占用随调参次数增长。
        self._image_idx = None
        self._seg_key = None
        self._candidates = None
        self._visible = None
        self.invert = False
        self.results_dir = self.folder / RESULTS_NAME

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

    def _settings(self, i):
        """主线程读取控件状态，冻结该图的覆盖参数和手动剔除点。"""
        keys = ("min_d", "max_d", "offset", "invert", "adaptive", "watershed", "drop_border")
        return BatchSettings(
            self.scaling, cal_rel_unc=self.cal_unc / 100.0,
            removed=tuple(self.removed.get(i, ())),
            **{key: self._get_param(key, i) for key in keys})

    def compute(self):
        settings = self._settings(self.idx)
        if self._image_idx != self.idx:
            gray = cv.to_grayscale(self.entries[self.idx][1])
            self._prep = cv.preprocess(gray)
            self._gray = gray
            self._image_idx = self.idx
        key = (self.idx, settings.segmentation_key)
        if self._seg_key != key:
            self._labels = settings.segment(self._prep)
            self._seg_key = key
            self._candidates = None
        # 下限降低时需要找回先前跳过的小颗粒。调上限、边缘或剔除点只需重新筛选。
        if (self._candidates is None or settings.min_d < self._measured_min
                or settings.scaling != self._measured_scaling):
            self._candidates = settings.measure(self._gray, self._labels)
            self._measured_min = settings.min_d
            self._measured_scaling = settings.scaling
        df, keep, self._n_removed = settings.select(self._candidates, self._labels)
        return self._gray, self._labels, df, keep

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
        self.s_maxd = Slider(self.ax_maxd, "最大粒径(um)", min(1, self.max_d),
                             max(200, self.max_d), valinit=self.max_d, valstep=0.1)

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
        self._set_param("watershed", self.cb_ws.get_status()[0])
        self._set_param("invert", self.cb_inv.get_status()[0])
        self._set_param("adaptive", self.cb_adp.get_status()[0])

    def _on_check(self, _=None):
        if getattr(self, "_syncing", False):
            return
        self._sync_checks()
        self._redraw()

    def _sync_widgets(self):
        """把控件显示同步为当前图的生效参数（屏蔽回调，避免级联重绘与误覆盖）。"""
        self._syncing = True
        try:
            self.s_off.set_val(self._get_param("offset"))
            self.s_mind.set_val(self._get_param("min_d"))
            self.s_maxd.set_val(self._get_param("max_d"))
            for cb, key in ((self.cb_ws, "watershed"), (self.cb_adp, "adaptive"),
                            (self.cb_brd, "drop_border"), (self.cb_inv, "invert")):
                if bool(self._get_param(key)) != cb.get_status()[0]:
                    cb.set_active(0)
        finally:
            self._syncing = False

    def _toggle_independent(self):
        self.independent = self.cb_ind.get_status()[0]
        if self.independent:
            print("独立调参：当前改动只对当前图生效；导出时该图使用自己的参数。")
        self._sync_widgets()
        self._redraw()

    def _on_click(self, ev):
        if ev.inaxes is not self.ax_img or ev.xdata is None or ev.ydata is None:
            return
        if ev.button == 3:
            self._on_undo()
            return
        if ev.button != 1 or self._visible is None:
            return
        labels, df = self._visible
        r, c = int(round(ev.ydata)), int(round(ev.xdata))
        h, w = labels.shape
        if not (0 <= r < h and 0 <= c < w) or df.empty:
            return
        # 只允许点击仍显示的颗粒，直接复用测量质心，不再为一次点击扫描整张图。
        hit = df[df["mask_index"] == labels[r, c] - 1]
        if not hit.empty:
            row = hit.iloc[0]
            self.removed.setdefault(self.idx, []).append(
                (float(row["centroid-0"]), float(row["centroid-1"])))
            self._redraw()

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
        if getattr(self, "_syncing", False):
            return
        self._set_param("offset", int(self.s_off.val))
        # 防抖：停顿后才重新分割
        self._timer.stop()
        self._timer.start()

    def _on_size(self, _=None):
        if getattr(self, "_syncing", False):
            return
        self._set_param("min_d", float(self.s_mind.val))
        self._set_param("max_d", float(self.s_maxd.val))
        self._redraw()

    def _toggle_border(self):
        if getattr(self, "_syncing", False):
            return
        self._set_param("drop_border", self.cb_brd.get_status()[0])
        self._redraw()

    def _redraw(self, _=None):
        self._visible = None
        try:
            gray, labels, df, keep = self.compute()
        except Exception as e:
            self.ax_img.clear()
            self.ax_img.text(0.5, 0.5, f"处理出错: {e}", ha="center")
            self.fig.canvas.draw_idle()
            return
        self._visible = (labels, df)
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
        n_rm = self._n_removed
        mark = " *" if self.independent and self.idx in self.per_image else ""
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
        indices = range(len(self.entries)) if only is None else (only,)
        try:
            jobs = [(self.entries[i], self._settings(i)) for i in indices]
        except ValueError as exc:
            self.ax_info.clear()
            self.ax_info.text(0.02, 0.9, str(exc), color="red")
            self.fig.canvas.draw_idle()
            return
        self._applying = True
        self.b_apply.label.set_text("处理中...")
        self.b_single.label.set_text("处理中..." if only is not None
                                     else "仅导出当前图")
        self._q = _queue.Queue()

        # 关闭界面时也让正在写入的批次完成，避免守护线程在替换文件中途被终止。
        t = threading.Thread(target=self._apply_worker,
                             args=(self._q, jobs, only is not None, self.scaling, self.max_d))
        t.start()
        self._apply_thread = t

        if not hasattr(self, "_poll_timer"):
            self._poll_timer = self.fig.canvas.new_timer(interval=120)
            self._poll_timer.add_callback(self._poll_queue)
        self._poll_timer.start()

    def _apply_worker(self, q, jobs, single, scaling, max_d):
        """后台线程只处理快照。汇总或写盘失败时也要通知主线程恢复按钮。"""
        try:
            count = run_batch(self.folder, jobs, mode="batch_gui", single=single,
                              progress=lambda text: q.put(("prog", text)),
                              log=lambda text: q.put(("log", text)))
            if not count:
                msg = "没有成功处理的图片，原有结果未变。"
            elif single:
                entry, _ = jobs[0]
                msg = (f"已导出当前图: {entry[0]}\n"
                       "汇总表与组合图未变动，如需更新请点“应用并导出全部”。")
            else:
                remember_inputs(scaling, max_d)
                msg = f"完成！共处理 {count}/{len(jobs)} 个对象。\n结果在: {self.results_dir}"
        except Exception as exc:
            msg = f"批量导出失败: {exc}"
            q.put(("log", msg))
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
    parser.add_argument("--cal-unc", type=float, default=0.0,
                        help="标定相对标准不确定度 %%（默认未提供，0 不报告）")
    args = parser.parse_args()
    from math import isfinite
    if not isfinite(args.cal_unc) or args.cal_unc < 0:
        parser.error("--cal-unc must be finite and nonnegative")

    try:
        folder, scaling, max_d = get_inputs(args)
        BatchSettings(scaling, max_d=max_d, cal_rel_unc=args.cal_unc / 100.0)
    except ValueError as exc:
        parser.error(str(exc))
    matplotlib.use("QtAgg")
    setup_cjk_font()
    try:
        BatchGUI(folder, scaling, max_d, cal_unc=args.cal_unc)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    from batch_analyze import fix_stdio
    fix_stdio()
    main()
