"""Manual measurement tools. All geometry is stored in unscaled image coordinates."""
from argparse import ArgumentTypeError

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QButtonGroup, QComboBox, QHBoxLayout, QListWidget, QVBoxLayout, QWidget

from desktop_widgets import OffsetInput, ProfilePlot
from measurements import Measurement


TOOLS = {
    "length": ("长度", "Length", "点击线段的两个端点。", "Click both endpoints."),
    "angle": ("夹角", "Angle", "依次点击端点、顶点、另一端点。", "Click the first end, vertex, then other end."),
    "area": ("面积", "Area", "沿边界依次取点，完成后点击闭合。", "Mark the boundary in order, then close it."),
    "width": ("测宽", "Width", "垂直跨过一条裂纹、涂层或纤维，点击两侧背景。让目标位于线段中央。",
              "Click the background on both sides of one crack, layer or fibre. Centre it and cross at a right angle."),
}

REJECTIONS = {
    "short": ("线段太短，至少需要 8 px。", "Use a line at least 8 px long."),
    "outside": ("端点越界，请在图内取点。", "Move both endpoints inside the image."),
    "no_band": ("请把一条亮带或暗带置于线段中央。", "Centre a single bright or dark band."),
    "contrast": ("对比度不足，请选取更平坦的背景。", "Low contrast. Choose flatter backgrounds."),
    "ambiguous": ("边界不唯一，请只跨过一个目标。", "Ambiguous edges. Cross just one band."),
    "unresolved": ("宽度不足 2 px 或两端背景太短。", "Width below 2 px or too little background."),
    "polarity": ("明暗方向与中心线相反", "Opposite contrast"),
}


