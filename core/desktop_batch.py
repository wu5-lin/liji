"""Desktop adapter for reusable particle settings and grouped exports."""
import csv
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMenu, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from batch_plan import ParticlePlan, SUFFIX, SWITCHES, groups_for

FILTER = "Liji (*.lijit)"


def capture(h):
    return ParticlePlan(h.min_d.value(), h.max_d.value(), h.offset.value(),
                        **{name: getattr(h, name).isChecked() for name in SWITCHES},
                        sensitivity=h.project.sensitivity)


def apply_plan(h, plan):
    if h.worker or h.project.pending:
        raise ValueError(h.t("请先完成当前操作。", "Finish the current operation first."))
    current = (0 if h.adaptive.isChecked() else h.offset.value(), h.invert.isChecked(),
               h.adaptive.isChecked(), h.ws.isChecked())
    if h.editor.history and current != plan.segmentation:
        raise ValueError(h.t("当前图像有人工修正，不能更改分割参数。请先保存项目。",
                             "Segmentation is locked by manual edits. Save your project first."))
    for name in ("min_d", "max_d", "offset", *SWITCHES):
        widget = getattr(h, name)
        blocked = widget.blockSignals(True)
        try:
            if name in SWITCHES:
                widget.setChecked(getattr(plan, name))
            else:
                widget.setValue(getattr(plan, name))
        finally:
            widget.blockSignals(blocked)
    h.offset_slider.setValue(plan.offset)
    h.project.sensitivity = plan.sensitivity
    h.invalidate()


def template(h, save):
    try:
        if save:
            plan = capture(h)
            name = QFileDialog.getSaveFileName(h, h.t("保存粒径模板", "Save particle template"),
                                               "particles.lijit", FILTER)[0]
            if not name:
                return
            path = Path(name)
            if not path.suffix:
                path = path.with_suffix(SUFFIX)
                if path.exists():
                    raise ValueError(h.t("文件已存在，请重选。", "File exists. Choose another name."))
            plan.save(path)
            h.note(h.t("已保存模板，不含比例尺与实验数据。", "Template saved without scale or sample data."))
        else:
            name = QFileDialog.getOpenFileName(h, h.t("应用粒径模板", "Load particle template"), "", FILTER)[0]
            if name:
                apply_plan(h, ParticlePlan.read(Path(name)))
                h.note(h.t("已应用模板，请核对当前比例尺并重新预览。", "Template applied. Check scale and preview again."))
    except Exception as exc:
        h.error(str(exc))


def batch_menu(h):
    menu = QMenu(h)
    for zh, en, slot in (("保存分析模板…", "Save template…", lambda: template(h, True)),
                         ("应用分析模板…", "Load template…", lambda: template(h, False)),
                         ("样品分组与对比…", "Compare samples…", lambda: assign(h))):
        item = menu.addAction(h.t(zh, en))
        item.triggered.connect(lambda checked=False, action=slot: action())
    menu.exec(h.batch_btn.mapToGlobal(h.batch_btn.rect().bottomLeft()))
    menu.deleteLater()


def button(layout, text, callback, style="small"):
    control = QPushButton(text, objectName=style)
    control.setAutoDefault(False)
    control.clicked.connect(callback)
    layout.addWidget(control)
    return control


def caption(layout, text):
    item = QLabel(text, objectName="muted")
    item.setWordWrap(True)
    layout.addWidget(item)
    return item


def table(layout, rows, headers):
    view = QTableWidget(rows, len(headers))
    view.setHorizontalHeaderLabels(headers)
    view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    view.setAlternatingRowColors(True)
    layout.addWidget(view, 1)
    return view


