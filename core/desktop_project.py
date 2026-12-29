"""Qt controller for an experiment, its saved revision, and a recoverable draft."""
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QFileDialog, QMenu, QMessageBox

from liji_version import __version__
from quality import relative
from batch_plan import groups_for
import project_store as store


class Project:
    def __init__(self, host):
        self.host = host
        self.timer = QTimer(host)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.autosave)
        self.reset()

    def reset(self):
        self.timer.stop()
        self.path = self.token = None
        self.doc = {}
        self.calibration = {}
        self.sensitivity = False
        self.groups = ()
        self.save_error = False
        self.title()

    def title(self):
        name = ""
        if self.path:
            name = "    ·    " + self.path.name
            if self.save_error:
                name += self.host.t("   (自动保存失败)", "   (auto-save failed)")
            elif "draft" in self.doc:
                name += self.host.t("   (自动草稿)", "   (auto-saved draft)")
        self.host.setWindowTitle(f"Liji   v{__version__}" + name)

    def settings(self, i, base):
        pct, k = self.calibration.get(i, (None, 1))
        return replace(base, cal_rel_unc=relative(pct, k), cal_k=k, sensitivity=self.sensitivity)

    def menu(self):
        h = self.host
        menu = QMenu(h)

        def action(zh, en, callback, enabled=True, key=None):
            text = h.t(zh, en)
            if key:
                text += "\t" + QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)
            item = menu.addAction(text)
            item.setEnabled(enabled)
            item.triggered.connect(lambda: callback())

        action("打开项目…", "Open project…", self.choose, key="Ctrl+Shift+O")
        action("保存项目", "Save project", self.save, bool(h.data), "Ctrl+S")
        action("另存为…", "Save as…", lambda: self.save(as_new=True), bool(h.data), "Ctrl+Shift+S")
        menu.addSeparator()
        action("还原到手动保存时", "Restore saved state", lambda: self.revert("saved"), bool(self.path))
        action("查看上一版", "Review previous revision", lambda: self.revert("previous"), "previous" in self.doc)
        menu.exec(h.project_btn.mapToGlobal(h.project_btn.rect().bottomLeft()))
        menu.deleteLater()

    def choose(self):
        h = self.host
        if not h.worker:
            name = QFileDialog.getOpenFileName(h, h.t("打开项目", "Open project"), "", "Liji (*.liji)")[0]
            if name:
                h.load(Path(name))

    @property
    def pending(self):
        h = self.host
        return bool(h.measure.pending or h.roi.pending or h.editor.pending or h.manual is not None)

    def changed(self):
        if self.path:
            self.timer.start(1500)

    def autosave(self):
        self.timer.stop()
        h = self.host
        if not self.path:
            return True
        if h.worker:
            self.changed()
            return False
        try:
            state = store.snapshot(h)
            if state != self.doc.get("draft", self.doc["saved"]):
                doc = store.revision(self.doc, state, draft=True)
                self.token = store.write(self.path, doc, self.token)
                self.doc = doc
            self.save_error = False
            self.title()
            return True
        except Exception as exc:
            self.save_error = True
            self.title()
            h.note(h.t("自动保存失败，请另存为。", "Auto-save failed. Use Save as. ") + str(exc))
            return False

    def save(self, path=None, *, as_new=False):
        h = self.host
        if h.worker or not h.data:
            return False
        if self.pending:
            h.note(h.t("请先完成绘制或按 Esc 取消。", "Finish drawing or press Esc first."))
            return False
        if path is None:
            path = None if as_new else self.path
        if not path:
            default = (self.path.with_name(self.path.stem + "-copy.liji") if self.path
                       else h.source.with_name(h.source.stem + ".liji"))
            name = QFileDialog.getSaveFileName(h, h.t("保存项目", "Save project"),
                                               str(default), "Liji (*.liji)")[0]
            if not name:
                return False
            path = Path(name)
            if not path.suffix:
                path = path.with_suffix(".liji")
                if path.exists():
                    h.error(h.t("同名文件已存在，请重选。", "File exists. Choose another name."))
                    return False
        try:
            h.data.validate()
            same = path == self.path
            state = store.snapshot(h)
            base = self.doc if same else store.document(h.source, h.data)
            doc = store.revision(base, state, draft=False)
            self.token = store.write(path, doc, self.token if same else None)
            self.path, self.doc = path, doc
            self.save_error = False
            self.timer.stop()
            self.title()
            h.note(h.t("已保存，自动草稿已开启。", "Saved. Auto-save is on. ") + path.name)
            return True
        except Exception as exc:
            h.error(str(exc))
            return False

    def open(self, path):
        h = self.host
        try:
            doc, token = store.read(path)
            source = path.parent / doc["source"]
            if doc["folder"] and path.parent.name == doc["source"]:
                source = path.parent
            found = source.is_dir() if doc["folder"] else source.is_file()
            if not found or source.is_symlink():
                if h.test:
                    raise ValueError("Missing source")
                prompt = h.t("请重新定位原图或文件夹", "Locate the original image or folder")
                choice = (QFileDialog.getExistingDirectory(h, prompt, str(path.parent)) if doc["folder"]
                          else QFileDialog.getOpenFileName(h, prompt, str(path.parent))[0])
                if not choice:
                    return
                source = Path(choice)
            key = "saved"
            if "draft" in doc:
                answers = QMessageBox.StandardButton
                choice = answers.Yes if h.test else QMessageBox.question(h, "Liji", h.t(
                        "发现自动草稿，继续编辑吗？选否将还原手动保存的内容。",
                        "Resume the auto-saved draft? No restores the manual save."),
                        answers.Yes | answers.No | answers.Cancel, answers.Yes)
                if choice == answers.Cancel:
                    return
                if choice == answers.Yes:
                    key = "draft"

            def load(jobs, report):
                data = jobs.open_data(source, doc["panel_um"])
                return data, store.restore(data, doc, key)

            h.start(load, lambda result: self.apply(source, *result, path, doc, token))
        except Exception as exc:
            h.error(str(exc))

    def revert(self, key):
        h = self.host
        if not h.test and QMessageBox.question(h, "Liji", h.t(
                "替换当前草稿？手动保存的版本不变。", "Replace this draft? Manual saves will be kept."
                )) != QMessageBox.StandardButton.Yes:
            return
        data, doc = h.data, self.doc
        h.start(lambda jobs, report: store.restore(data, doc, key),
                lambda result: self.apply(h.source, data, result, self.path, doc, self.token))

    def apply(self, source, data, result, path, doc, token):
        state, records, regions, history, calibration = result
        h = self.host
        h.loaded(source, data)
        h.files.setCurrentIndex(state["index"])
        if not data.bars:
            h.scale.setText(state["scale"])
        for name in ("min_d", "max_d", "offset"):
            getattr(h, name).setValue(state[name])
        for name in ("ws", "invert", "border", "adaptive"):
            getattr(h, name).setChecked(state[name])
        for name in ("dark", "auto", "panel_mask"):
            getattr(h.roi, name).setChecked(state[name])
        h.measure.lines.setCurrentIndex(state["lines"])
        h.measure.spacing.setValue(state["spacing"])
        h.measure.tools[state["measure_tool"]].click()
        h.roi.buttons[state["roi_tool"]].click()
        h.editor.tools[state["particle_tool"]].click()
        getattr(h, state["mode"] + "_btn").click()
        h.roi.other_level = state.get("other_level")
        if not h.roi.auto.isChecked():
            h.roi.level.setValue(state["level"])
        h.measure.records = records
        h.editor.history, h.editor.saved = history, history.copy()
        h.roi.history = regions
        self.path, self.doc, self.token = path, doc, token
        self.calibration, self.sensitivity = calibration, state["sensitivity"]
        self.groups = groups_for(state.get("groups", ()), len(data.entries))
        self.title()
        h.refresh()
        h.note(h.t("项目已载入。预览时将从原图重新计算。", "Project loaded. Preview to recompute from source."))
