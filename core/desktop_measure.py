"""Manual measurement tools. All geometry is stored in unscaled image coordinates."""
from argparse import ArgumentTypeError

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QListWidget, QVBoxLayout, QWidget

from measurements import Measurement


TOOLS = {
    "length": ("长度", "Length", "点击线段的两个端点。", "Click both endpoints."),
    "angle": ("夹角", "Angle", "依次点击端点、顶点、另一端点。", "Click the first end, vertex, then other end."),
    "area": ("面积", "Area", "沿边界依次取点，完成后点击闭合。", "Mark the boundary in order, then close it."),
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
        self.tools = {}
        group = QButtonGroup(self)
        for key, (zh, en, *_) in TOOLS.items():
            button = host.button(zh, en, lambda checked, k=key: self.select(k), "small")
            button.setCheckable(True)
            buttons.addWidget(button)
            group.addButton(button)
            self.tools[key] = button
        self.tools[self.kind].setChecked(True)
        layout.addLayout(buttons)
        self.instructions = host.title("", "", "muted")
        self.instructions.setWordWrap(True)
        layout.addWidget(self.instructions)
        self.close_polygon = host.button("闭合并计算面积", "Close polygon", self.finish, "accent")
        layout.addWidget(self.close_polygon)
        self.caption = host.title("", "", "section")
        layout.addWidget(self.caption)
        self.history = QListWidget(objectName="measurements")
        self.history.setMinimumHeight(88)
        self.history.setMaximumHeight(140)
        self.history.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.history.setSelectionMode(QListWidget.SelectionMode.NoSelection)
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
        if len(self.pending) == {"length": 2, "angle": 3}.get(self.kind):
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
            item = Measurement.make(self.kind, self.pending)
        except ValueError:
            host.error(host.t("请按边界顺序选择至少三个不共线的点，边线不能交叉或重叠。可撤销上一个点。",
                              "Use at least three non-collinear vertices without crossing or retracing edges. Undo to correct a point."))
            return
        self.records.setdefault(host.index, []).append(item)
        self.pending.clear()
        self.dirty = True
        host.refresh()
        host.note(host.t("已记录，可继续测量。", "Recorded. Click to measure again."))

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
            self.history.addItem(f"{i:02d}     {name}      {number:.7g} {unit}")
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
        host.start(lambda jobs, report: jobs.export_measurements(data, records, scale, folder), self.exported)

    def exported(self, result):
        host = self.host
        host.last_result, count = result
        self.dirty = False
        host.refresh()
        host.note(host.t(f"已导出 {count} 条测量记录。", f"Exported {count} measurements."))
