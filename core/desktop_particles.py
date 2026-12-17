"""Particle correction controls. Completed operations belong to a single image."""
from dataclasses import replace

from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QMessageBox, QWidget

from measurements import Measurement


TOOLS = {
    "exclude": ("剔除", "Exclude", "点击轮廓内的颗粒可剔除", "Click a particle to exclude it"),
    "split": ("拆分", "Split", "先选颗粒，再点切线两端", "Pick a particle, then both ends of the cut"),
    "merge": ("合并", "Merge", "依次点选两个相邻颗粒", "Pick two adjacent particles"),
    "redraw": ("重绘", "Redraw", "先选颗粒，再描新轮廓", "Pick a particle, then trace its new outline"),
    "add": ("补画", "Add", "沿漏检颗粒的轮廓依次取点", "Trace a missing particle"),
}


class ParticleEditor(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.kind = "exclude"
        self.history = {}
        self.saved = {}
        self.pending = []
        self.tools = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        group = QButtonGroup(self)
        for key, (zh, en, tip_zh, tip_en) in TOOLS.items():
            btn = host.button(zh, en, lambda checked, k=key: self.select(k), "small")
            btn.setMinimumWidth(1)
            btn.setCheckable(True)
            btn.setToolTip(host.t(tip_zh, tip_en))
            host._tips.append((btn, tip_zh, tip_en))
            group.addButton(btn)
            layout.addWidget(btn)
            self.tools[key] = btn
        self.tools[self.kind].setChecked(True)
        self.finish_btn = host.button("闭合", "Close", self.finish, "small")
        self.finish_btn.setMinimumWidth(1)
        layout.addWidget(self.finish_btn)
        self.reset_btn = host.button("", "", self.reset_all, "link")

    @property
    def current(self):
        return self.history.get(self.host.index, ("", ()))[1]

    @property
    def dirty(self):
        return bool(self.pending or self.history != self.saved)

    def clear(self):
        self.history.clear()
        self.saved.clear()
        self.pending.clear()

    def reset_all(self):
        h = self.host
        if h.worker or not self.history:
            return
        msg = h.t("清除本次打开的所有图片的颗粒修正？已导出的文件不受影响。",
                  "Clear particle edits on every open image? Exported files will be kept.")
        choices = QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        if not h.test and QMessageBox.question(h, "Liji", msg, choices,
                                               QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.clear()
        h.invalidate()

    def settings(self, index, settings):
        signature, edits = self.history.get(index, ("", ()))
        return replace(settings, edits=edits, base_digest=signature)

    def select(self, key):
        self.host.cancel_line()
        self.kind = key
        self.tools[key].setChecked(True)
        self.host.refresh()
        self.host.note(self.host.t(*TOOLS[key][2:]))

    def refresh(self):
        h = self.host
        particles = h.grains_btn.isChecked()
        active = particles and h.analysis is not None and h.segmented.isChecked() and h.manual is None
        self.setVisible(active)
        self.setEnabled(not h.worker)
        h.undo_btn.setEnabled(not h.worker and bool(self.pending or self.current))
        count = sum(len(edits) for _, edits in self.history.values())
        self.reset_btn.setVisible(bool(count))
        self.reset_btn.setText(h.t(f"清空全部修正  ·  {count}", f"Clear all edits  ·  {count}"))
        # These controls define the shared segmentation for a folder. Filters
        # and calibration can still change without altering the label map.
        for control in (h.ws, h.invert, h.adaptive, h.offset, h.offset_slider):
            control.setEnabled(not count and (control not in (h.offset, h.offset_slider)
                                             or not h.adaptive.isChecked()))
        if not active:
            return
        polygon = self.kind in ("redraw", "add")
        anchor = self.pending[:1] if self.kind != "add" else []
        vertices = self.pending[len(anchor):]
        self.finish_btn.setVisible(polygon)
        self.finish_btn.setEnabled(len(vertices) >= 3)
        marks = (Measurement("target", tuple(anchor), 0),) if anchor else ()
        h.view.set_marks(marks, vertices)
        h.hint.setText(h.t(*TOOLS[self.kind][2:]))
        if self.pending:
            h.preview_btn.setEnabled(False)
            h.export_btn.setEnabled(False)

    def _target(self, point):
        h = self.host
        x, y = point
        labels = h.analysis.labels
        if h.filtered.empty or not (0 <= x < labels.shape[1] and 0 <= y < labels.shape[0]):
            return 0
        label = int(labels[int(y), int(x)])
        return label if label - 1 in h.filtered["mask_index"].values else 0

    def click(self, x, y):
        h = self.host
        if h.analysis is None or h.original.isChecked() or h.worker:
            return
        point = (x, y)
        if self.kind != "add" and (not self.pending or self.kind == "merge"):
            if not self._target(point):
                h.note(h.t("请点在可见颗粒的轮廓内。", "Click inside a visible particle."))
                return
        if self.pending and point == self.pending[-1]:
            return
        self.pending.append(point)
        if len(self.pending) == {"exclude": 1, "split": 3, "merge": 2}.get(self.kind):
            self.finish()
            return
        h.refresh()
        if self.kind == "split":
            h.note(h.t("切线应穿过颗粒，两个端点都在轮廓外。", "Place both ends of the cut outside the particle."))
        elif self.kind == "merge":
            h.note(h.t("再点一个相邻颗粒。", "Select the adjacent particle."))
        else:
            h.note(h.t("沿新轮廓依次取点，点闭合完成。Esc 取消。", "Trace the outline and click Close. Esc cancels."))

    def finish(self):
        from particle_edits import Edit
        if self.host.worker or not self.pending:
            return
        target = self._target(self.pending[0]) if self.kind != "add" else 0
        other = self._target(self.pending[-1]) if self.kind == "merge" else 0
        edit = Edit(self.kind, target, tuple(self.pending), other)
        self._apply(self.current + (edit,), self.kind)

    def _apply(self, edits, kind):
        from particle_edits import digest
        h = self.host
        index, preview = h.index, h.analysis
        if preview is None:  # Undo after changing images or filters, before preview.
            self._store(index, self.history[index][0], edits)
            h.refresh()
            return
        signature = preview.settings.base_digest or digest(preview.base)

        def done(updated):
            self._store(index, signature, edits)
            self.pending.clear()
            h.render_preview(updated)

        if kind == "exclude":
            done(preview.revised(edits, signature))
        else:
            # Keep the existing preview intact on rejected cuts or polygons.
            if kind in ("split", "merge"):
                self.pending.clear()
            h.start(lambda jobs, report: preview.revised(edits, signature), done)

    def _store(self, index, signature, edits):
        if edits:
            self.history[index] = (signature, edits)
        else:
            self.history.pop(index, None)

    def undo(self):
        if self.pending:
            self.pending.pop()
            self.host.refresh()
            self.host.ready()
        elif self.current:
            self._apply(self.current[:-1], self.current[-1].kind)
