"""Liji desktop UI. Keeping numerical imports in the worker lets the window open first."""
import math
import os
from pathlib import Path
import sys
import traceback

from PySide6.QtCore import QLocale, QSettings, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QKeySequence, QPalette, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QProgressBar, QPushButton, QSizePolicy, QSpinBox, QStackedWidget,
    QVBoxLayout, QWidget,
)

from desktop_widgets import ImageView, STYLE, mark
from liji_version import __version__

RELEASES = "https://github.com/wu5-lin/liji/releases"
FILTER = "SEM (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.PNG *.JPG *.JPEG *.TIF *.TIFF *.BMP)"


class Worker(QThread):
    progress = Signal(str)

    def __init__(self, task):
        super().__init__()
        if sys.platform == "darwin":
            # Native scientific extensions need more stack than a default macOS worker.
            self.setStackSize(8 * 1024 * 1024)
        self.task = task
        self.error = self.result = None

    def run(self):
        try:
            import desktop_jobs
            self.result = self.task(desktop_jobs, self.progress.emit)
        except Exception as exc:
            self.error = (str(exc), traceback.format_exc())


def label(text="", style=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(style)
    return widget


def row(*widgets):
    layout = QHBoxLayout()
    layout.setSpacing(8)
    for widget in widgets:
        if widget is None:
            layout.addStretch()
        else:
            layout.addWidget(widget)
    return layout


def card(name="card", padding=17):
    frame = QFrame()
    frame.setObjectName(name)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(padding, padding, padding, padding)
    layout.setSpacing(11)
    return frame, layout


class MainWindow(QMainWindow):
    def __init__(self, *, test=False):
        super().__init__()
        self.test = test
        self.data = self.source = self.output = self.last_result = None
        self.analysis = self.filtered = self.overlay = None
        self.worker = self.manual = None
        self.removed = {}
        self._strings = []
        self.errors = []
        self.prefs = QSettings("wu5-lin", "Liji")
        default = "zh" if QLocale.system().language() == QLocale.Language.Chinese else "en"
        self.zh = self.prefs.value("language", default) == "zh"
        self.setWindowTitle(f"Liji   v{__version__}")
        self.setWindowIcon(QIcon(QPixmap.fromImage(mark())))
        self.setAcceptDrops(True)
        self.setMinimumSize(920, 645)
        screen = self.screen().availableGeometry()
        self.resize(min(1220, screen.width() - 48), min(806, screen.height() - 64))
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        page = QVBoxLayout(root)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        self._header(page)
        body = QHBoxLayout()
        body.setContentsMargins(18, 16, 18, 10)
        body.setSpacing(15)
        page.addLayout(body, 1)
        self._viewer(body)
        self._parameters(body)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 0)
        self.progress.hide()
        page.addWidget(self.progress)
        footer = QHBoxLayout()
        footer.setContentsMargins(22, 1, 19, 10)
        self.status = label("", "muted")
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        footer.addWidget(self.status, 1)
        self.show_output = self.button("打开结果", "Show results", self.reveal, "small")
        footer.addWidget(self.show_output)
        page.addLayout(footer)
        self.shortcuts = []
        for key, slot in (("Ctrl+O", self.choose_image), ("Ctrl+Return", self.preview),
                          ("Ctrl+Z", self.undo), ("Esc", self.cancel_line)):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(slot)
            self.shortcuts.append(shortcut)
        self.refresh()
        self.ready()

    def t(self, zh, en):
        return zh if self.zh else en

    def bind(self, widget, zh, en):
        self._strings.append((widget, zh, en))
        widget.setText(self.t(zh, en))
        return widget

    def title(self, zh, en, style="section"):
        return self.bind(label("", style), zh, en)

    def button(self, zh, en, slot, style=""):
        btn = self.bind(QPushButton(), zh, en)
        btn.setObjectName(style)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        return btn

    def _header(self, page):
        frame, top = card("header", 13)
        logo = label()
        logo.setPixmap(QPixmap.fromImage(mark(96)).scaled(36, 36, Qt.AspectRatioMode.KeepAspectRatio,
                                                          Qt.TransformationMode.SmoothTransformation))
        self.open_btn = self.button("打开图片", "Open image", self.choose_image, "primary")
        self.folder_btn = self.button("批量文件夹", "Open folder", self.choose_folder)
        self.panel_btn = self.button("组合图", "Multi-panel", lambda: self.choose_image(True))
        self.language = self.button("EN", "中文", self.switch_language, "small")
        news = self.button("版本记录", "Releases", lambda: QDesktopServices.openUrl(QUrl(RELEASES)), "small")
        top.addLayout(row(logo, label("Liji", "brand"), label(f"v{__version__}", "version"),
                          self.title("SEM 粒径分析", "SEM particle sizing", "muted"), None,
                          self.open_btn, self.folder_btn, self.panel_btn, news, self.language))
        page.addWidget(frame)

    def _viewer(self, body):
        frame, area = card(padding=14)
        body.addWidget(frame, 1)
        self.back = self.button("‹", "‹", lambda: self.files.setCurrentIndex(self.index - 1))
        self.next = self.button("›", "›", lambda: self.files.setCurrentIndex(self.index + 1))
        self.files = QComboBox()
        self.files.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.files.addItem(self.t("尚未导入图片", "No image selected"))
        self.files.currentIndexChanged.connect(self.change_image)
        self.original = self.button("对比原图", "Original", self.show_image, "small")
        self.original.setCheckable(True)
        self.view = ImageView()
        self.view.clicked.connect(self.click_view)
        self.fit_btn = self.button("适应窗口", "Fit", self.view.fit, "small")
        toolbar = row(self.back, self.files, self.next, self.original, self.fit_btn)
        toolbar.setStretch(1, 1)
        area.addLayout(toolbar)
        self.pages = QStackedWidget()
        empty, inner = card("empty")
        inner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint = label()
        hint.setPixmap(QPixmap.fromImage(mark(150)).scaled(66, 66, Qt.AspectRatioMode.KeepAspectRatio,
                                                         Qt.TransformationMode.SmoothTransformation))
        for widget in (hint, self.title("将图片或文件夹拖到这里", "Drop an image or a folder here", "dropTitle"),
                       label("TIFF   /   PNG   /   JPEG   /   BMP", "dropText"),
                       self.button("从电脑选择图片", "Browse images", self.choose_image)):
            inner.addWidget(widget, 0, Qt.AlignmentFlag.AlignHCenter)
        self.pages.addWidget(empty)
        self.pages.addWidget(self.view)
        area.addWidget(self.pages, 1)
        self.hint = self.title("滚轮缩放，拖动平移，预览后点击颗粒可剔除",
                               "Scroll to zoom, drag to pan, click a particle to exclude it.", "muted")
        self.hint.setWordWrap(True)
        self.undo_btn = self.button("撤销剔除", "Undo", self.undo, "small")
        hint_row = row(self.hint, self.undo_btn)
        hint_row.setStretch(0, 1)
        area.addLayout(hint_row)
        self.metrics = []
        grid = QGridLayout()
        for col, name in enumerate(("N", "D10", "D50", "D90")):
            caption = (self.title("颗粒数", "Particles", "muted") if not col
                       else label(name + "  (µm)", "muted"))
            value = label("—", "metric")
            grid.addWidget(caption, 0, col)
            grid.addWidget(value, 1, col)
            grid.setColumnStretch(col, 1)
            self.metrics.append(value)
        area.addLayout(grid)

    def _parameters(self, body):
        self.panel, box = card()
        self.panel.setFixedWidth(320)
        body.addWidget(self.panel)
        box.addWidget(self.title("比例尺", "Calibration"))
        self.scale = QLineEdit()
        self.scale.setPlaceholderText(self.t("输入实测值", "Measured value"))
        self.scale.textChanged.connect(self.invalidate)
        box.addLayout(row(self.scale, label("µm / px", "muted")))
        self.auto = self.button("识别标尺", "Detect bar", self.detect)
        self.manual_btn = self.button("标记两端", "Mark ends", self.mark_line)
        self.manual_btn.setCheckable(True)
        box.addLayout(row(self.auto, self.manual_btn))
        self.scale_help = self.title("批量分析时请确认所有图片的比例尺一致。", "Use one scale for all images in a folder.", "muted")
        self.scale_help.setWordWrap(True)
        box.addWidget(self.scale_help)
        box.addWidget(QFrame(objectName="rule"))
        box.addWidget(self.title("颗粒筛选", "Particle filters"))
        fields = QGridLayout()
        fields.setHorizontalSpacing(10)
        self.min_d, self.max_d = QDoubleSpinBox(), QDoubleSpinBox()
        for col, (control, value, zh, en) in enumerate(((self.min_d, 0.5, "最小", "Min"),
                                                        (self.max_d, 20.0, "最大", "Max"))):
            fields.addWidget(self.title(zh + " (µm)", en + " (µm)", "muted"), 0, col)
            control.setRange(0.0, 1000000)
            control.setDecimals(3)
            control.setSingleStep(0.1)
            control.setValue(value)
            control.valueChanged.connect(self.invalidate)
            fields.addWidget(control, 1, col)
        box.addLayout(fields)
        self.offset = QSpinBox()
        self.offset.setRange(-255, 255)
        self.offset.valueChanged.connect(self.invalidate)
        box.addLayout(row(self.title("阈值偏移", "Otsu offset", "muted"), None, self.offset))
        checks = QGridLayout()
        checks.setVerticalSpacing(10)
        self.ws, self.border, self.invert, self.adaptive = [QCheckBox() for _ in range(4)]
        for idx, (control, zh, en) in enumerate(((self.ws, "分水岭", "Watershed"),
                                                (self.border, "去除边缘", "Skip edges"),
                                                (self.invert, "暗色颗粒", "Dark grains"),
                                                (self.adaptive, "自适应", "Adaptive"))):
            self.bind(control, zh, en)
            control.setChecked(idx < 2)
            control.toggled.connect(self.invalidate)
            checks.addWidget(control, idx // 2, idx % 2)
        box.addLayout(checks)
        box.addStretch()
        box.addWidget(QFrame(objectName="rule"))
        self.destination = label("", "muted")
        self.destination.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        dest = row(self.destination, self.button("更改位置", "Save to…", self.change_folder, "small"))
        dest.setStretch(0, 1)
        box.addLayout(dest)
        self.preview_btn = self.button("预览当前图", "Preview image", self.preview, "accent")
        self.export_btn = self.button("分析并导出", "Analyze and export", self.export, "primary")
        box.addWidget(self.preview_btn)
        box.addWidget(self.export_btn)

    @property
    def index(self):
        return self.files.currentIndex()

    @property
    def rgb(self):
        return self.data.entries[self.index][1]

    def switch_language(self):
        self.zh = not self.zh
        if not self.test:
            self.prefs.setValue("language", "zh" if self.zh else "en")
        for widget, zh, en in self._strings:
            widget.setText(self.t(zh, en))
        self.scale.setPlaceholderText(self.t("输入实测值", "Measured value"))
        if not self.data:
            self.files.setItemText(0, self.t("尚未导入图片", "No image selected"))
        self.cancel_line()
        self.refresh()
        self.ready()

    def note(self, text):
        self.status.setToolTip(text)
        self.status.setText(text)

    def ready(self):
        if self.data:
            self.note(self.t("当前数据源", "Source") + "  ·  " + self.source.name)
        else:
            self.note(self.t("所有图像均在本机处理", "All image processing runs on your computer."))

    def refresh(self):
        loaded = self.data is not None
        busy = self.worker is not None
        self.progress.setVisible(busy)
        for b in (self.open_btn, self.folder_btn, self.panel_btn, self.language):
            b.setEnabled(not busy)
        self.panel.setEnabled(not busy)
        self.files.setEnabled(loaded and not busy)
        self.back.setEnabled(loaded and not busy and self.index > 0)
        self.next.setEnabled(loaded and not busy and self.index + 1 < len(self.data.entries))
        self.fit_btn.setEnabled(loaded)
        self.original.setEnabled(not busy and self.analysis is not None)
        self.undo_btn.setEnabled(not busy and bool(self.removed.get(self.index)))
        self.show_output.setEnabled(self.last_result is not None)
        self.offset.setEnabled(not self.adaptive.isChecked())
        multi = loaded and bool(self.data.bars)
        self.scale.setReadOnly(multi)
        for btn in (self.auto, self.manual_btn):
            btn.setEnabled(loaded and not multi)
        if multi:
            self.scale_help.setText(self.t("组合图模式，每个子图独立标定。", "Each panel has its own calibration."))
        else:
            self.scale_help.setText(self.t("批量分析时请确认所有图片的比例尺一致。",
                                           "Use one scale for all images in a folder."))
        self.preview_btn.setEnabled(loaded)
        self.export_btn.setEnabled(loaded)
        name = str(self.output) if self.output else self.t("默认保存到图片旁", "Beside source")
        self.destination.setToolTip(name)
        self.destination.setText(self.destination.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, 165))

    def error(self, message, detail=""):
        self.errors.append(detail or message)
        self.note(message)
        if not self.test:
            dialog = QMessageBox(QMessageBox.Icon.Warning, "Liji", message, parent=self)
            dialog.setTextFormat(Qt.TextFormat.PlainText)
            if detail:
                dialog.setDetailedText(detail)
            dialog.exec()

    def start(self, task, done):
        if self.worker:
            return
        self.worker = Worker(task)
        self._done = done
        self.worker.progress.connect(self.note)
        self.worker.finished.connect(self.finished)
        self.note(self.t("正在处理…", "Processing…"))
        self.refresh()
        self.worker.start()

    def finished(self):
        worker = self.worker
        self.worker = None
        worker.deleteLater()
        self.refresh()
        if worker.error:
            self.error(*worker.error)
            return
        try:
            self._done(worker.result)
        except Exception as exc:
            self.error(str(exc), traceback.format_exc())

    def closeEvent(self, event):
        if self.worker:
            event.ignore()
            self.note(self.t("请等待当前任务完成后再关闭窗口。", "Wait for the current task before closing."))
        else:
            super().closeEvent(event)

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if not self.worker and len(urls) == 1 and urls[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if not self.worker and event.mimeData().hasUrls():
            self.load(Path(event.mimeData().urls()[0].toLocalFile()))
            event.acceptProposedAction()

    def ask_length(self):
        text, ok = QInputDialog.getText(self, self.t("标尺长度", "Scale bar length"),
                                        self.t("输入图中标注的长度（如 20 µm 或 50 nm）",
                                               "Enter the printed length (e.g. 20 µm or 50 nm)"))
        if ok:
            return self.parse_scale(text)

    def parse_scale(self, value):
        from particle_analysis_cv import parse_scaling
        try:
            return parse_scaling(value)
        except Exception:
            self.error(self.t("请输入有效的正数，支持 µm、nm 和 mm。", "Enter a positive length in µm, nm or mm."))
            return None

    def choose_image(self, panels=False):
        if self.worker:
            return
        file, _ = QFileDialog.getOpenFileName(self, self.t("选择图片", "Select image"), "", FILTER)
        if not file:
            return
        length = self.ask_length() if panels else None
        if not panels or length:
            self.load(Path(file), length)

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, self.t("批量分析", "Select folder"))
        if folder:
            self.load(Path(folder))

    def change_folder(self):
        folder = QFileDialog.getExistingDirectory(self, self.t("选择结果保存位置", "Output location"),
                                                   str(self.output or ""))
        if folder:
            self.output = Path(folder)
            self.refresh()

    def load(self, path, length=None):
        if self.worker:
            return
        if self.removed and any(self.removed.values()) and not self.test:
            if QMessageBox.question(self, "Liji", self.t("切换图片会清除当前剔除记录，是否继续？",
                                                          "Opening a new input clears the current exclusions. Continue?")) != QMessageBox.StandardButton.Yes:
                return
        self.start(lambda jobs, report: jobs.open_data(path, length), lambda data: self.loaded(path, data))

    def loaded(self, path, data):
        self.source, self.data = path, data
        self.last_result = None
        self.removed.clear()
        self.files.blockSignals(True)
        self.files.clear()
        for i, entry in enumerate(data.entries, 1):
            self.files.addItem(f"{i} / {len(data.entries)}    {entry[0]}")
        self.files.blockSignals(False)
        self.scale.clear()
        self.pages.setCurrentWidget(self.view)
        self.change_image()
        if not data.bars:
            self.note(self.t("请先输入比例尺，或通过标尺校准。", "Enter µm/px or calibrate using a scale bar."))

    def change_image(self):
        if not self.data or self.index < 0:
            return
        self.cancel_line()
        self.invalidate()
        if self.data.bars:
            bar, _ = self.data.bars[self.index]
            self.scale.setText(f"{bar[0] / bar[1]:.10g}")
            self.view.line((bar[3], bar[2]), (bar[4], bar[2]))
        else:
            self.view.guide.hide()
        self.view.fit()
        self.ready()

    def invalidate(self):
        self.analysis = self.overlay = self.filtered = None
        self.original.setChecked(False)
        for value in self.metrics:
            value.setText("—")
        if self.data:
            self.view.guide.hide()
            self.show_image()
            self.note(self.t("参数已更新，请重新预览。", "Settings changed. Preview again."))
        self.refresh()

    def show_image(self):
        if self.data:
            image = self.rgb if self.original.isChecked() or self.overlay is None else self.overlay
            self.view.set_image(image)

    def detect(self):
        self.cancel_line()
        self.original.setChecked(True)
        self.show_image()
        rgb = self.rgb
        self.start(lambda jobs, report: jobs.detect_bar(rgb), self.detected)

    def detected(self, bar):
        self.set_distance((bar["left"], bar["row"]), (bar["right"], bar["row"]))

    def cancel_line(self):
        self.manual = None
        self.manual_btn.setChecked(False)
        self.view.guide.hide()
        if self.data:
            self.ready()

    def mark_line(self, checked):
        self.cancel_line()
        if checked:
            self.manual = []
            self.manual_btn.setChecked(True)
            self.original.setChecked(True)
            self.show_image()
            self.note(self.t("点击标尺的两个端点，按 Esc 取消。", "Click both ends of the bar. Esc cancels."))

    def set_distance(self, start, end):
        distance = math.dist(start, end)
        if distance < 1:
            self.error(self.t("两端点距离不足一个像素。", "Select two distinct endpoints."))
            return
        self.view.line(start, end)
        length = self.ask_length()
        if length:
            self.scale.setText(f"{length / distance:.12g}")
            self.view.line(start, end)
            self.note(f"{length:g} µm  /  {distance:.2f} px  =  {self.scale.text()} µm/px")
        else:
            self.view.guide.hide()
            self.ready()

    def click_view(self, x, y):
        if self.worker:
            return
        if self.manual is not None:
            if not self.manual:
                self.manual.append((x, y))
                self.view.line((x - 1, y), (x + 1, y))
                self.note(self.t("再点击标尺的另一端。", "Now click the other end."))
            else:
                start = self.manual[0]
                self.cancel_line()
                self.set_distance(start, (x, y))
            return
        if self.analysis is None or self.original.isChecked() or self.filtered.empty:
            return
        r, c = int(y), int(x)
        if r >= self.analysis.labels.shape[0] or c >= self.analysis.labels.shape[1]:
            return
        hit = self.filtered[self.filtered["mask_index"] == self.analysis.labels[r, c] - 1]
        if not hit.empty:
            p = hit.iloc[0]
            self.removed.setdefault(self.index, []).append((float(p["centroid-0"]), float(p["centroid-1"])))
            self.render_preview(self.analysis)

    def undo(self):
        if self.worker or not self.removed.get(self.index):
            return
        self.removed[self.index].pop()
        if self.analysis is not None:
            self.render_preview(self.analysis)
        self.refresh()

    def settings(self, indices):
        scaling = self.parse_scale(self.scale.text())
        if not scaling:
            self.scale.setFocus()
            return None
        common = dict(scaling=scaling, min_d=self.min_d.value(), max_d=self.max_d.value(),
                      offset=0 if self.adaptive.isChecked() else self.offset.value(),
                      invert=self.invert.isChecked(), adaptive=self.adaptive.isChecked(),
                      watershed=self.ws.isChecked(), drop_border=self.border.isChecked())
        try:
            return [self.data.settings(i, common, self.removed) for i in indices]
        except ValueError as exc:
            self.error(str(exc))

    def preview(self):
        if self.worker or not self.data:
            return
        settings = self.settings([self.index])
        if settings:
            self.cancel_line()
            rgb = self.rgb
            self.start(lambda jobs, report: jobs.preview(rgb, settings[0]), self.render_preview)

    def render_preview(self, analysis):
        self.analysis = analysis
        self.filtered, self.overlay, stats, removed = analysis.filtered(self.removed.get(self.index, ()))
        self.original.setChecked(False)
        self.show_image()
        self.refresh()
        if stats:
            for i, (widget, value) in enumerate(zip(self.metrics, stats)):
                widget.setText(str(value) if i == 0 else f"{value:.3f}")
            self.note(self.t(f"预览完成，已手动剔除 {removed} 个颗粒。", f"Preview ready. Excluded {removed} particles."))
        else:
            for widget in self.metrics:
                widget.setText("—")
            self.note(self.t("没有符合条件的颗粒，请调整参数。", "No particles found. Adjust the filters."))

    def export(self):
        if self.worker or not self.data:
            return
        settings = self.settings(range(len(self.data.entries)))
        if settings:
            self.cancel_line()
            folder = self.output or (self.source if self.source.is_dir() else self.source.parent)
            data = self.data
            self.start(lambda jobs, report: jobs.export(data, settings, folder, report), self.exported)

    def exported(self, result):
        self.last_result, count, warnings = result
        self.refresh()
        total = len(self.data.entries)
        self.note(self.t(f"已导出 {count}/{total} 个对象，点击右侧查看结果。",
                         f"Exported {count}/{total}. Open the results folder on the right."))
        if warnings and not self.test:
            QMessageBox.warning(self, "Liji", "\n".join(warnings))

    def reveal(self):
        if self.last_result and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last_result))):
            self.error(str(self.last_result))


def create_app():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Liji")
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    palette = app.palette()
    for role, color in (("Window", "#F0F4F6"), ("Base", "#FFFFFF"), ("Text", "#183242"),
                        ("WindowText", "#183242"), ("Button", "#FFFFFF"), ("ButtonText", "#183242"),
                        ("Highlight", "#08786F"), ("HighlightedText", "#FFFFFF")):
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(STYLE)
    return app


def main():
    os.environ["MPLBACKEND"] = "Agg"
    test = "--self-test" in sys.argv
    if test:
        if sys.stderr is not None:
            import faulthandler
            faulthandler.enable()
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    app = create_app()
    win = MainWindow(test=test)
    win.show()
    if sys.platform == "darwin":
        # Initialize the macOS native extension loaders and font manager on the main thread.
        app.processEvents()
        import desktop_jobs
    if test:
        from desktop_smoke import run
        return run(app, win, Path(sys.argv[sys.argv.index("--self-test") + 1]))
    if len(sys.argv) == 2 and Path(sys.argv[1]).exists():
        QTimer.singleShot(0, lambda: win.load(Path(sys.argv[1])))
    return app.exec()


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