class GroupDialog(QDialog):
    def __init__(self, h):
        super().__init__(h)
        self.host = h
        t = h.t
        self.setWindowTitle(t("样品分组与对比", "Compare samples"))
        self.resize(630, 490)
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 18, 18, 18)
        box.setSpacing(10)
        caption(box, t("多选图片或子图，输入组名后点击分配。至少指定两组。未分组的图片仍单独导出。",
                       "Select images or panels, enter a sample name and assign. Use at least two groups. Unassigned images still export individually."))
        entries = h.data.entries
        self.grid = table(box, len(entries), [t("图像 / 子图", "Image / panel"), t("样品组", "Sample group")])
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        for i, entry in enumerate(entries):
            item = QTableWidgetItem(entry[0])
            item.setToolTip(entry[0])
            self.grid.setItem(i, 0, item)
            self.grid.setItem(i, 1, QTableWidgetItem(h.project.groups[i] if h.project.groups else ""))
        line = QHBoxLayout()
        self.name = QLineEdit()
        self.name.setMaxLength(64)
        self.name.setPlaceholderText(t("输入样品组名", "Sample name"))
        line.addWidget(self.name)
        self.name.returnPressed.connect(self.assign)
        button(line, t("分配", "Assign"), self.assign, "accent")
        button(line, t("移出所选", "Unassign"), lambda: self.assign(True))
        button(line, t("清空全部", "Clear all"), self.clear)
        box.addLayout(line)
        self.info = caption(box, "")
        caption(box, t("按实际保留的颗粒数汇总。文件夹内须使用同一比例尺。组合图使用各子图的标定。",
                       "Pooled by particle count. Folder images must share a scale. Multi-panel mode uses separate scales."))
        footer = QHBoxLayout()
        footer.addStretch()
        button(footer, t("取消", "Cancel"), self.reject)
        button(footer, t("应用分组", "Apply"), lambda: self.commit(False))
        button(footer, t("对比并导出", "Compare and export"), lambda: self.commit(True), "primary")
        box.addLayout(footer)
        self.export_now = False
        self.update_info()

    def names(self):
        return [self.grid.item(i, 1).text() for i in range(self.grid.rowCount())]

    def update_info(self):
        names = self.names()
        n, m = len(set(names) - {""}), sum(bool(x) for x in names)
        self.info.setText(self.host.t(f"{n} 组   ·   已分配 {m}/{len(names)}",
                                     f"{n} groups   ·   {m}/{len(names)} assigned"))

    def assign(self, remove=False):
        selected = self.grid.selectionModel().selectedRows()
        name = "" if remove else self.name.text().strip()
        if not selected or (not remove and not name):
            self.info.setText(self.host.t("请先选择图片并填写组名。", "Select rows and enter a group name."))
            return
        for index in selected:
            self.grid.item(index.row(), 1).setText(name)
        self.grid.clearSelection()
        self.name.clear()
        self.update_info()

    def clear(self):
        for i in range(self.grid.rowCount()):
            self.grid.item(i, 1).setText("")
        self.update_info()

    def commit(self, export):
        try:
            groups = groups_for(self.names(), self.grid.rowCount())
            if export and not groups:
                raise ValueError(self.host.t("请先指定至少两组。", "Assign at least two groups first."))
        except ValueError as exc:
            self.info.setText(str(exc))
            return
        self.host.project.groups = groups
        self.export_now = export
        self.accept()


def assign(h):
    if len(h.data.entries) < 2:
        h.note(h.t("请先打开含多张图片的文件夹或组合图。", "Open a folder with multiple images or a multi-panel image."))
        return
    dialog = GroupDialog(h)
    if dialog.exec():
        h.refresh()
        if dialog.export_now:
            h.export()
    dialog.deleteLater()


def show_results(h, folder):
    with (folder / "sample_comparison.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    dialog = QDialog(h)
    dialog.setWindowTitle(h.t("样品对比  ·  粒径", "Sample comparison  ·  Diameter"))
    dialog.resize(min(850, h.width()), min(690, h.height()))
    box = QVBoxLayout(dialog)
    caption(box, h.t("按颗粒数合并，单位 µm。图像列为有保留颗粒的图像数 / 分配图像数。",
                     "Pooled by particle count in µm. Images show used / assigned."))
    grid = table(box, len(rows), ["ID", h.t("样品组", "Sample"), h.t("图像", "Images"),
                                "N", "D10", "D50", "D90", h.t("平均值", "Mean")])
    grid.verticalHeader().hide()
    for i, row in enumerate(rows):
        values = [row["id"], row["group"], f"{row['images_used']}/{row['images']}", row["particles"]]
        for k in ("d10_um", "d50_um", "d90_um", "mean_um"):
            values.append(f"{float(row[k]):.6g}" if row[k] else "—")
        for j, value in enumerate(values):
            item = QTableWidgetItem(value)
            item.setToolTip(value)
            grid.setItem(i, j, item)
    chart = folder / "sample_comparison.png"
    if chart.is_file():
        image = QLabel()
        image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        image.setPixmap(QPixmap(str(chart)).scaled(dialog.width()-40, int(dialog.height()*.57),
                        Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        box.addWidget(image)
    footer = QHBoxLayout()
    footer.addStretch()
    button(footer, h.t("打开结果", "Open results"), h.reveal)
    button(footer, h.t("完成", "Done"), dialog.accept, "primary")
    box.addLayout(footer)
    dialog.exec()
    dialog.deleteLater()
