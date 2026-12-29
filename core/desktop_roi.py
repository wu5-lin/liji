"""Local area analysis UI. The source image and particle settings are never modified."""
from argparse import ArgumentTypeError

from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QVBoxLayout, QWidget

from desktop_widgets import OffsetInput, Option
from measurements import Measurement


class RoiPanel(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.history = {}
        self.pending = []
        self.result = None
        self.tool = "rect"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        top = host._section("局部分析", "Region of interest", "panels")
        self.reset_btn = host.button("全图", "Full", self.reset, "link")
        top.addWidget(self.reset_btn)
        layout.addLayout(top)
        tools = QHBoxLayout()
        group = QButtonGroup(self)
        self.buttons = {}
        for key, zh, en in (("rect", "矩形", "Box"), ("poly", "多边形", "Polygon"), ("exclude", "排除框", "Exclude")):
            button = host.button(zh, en, lambda checked, key=key: self.select(key), "small")
            group.addButton(button)
            button.setCheckable(True)
            tools.addWidget(button)
            self.buttons[key] = button
        self.buttons["rect"].setChecked(True)
        layout.addLayout(tools)
        self.instructions = host.title("", "", "muted")
        self.instructions.setWordWrap(True)
        layout.addWidget(self.instructions)
        self.finish_btn = host.button("闭合选区", "Close polygon", self.finish, "small")
        layout.addWidget(self.finish_btn)
        self.panel_mask = host.bind(Option(), "排除子图标注区", "Exclude panel annotations")
        self.panel_mask.setChecked(True)
        layout.addWidget(self.panel_mask)
        self.panel_mask.toggled.connect(self.invalidate)

        options = QHBoxLayout()
        self.auto = host.bind(Option(), "自动阈值", "Otsu")
        self.auto.setChecked(True)
        self.dark = host.bind(Option(), "暗色为目标", "Dark target")
        for control in (self.auto, self.dark):
            options.addWidget(control)
            control.toggled.connect(self.invalidate)
        layout.addLayout(options)
        cut = QHBoxLayout()
        self.rule = host.title("", "", "caption")
        cut.addWidget(self.rule, 1)
        self.level = OffsetInput()
        self.level.setRange(0, 255)
        self.level.setValue(127)
        self.depth = 8
        self.other_level = None
        self.level.setFixedWidth(97)
        self.level.valueChanged.connect(self.invalidate)
        cut.addWidget(self.level)
        layout.addLayout(cut)
        self.detail = host.title("", "", "muted")
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)

    @property
    def current(self):
        history = self.history.get(self.host.index)
        return history[-1] if history else ((), ())

    def select(self, key):
        self.tool = key
        self.host.cancel_line()

    def change(self, points, exclusions):
        self.history.setdefault(self.host.index, []).append((points, exclusions))
        self.pending.clear()
        self.invalidate()

    def reset(self):
        self.change((), ())

    def click(self, x, y):
        if (x, y) in self.pending:
            return
        self.pending.append((x, y))
        if self.tool != "poly" and len(self.pending) == 2:
            self.finish()
        else:
            self.invalidate()

    def finish(self):
        from roi_analysis import rectangle
        h = self.host
        if self.tool == "poly":
            if len(self.pending) < 3:
                return
            pts = tuple(self.pending)
        else:
            if len(self.pending) != 2:
                return
            pts = rectangle(*self.pending)
        try:
            Measurement.make("area", pts)
        except ValueError:
            self.pending.pop()
            h.refresh()
            h.error(h.t("选区无效，请避免共线、重叠和交叉。请重新选择最后一个点。",
                        "Invalid outline. Avoid crossing or overlapping edges. Pick the last point again."))
            return
        points, exclusions = self.current
        if self.tool == "exclude":
            self.change(points, exclusions + (pts,))
        else:
            self.change(pts, ())

    def undo(self):
        if self.pending:
            self.pending.pop()
        elif self.history.get(self.host.index):
            self.history[self.host.index].pop()
        self.invalidate()

    def invalidate(self):
        self.result = None
        h = self.host
        if h.roi_btn.isChecked():
            h.original.setChecked(True)
            if h.data:
                h.show_image()
                h.ready()
            h.refresh()

    def sync_depth(self, *, new_source=False):
        """Keep manual thresholds in their own native range even outside the ROI tab."""
        h = self.host
        depth = 16 if h.data and h.index in h.data.native_gray else 8
        if new_source:
            self.other_level = None
        if depth == self.depth:
            return
        previous = None if self.auto.isChecked() else self.level.value()
        self.level.blockSignals(True)
        self.auto.blockSignals(True)
        try:
            self.auto.setChecked(self.other_level is None)
            self.level.setMaximum(2**depth - 1)
            self.level.setValue(self.other_level if self.other_level is not None else 127)
        finally:
            self.auto.blockSignals(False)
            self.level.blockSignals(False)
        self.depth, self.other_level = depth, None if new_source else previous

    def refresh(self):
        h = self.host
        self.sync_depth()
        active = h.roi_btn.isChecked()
        loaded = bool(h.data)
        self.setVisible(active)
        h.roi_stats.setVisible(active and loaded)
        for button in (h.roi_preview, h.roi_export, h.roi_undo):
            button.setVisible(active)
        if not active:
            return
        self.setEnabled(loaded)
        panel = loaded and bool(h.data.bars)
        self.panel_mask.setVisible(panel)
        h.roi_undo.setEnabled(not h.worker and bool(self.pending or self.history.get(h.index)))
        h.roi_preview.setEnabled(loaded and not self.pending and h.manual is None)
        h.roi_export.setEnabled(loaded and self.result is not None and h.manual is None)
        h.segmented.setEnabled(not h.worker and self.result is not None and h.manual is None)
        self.finish_btn.setVisible(self.tool == "poly" and bool(self.pending))
        self.finish_btn.setEnabled(len(self.pending) >= 3)
        points, holes = self.current
        outlines = [Measurement("roi", points, 0)] if points else []
        outlines.extend(Measurement("exclude", hole, 0) for hole in holes)
        h.view.set_marks(outlines, self.pending)
        hint = {"rect": ("点两个对角，新选区会重置排除框。", "Click opposite corners to replace the ROI."),
                "poly": ("沿边界取点后闭合。Esc 取消。", "Trace a boundary and close it. Esc cancels."),
                "exclude": ("点两个对角排除标尺或文字，可重复。", "Click opposite corners to exclude a label. Repeat as needed.")}
        self.instructions.setText(h.t(*hint[self.tool]))
        bits = self.depth
        if self.auto.isChecked() and self.result is not None:
            self.level.blockSignals(True)
            self.level.setValue(self.result.threshold)
            self.level.blockSignals(False)
        self.level.setEnabled(not self.auto.isChecked())
        sign = "≤" if self.dark.isChecked() else ">"
        self.rule.setText(h.t(f"目标灰度 {sign}  ·  {bits} 位", f"Gray {sign}  ·  {bits}-bit"))
        if not h.scale.text().strip():
            h.scale_help.setText(h.t("面积占比无需标定。标定后另报 µm²。", "Scale is optional for percentages."))
        name = h.t("选区", "Selection") if points else h.t("全图", "Full image")
        if self.result is not None and self.result.scale is not None:
            area = self.result.target_px * self.result.scale**2
            self.detail.setText(h.t(f"目标面积  {area:.7g} µm²", f"Target area  {area:.7g} µm²"))
        else:
            self.detail.setText(h.t(f"{name}  ·  排除框 {len(holes)} 个", f"{name}  ·  {len(holes)} exclusions"))
        h.hint.setText(h.t("青色为目标，暗区不计入", "Teal marks target, dim areas excluded")
                       if h.segmented.isChecked() else h.t("原图坐标取点，Esc 取消", "Click to mark. Esc cancels"))
        if self.result is None:
            for field in h.roi_values:
                field.setText("—")
                field.setToolTip("")

    def preview(self):
        from roi_analysis import Region
        h = self.host
        if not h.data or h.worker or not h.roi_preview.isEnabled():
            return
        try:
            scale = h.measure.scale()
        except (ArgumentTypeError, ValueError):
            h.error(h.t("比例尺无效，请修正或留空。", "Correct the scale or leave it empty."))
            return
        region = Region(*self.current, self.dark.isChecked(),
                        None if self.auto.isChecked() else self.level.value(),
                        bool(h.data.bars) and self.panel_mask.isChecked())
        data, index = h.data, h.index
        h.view.guide.hide()
        h.start(lambda jobs, report: jobs.roi_analysis.preview(data, index, region, scale), self.render)

    def render(self, result):
        h = self.host
        self.result = result
        h.segmented.setChecked(True)
        h.show_image()
        h.refresh()
        d = result.diameters
        unit = "µm" if result.scale else "px"
        values = [f"{result.percent:.6g}%", str(result.target_px), str(result.valid_px), str(len(d))]
        for field, value in zip(h.roi_values, values):
            field.setText(value)
            field.setToolTip(value)
        lo, hi = (100 * n / result.valid_px for n in result.adjacent_counts)
        h.roi_values[0].setToolTip(f"{result.target_px} / {result.valid_px} = {result.percent:.12g}%\n"
                                  f"T−1  {lo:.6g}%  ·  T+1  {hi:.6g}%")
        if result.scale:
            for field, n in zip(h.roi_values[1:3], (result.target_px, result.valid_px)):
                field.setToolTip(f"{n} px²  ·  {n * result.scale**2:.10g} µm²")
        edge = int(result.edge.sum())
        message = h.t(f"已排除 {edge} 个触边连通域的粒径，面积照计。", f"{edge} edge regions counted for area only.")
        if len(d):
            from numpy import median
            message += f"  D50 = {median(d):.6g} {unit}"
        h.note(message)

    def export(self):
        h = self.host
        if h.worker or self.result is None or not h.roi_export.isEnabled():
            return
        data, index, result = h.data, h.index, self.result
        folder = h.output or (h.source if h.source.is_dir() else h.source.parent)
        calibration = h.project.calibration.get(index)
        h.start(lambda jobs, report: jobs.roi_analysis.export(data, index, result, folder, calibration), self.saved)

    def saved(self, path):
        h = self.host
        h.last_result = path
        h.refresh()
        h.note(h.t("已导出当前图的 ROI 数据、掩膜和预览图。", "Saved ROI tables, masks and overlay for this image."))
