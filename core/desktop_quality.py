"""Independent reference check and optional calibration uncertainty for the active image."""
from PySide6.QtWidgets import (
    QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
)

from desktop_widgets import Option
from measurements import Measurement
from quality import Reference, relative


def last_line(host):
    return next((i for i, item in reversed(list(enumerate(host.measure.current)))
                 if item.kind == "length"), None)


def apply_quality(host, percent, k, expected_um, sensitivity):
    index = last_line(host)
    fraction = relative(percent, k)
    scale = host.measure.scale()
    if index is not None:
        line = Measurement.make("length", host.measure.current[index].points)
        if expected_um is not None:
            line = Reference.check(line, expected_um)
            line.deviations(scale)
        host.measure.current[index] = line
        host.measure.dirty = True
    if fraction is not None:
        host.project.calibration[host.index] = (percent, k)
    else:
        host.project.calibration.pop(host.index, None)
    host.project.sensitivity = sensitivity
    host.refresh()


def review(h):
    from particle_analysis_cv import parse_scaling
    t = h.t
    dialog = QDialog(h)
    dialog.setWindowTitle(t("精度复核", "Measurement checks"))
    dialog.setMinimumWidth(435)
    box = QVBoxLayout(dialog)
    box.setContentsMargins(22, 19, 22, 19)
    box.setSpacing(12)

    def label(text, style="muted"):
        item = QLabel(text, objectName=style)
        item.setWordWrap(True)
        box.addWidget(item)
        return item

    label(t("独立参考长度  ·  当前图", "Independent reference  ·  This image"), "section")
    index = last_line(h)
    expected = QLineEdit()
    if index is not None:
        line = h.measure.current[index]
        label(t(f"最近的长度 #{index+1}   ·   {line.raw:.7g} px。请使用标定以外的已知长度。",
                f"Last length #{index+1}   ·   {line.raw:.7g} px. Use a reference independent of calibration."))
        expected.setPlaceholderText(t("参考值，支持 µm、nm、mm，留空取消核验",
                                      "Known length in µm, nm or mm. Clear to remove."))
        if isinstance(line, Reference):
            expected.setText(str(line.expected_um))
        box.addWidget(expected)
    else:
        label(t("在几何测量中先画一条已知长度的线，再回到这里核验偏差。",
                "Measure a known length in Measure, then return here to check the deviation."))
    deviation = label("")

    def update():
        if index is None or not expected.text().strip():
            deviation.hide()
            return
        deviation.show()
        try:
            ref = Reference.check(line, parse_scaling(expected.text()))
            factor = h.measure.scale()
            delta, pct = ref.deviations(factor)
            if factor is None:
                deviation.setText(t("标定后显示偏差。", "Calibrate to see the deviation."))
            else:
                deviation.setText(f"{ref.reading(factor)[0]:.7g} µm    Δ {delta:+.6g} µm  ({pct:+.5g}%)")
        except Exception:
            deviation.setText(t("请检查参考值和比例尺。", "Check reference and scale."))

    expected.textChanged.connect(update)
    update()
    label(t("标定不确定度  ·  当前图", "Calibration uncertainty  ·  This image"), "section")
    label(t("没有标定数据请留空。标准不确定度取 k = 1，扩展不确定度请填证书给出的 k。",
            "Leave blank if unknown. Use k = 1 for standard uncertainty or the certificate’s k for expanded uncertainty."))
    form = QFormLayout()
    percent, coverage = QLineEdit(), QLineEdit()
    pct, k = h.project.calibration.get(h.index, (None, 1))
    percent.setText(str(pct) if pct else "")
    coverage.setText(str(k))
    form.addRow(t("相对不确定度 (%)", "Relative uncertainty (%)"), percent)
    form.addRow(t("覆盖因子 k", "Coverage factor k"), coverage)
    box.addLayout(form)
    sensitivity = Option(t("导出粒径时复算阈值偏移 ±1（全部图片）",
                           "Check offsets ±1 for all images on export"))
    sensitivity.setChecked(h.project.sensitivity)
    box.addWidget(sensitivity)
    label(t("仅适用于全局阈值且未经人工修正的图片。结果记录在 measurement_quality.csv。",
            "Global threshold only. Edited images are skipped. See measurement_quality.csv."))
    buttons = QHBoxLayout()
    buttons.addStretch()
    cancel = QPushButton(t("取消", "Cancel"))
    apply = QPushButton(t("应用", "Apply"), objectName="primary")
    apply.setDefault(True)

    def accept():
        try:
            value = float(percent.text()) if percent.text().strip() else None
            if value == 0:
                raise ValueError(t("不确定度请填正数或留空。", "Enter a positive uncertainty or leave blank."))
            factor = float(coverage.text()) if value is not None else 1
            ref = parse_scaling(expected.text()) if expected.text().strip() else None
            apply_quality(h, value, factor, ref, sensitivity.isChecked())
        except Exception as exc:
            h.error(str(exc))
            return
        dialog.accept()

    cancel.clicked.connect(dialog.reject)
    apply.clicked.connect(accept)
    buttons.addWidget(cancel)
    buttons.addWidget(apply)
    box.addLayout(buttons)
    dialog.exec()
    dialog.deleteLater()