class MeasurePanel(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.records = {}
        self.pending = []
        self.dirty = False
        self.kind = "length"
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        buttons = QHBoxLayout()
        buttons.setSpacing(5)
        self.tools = {}
        group = QButtonGroup(self)
        for key, (zh, en, *_) in TOOLS.items():
            button = host.button(zh, en, lambda checked, k=key: self.select(k), "small")
            button.setCheckable(True)
            button.setMinimumWidth(1)
            buttons.addWidget(button)
            group.addButton(button)
            self.tools[key] = button
        self.tools[self.kind].setChecked(True)
        layout.addLayout(buttons)
        self.instructions = host.title("", "", "muted")
        self.instructions.setWordWrap(True)
        layout.addWidget(self.instructions)
        self.options = QWidget()
        controls = QHBoxLayout(self.options)
        controls.setContentsMargins(0, 0, 0, 0)
        self.lines = QComboBox()
        self.lines.addItems(["1", "3", "5", "7", "9"])
        self.lines.setCurrentIndex(2)
        self.spacing = OffsetInput()
        self.spacing.setRange(1, 999)
        self.spacing.setValue(4)
        self.spacing.setFixedWidth(80)
        self.lines.currentIndexChanged.connect(lambda i: self.spacing.setEnabled(i != 0))
        controls.addWidget(host.title("截线数", "Lines", "caption"))
        controls.addWidget(self.lines)
        controls.addStretch()
        step = host.title("间距 (px)", "Step (px)", "caption")
        step.setWordWrap(True)
        controls.addWidget(step)
        controls.addWidget(self.spacing)
        layout.addWidget(self.options)
        self.profile_title = host.title("", "", "caption")
        self.profile_title.setWordWrap(True)
        self.profile = ProfilePlot()
        layout.addWidget(self.profile_title)
        layout.addWidget(self.profile)
        self.close_polygon = host.button("闭合并计算面积", "Close polygon", self.finish, "accent")
        layout.addWidget(self.close_polygon)
        self.caption = host.title("", "", "section")
        self.caption.setWordWrap(True)
        layout.addWidget(self.caption)
        self.history = QListWidget(objectName="measurements")
        self.history.setMinimumHeight(88)
        self.history.setMaximumHeight(140)
        self.history.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.history.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.history.itemClicked.connect(lambda item: self.show_profile(self.history.row(item)))
        layout.addWidget(self.history, 1)

    @property
    def current(self):
        return self.records.get(self.host.index, ())

    def clear(self):
        self.records.clear()
        self.pending.clear()
        self.dirty = False

    def select(self, kind):
        self.host.cancel_line()
        self.kind = kind
        self.tools[kind].setChecked(True)
        self.host.refresh()

    def click(self, x, y):
        if (x, y) in self.pending:
            self.host.note(self.host.t("请点击不同的位置。", "Choose a different point."))
            return
        self.pending.append((x, y))
        if len(self.pending) == {"length": 2, "angle": 3, "width": 2}.get(self.kind):
            self.finish()
        else:
            self.host.refresh()
            n = len(self.pending)
            self.host.note(self.host.t(f"已选 {n} 个点，按 Esc 取消。", f"{n} points. Esc cancels."))

    def finish(self):
        host = self.host
        if host.worker or not self.pending:
            return
        try:
            if self.kind == "width":
                from width_profile import measure_width
                item = measure_width(host.data.gray_for(host.index), *self.pending,
                                     count=int(self.lines.currentText()), spacing=self.spacing.value())
            else:
                item = Measurement.make(self.kind, self.pending)
        except ValueError as exc:
            if self.kind == "width":
                self.pending.clear()
                host.refresh()
                host.note(host.t(*REJECTIONS.get(str(exc), ("无法测宽，请重新取点。", "Cannot measure. Try again."))))
                return
            host.error(host.t("请按边界顺序选择至少三个不共线的点，边线不能交叉或重叠。可撤销上一个点。",
                              "Use at least three non-collinear vertices without crossing or retracing edges. Undo to correct a point."))
            return
        self.records.setdefault(host.index, []).append(item)
        self.pending.clear()
        self.dirty = True
        host.refresh()
        if item.kind == "width":
            reading = self.history.item(self.history.count()-1).text()
            host.note(reading + host.t("   黄色为中心线，红色虚线已剔除。",
                                       "   Gold marks the centre. Red dashes are excluded."))
            QTimer.singleShot(0, self._show_latest)
            return
        host.note(host.t("已记录，可继续测量。", "Recorded. Click to measure again."))

    def _show_latest(self):
        if self.isVisible():
            self.host.settings_area.ensureWidgetVisible(self.history, 0, 4)

    def show_profile(self, index):
        record = self.current[index] if index >= 0 and self.kind == "width" else None
        if record and record.kind != "width":
            record = None
        self.profile.record = record
        self.profile.setVisible(bool(record))
        self.profile_title.setVisible(bool(record))
        if record:
            t = self.host.t
            a, b = record.center.thresholds
            self.profile_title.setText(f"{index+1:02d}   " + t("中心线灰度", "Centre trace")
                                       + f"   ·   {min(record.trace):.5g} – {max(record.trace):.5g}")
            self.profile.setToolTip(t("两侧阈值", "Edge thresholds") + f"   {a:.6g} / {b:.6g}")
        self.profile.update()

    def undo(self):
        if self.pending:
            self.pending.pop()
        elif self.current:
            self.current.pop()
            self.dirty = any(self.records.values())
        self.host.refresh()
        self.host.ready()

    def scale(self):
        host = self.host
        if host.data.bars:
            return host.data.scale_for(host.index, None)
        text = host.scale.text().strip()
        if text:
            from particle_analysis_cv import parse_scaling
            return parse_scaling(text)
        return None

    def refresh(self):
        host = self.host
        active = host.geometry_btn.isChecked()
        self.setVisible(active)
        self.setEnabled(bool(host.data))
        particles = host.grains_btn.isChecked()
        host.filters.setVisible(particles)
        host.results.setVisible(bool(host.data) and particles)
        host.preview_btn.setVisible(particles)
        host.export_btn.setVisible(particles)
        host.measure_export.setVisible(active)
        host.undo_btn.setVisible(particles)
        host.measure_undo.setVisible(active)
        host.view.set_marks(self.current if active else (), self.pending if active else ())
        if not active:
            return
        host.hint.setText(host.t("拖动平移，Esc 取消取点", "Drag to pan, Esc cancels"))
        self.instructions.setText(host.t(*TOOLS[self.kind][2:]))
        self.options.setVisible(self.kind == "width")
        self.show_profile(len(self.current) - 1)
        self.close_polygon.setVisible(self.kind == "area")
        self.close_polygon.setEnabled(len(self.pending) >= 3)
        if not host.data:
            self.caption.setText(host.t("导入图片后即可测量", "Open an image to measure"))
            host.measure_export.setEnabled(False)
            return
        host.measure_undo.setEnabled(not host.worker and bool(self.pending or self.current))
        self.history.clear()
        valid = True
        try:
            scale = self.scale()
            readings = [record.reading(scale) for record in self.current]
            for item in self.current:
                if hasattr(item, "expected_um"):
                    item.deviations(scale)
        except (ValueError, ArgumentTypeError, ArithmeticError):
            valid = False
        if not valid:
            host.scale_help.setText(host.t("比例尺无效，请修正或清空。", "Correct or clear the invalid scale."))
        elif scale is None:
            host.scale_help.setText(host.t("未标定，长度与面积使用像素单位。", "Uncalibrated. Length and area use pixels."))
        elif not host.data.bars and len(host.data.entries) == 1:
            host.scale_help.setText(host.t("修改比例尺将更新全部读数。", "Changing the scale updates all readings."))
        n = len(self.current)
        self.caption.setText(host.t(f"当前图测量  ·  {n}", f"Measurements  ·  {n}"))
        for i, item in enumerate(self.current, 1):
            name = host.t(*TOOLS[item.kind][:2])
            number, unit = readings[i-1] if valid else item.reading()
            if item.kind == "width":
                name = host.t("均宽", "Mean") if item.accepted > 1 else name
                result = f"{item.accepted}/{len(item.sections)}"
                self.history.addItem(f"{i:02d}   {name}   {number:.7g} {unit}   ·   {result}")
                factor = scale if valid and scale is not None else 1
                info = []
                if item.sd is not None:
                    info.append(f"SD   {item.sd * factor:.7g} {unit}")
                for line in item.sections:
                    value = (host.t(*REJECTIONS[line.reason]) if line.reason
                             else f"{line.width * factor:.7g} {unit}")
                    info.append(f"{line.offset:+g} px   ·   {value}")
                self.history.item(i-1).setToolTip("\n".join(info))
            else:
                if hasattr(item, "expected_um"):
                    name = host.t("核验", "Check")
                self.history.addItem(f"{i:02d}     {name}      {number:.7g} {unit}")
                if hasattr(item, "expected_um") and valid and scale:
                    delta, pct = item.deviations(scale)
                    self.history.item(i-1).setToolTip(f"{item.expected_um:g} µm    Δ {delta:+.6g} µm ({pct:+.5g}%)")
        self.history.scrollToBottom()
        if host.manual is not None:
            host.hint.setText(host.t("正在标定，Esc 取消", "Calibrating. Esc cancels"))
        total = sum(map(len, self.records.values()))
        host.measure_export.setText(host.t(f"导出测量 CSV  ·  {total}", f"Export CSV  ·  {total}"))
        host.measure_export.setEnabled(valid and bool(total) and not self.pending and host.manual is None)

    def export(self):
        host = self.host
        if host.worker or not host.data or not host.measure_export.isEnabled():
            return
        data = host.data
        scale = self.scale()
        records = {i: tuple(items) for i, items in self.records.items() if items}
        folder = host.output or (host.source if host.source.is_dir() else host.source.parent)
        calibration = host.project.calibration.copy()
        host.start(lambda jobs, report: jobs.export_measurements(data, records, scale, folder, calibration), self.exported)

    def exported(self, result):
        host = self.host
        host.last_result, count = result
        self.dirty = False
        host.refresh()
        host.note(host.t(f"已导出 {count} 条测量记录。", f"Exported {count} measurements."))
