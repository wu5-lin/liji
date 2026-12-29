"""Liji desktop UI. Keeping numerical imports in the worker lets the window open first."""
import math
import os
from pathlib import Path
import sys
import traceback

from PySide6.QtCore import QLocale, QSize, QSettings, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QKeySequence, QPalette, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSlider, QStackedWidget,
    QVBoxLayout, QWidget,
)

from desktop_art import INK, TEAL, glyph, icon, import_art
from desktop_widgets import DiameterInput, Distribution, DropZone, ImageView, OffsetInput, Option, mark
from desktop_style import STYLE
from desktop_measure import MeasurePanel
from desktop_particles import ParticleEditor
from desktop_project import Project
import desktop_batch
from desktop_quality import review
from desktop_roi import RoiPanel
from liji_version import __version__

RELEASES = "https://github.com/wu5-lin/liji/releases"
FILTER = "Images (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.PNG *.JPG *.JPEG *.TIF *.TIFF *.BMP)"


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


def divider(height):
    widget = QFrame(objectName="divider")
    widget.setFixedHeight(height)
    return widget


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
        self._strings = []
        self._tips = []
        self.errors = []
        self.prefs = QSettings("wu5-lin", "Liji")
        default = "zh" if QLocale.system().language() == QLocale.Language.Chinese else "en"
        self.zh = self.prefs.value("language", default) == "zh"
        self.setWindowTitle(f"Liji   v{__version__}")
        self.setWindowIcon(QIcon(QPixmap.fromImage(mark())))
        self.setAcceptDrops(True)
        self.setMinimumSize(860, 545)
        screen = self.screen().availableGeometry()
        self.resize(min(1220, screen.width() - 48), min(806, screen.height() - 64))
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        page = QVBoxLayout(root)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        self.project = Project(self)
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
        footer.setContentsMargins(22, 0, 20, 10)
        self.dot = label("", "dot")
        self.dot.setFixedSize(8, 8)
        footer.addWidget(self.dot)
        footer.setSpacing(9)
        self.status = label("", "muted")
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        footer.addWidget(self.status, 1)
        self.lock = label()
        self.lock.setPixmap(glyph("lock", "#637B86", 15))
        self.privacy = self.title("本机处理", "On-device processing", "muted")
        footer.addWidget(self.lock)
        footer.addWidget(self.privacy)
        self.show_output = self.button("打开结果", "Show results", self.reveal, "link", "folder")
        footer.addWidget(self.show_output)
        page.addLayout(footer)
        self.shortcuts = []
        self.measure.lines.currentIndexChanged.connect(self.project.changed)
        self.measure.spacing.valueChanged.connect(self.project.changed)
        for key, slot in (("Ctrl+O", self.choose_image), ("Ctrl+Return", self.preview),
                          ("Ctrl+Shift+O", self.project.choose), ("Ctrl+S", self.project.save),
                          ("Ctrl+Shift+S", lambda: self.project.save(as_new=True)),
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

    def button(self, zh, en, slot, style="", symbol=None):
        btn = self.bind(QPushButton(), zh, en)
        btn.setObjectName(style)
        if symbol:
            color = "#FFFFFF" if style == "primary" else TEAL if style == "accent" else INK
            btn.setIcon(icon(symbol, color))
            btn.setIconSize(QSize(17, 17))
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(slot)
        return btn

    def tool(self, symbol, zh, en, slot):
        btn = self.button("", "", slot, "tool", symbol)
        self._tips.append((btn, zh, en))
        btn.setAccessibleName(self.t(zh, en))
        btn.setToolTip(self.t(zh, en))
        return btn

    def _header(self, page):
        frame, top = card("header", 12)
        top.setContentsMargins(20, 12, 18, 12)
        logo = label()
        pix = QPixmap.fromImage(mark(108))
        pix.setDevicePixelRatio(3)
        logo.setPixmap(pix)
        version = label(f"v{__version__}", "version")
        version.setFixedHeight(23)
        self.subtitle = self.title("图像测量", "Image measurement", "muted")
        self.project_btn = self.button("项目 ▾", "Project ▾", self.project.menu, "nav")
        self.open_btn = self.button("打开图片", "Open image", self.choose_image, "nav", "image")
        self.folder_btn = self.button("批量文件夹", "Open folder", self.choose_folder, "nav", "folder")
        self.panel_btn = self.button("组合图", "Multi-panel", lambda: self.choose_image(True), "nav", "panels")
        self.language = self.button("EN", "中文", self.switch_language, "small", "language")
        self.news = self.button("版本记录", "Releases", lambda: QDesktopServices.openUrl(QUrl(RELEASES)), "nav", "history")
        top.addLayout(row(logo, label("Liji", "brand"), version, self.subtitle, None,
                          self.project_btn, self.open_btn, self.folder_btn, self.panel_btn,
                          divider(20), self.news, self.language))
        page.addWidget(frame)

    def _viewer(self, body):
        column = QVBoxLayout()
        column.setSpacing(12)
        body.addLayout(column, 1)
        frame, area = card(padding=12)
        area.setSpacing(9)
        column.addWidget(frame, 1)
        self.toolbar = QWidget()
        tools = QVBoxLayout(self.toolbar)
        tools.setContentsMargins(0, 0, 0, 0)
        self.back = self.tool("left", "上一张", "Previous image", lambda: self.files.setCurrentIndex(self.index - 1))
        self.next = self.tool("right", "下一张", "Next image", lambda: self.files.setCurrentIndex(self.index + 1))
        self.files = QComboBox()
        self.files.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.files.currentIndexChanged.connect(self.change_image)
        self.dimensions = label("", "muted")
        self.original = self.button("原图", "Original", self.show_image, "tab")
        self.segmented = self.button("分割图", "Outlines", self.show_image, "tab")
        modes = QButtonGroup(self)
        for button in (self.original, self.segmented):
            button.setCheckable(True)
            modes.addButton(button)
        self.original.setChecked(True)
        switch, tabs = card("switch", 3)
        tabs.addLayout(row(self.original, self.segmented))
        toolbar = row(self.back, self.next, divider(18), self.files, self.dimensions, switch)
        toolbar.setStretch(3, 1)
        tools.addLayout(toolbar)
        area.addWidget(self.toolbar)
        self.pages = QStackedWidget()
        empty = DropZone(objectName="empty")
        inner = QVBoxLayout(empty)
        inner.setSpacing(12)
        inner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        art = label()
        art.setPixmap(import_art())
        self.browse = self.button("选择图片", "Browse images", self.choose_image, "primary", "image")
        self.browse.setMinimumWidth(144)
        for item in (art, self.title("拖入图片或文件夹", "Drop an image or folder here", "dropTitle"),
                     label("TIFF   ·   PNG   ·   JPEG   ·   BMP", "dropText"), self.browse):
            inner.addWidget(item, 0, Qt.AlignmentFlag.AlignHCenter)
        self.pages.addWidget(empty)
        self.view = ImageView()
        self.view.clicked.connect(self.click_view)
        self.pages.addWidget(self.view)
        area.addWidget(self.pages, 1)
        self.view_tools = QWidget()
        strip = QVBoxLayout(self.view_tools)
        strip.setContentsMargins(0, 0, 0, 0)
        self.zoom_out = self.tool("minus", "缩小", "Zoom out", lambda: self.view.zoom(-1))
        self.zoom_in = self.tool("plus", "放大", "Zoom in", lambda: self.view.zoom(1))
        self.ratio = label("", "zoom")
        self.ratio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.ratio.setMinimumWidth(48)
        self.fit_btn = self.tool("fit", "适应窗口", "Fit image", self.view.fit)
        self.view.zoom_changed.connect(self.zoom_updated)
        self.hint = label("", "hint")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.undo_btn = self.button("撤销", "Undo", self.undo, "small", "undo")
        self.measure_undo = self.button("撤销", "Undo", self.undo, "small", "undo")
        self.roi_undo = self.button("撤销", "Undo", self.undo, "small", "undo")
        hint_row = row(self.zoom_out, self.ratio, self.zoom_in, divider(18),
                       self.fit_btn, self.hint, self.undo_btn, self.measure_undo, self.roi_undo)
        hint_row.setStretch(5, 1)
        self.editor = ParticleEditor(self)
        strip.addWidget(self.editor)
        strip.addLayout(hint_row)
        area.addWidget(self.view_tools)
        self._results(column)
        self.roi_stats, stats = card("results", 14)
        grid = QGridLayout()
        self.roi_values = []
        for col, (zh, en) in enumerate((("面积占比", "Area fraction"), ("目标像素", "Target px"),
                                         ("有效像素", "Valid px"), ("完整连通域", "Interior count"))):
            grid.addWidget(self.title(zh, en, "caption"), 0, col)
            value = label("—", "count" if col == 0 else "metric")
            self.roi_values.append(value)
            grid.addWidget(value, 1, col)
            grid.setColumnStretch(col, 1)
        stats.addLayout(grid)
        column.addWidget(self.roi_stats)

    def zoom_updated(self, percent, step):
        self.ratio.setText(f"{percent}%")
        self.zoom_out.setEnabled(step > 0)
        self.zoom_in.setEnabled(step < 20)

    def _results(self, column):
        results, content = card("results", 16)
        column.addWidget(results)
        cells = QHBoxLayout()
        cells.setSpacing(16)
        content.addLayout(cells)
        self.metrics = []
        for name in ("N", "D10", "D50", "D90"):
            cell = QVBoxLayout()
            cell.setSpacing(3)
            if name == "N":
                caption = self.title("颗粒数", "Particles", "caption")
            else:
                caption = label(name + "  (µm)", "caption")
                cells.addWidget(divider(41))
            value = label("—", "count" if name == "N" else "metric")
            cell.addWidget(caption)
            cell.addWidget(value)
            cells.addLayout(cell, 1)
            self.metrics.append(value)
        self.chart = Distribution()
        self.chart_title = self.title("粒径分布 (µm)", "Size distribution (µm)", "caption")
        self.chart_rule = divider(41)
        chart = QVBoxLayout()
        chart.setSpacing(3)
        chart.addWidget(self.chart_title)
        chart.addWidget(self.chart)
        cells.addWidget(self.chart_rule)
        cells.addLayout(chart, 2)
        self.results = results

    def _section(self, zh, en, symbol):
        lead = label()
        lead.setPixmap(glyph(symbol, TEAL, 20))
        return row(lead, self.title(zh, en), None)

    def _parameters(self, body):
        self.panel, panel = card(padding=18)
        self.panel.setFixedWidth(332)
        body.addWidget(self.panel)
        switch, tabs = card("switch", 3)
        self.grains_btn = self.button("粒径分析", "Particles", self.switch_mode, "tab")
        self.geometry_btn = self.button("几何测量", "Measure", self.switch_mode, "tab")
        self.roi_btn = self.button("ROI", "ROI", self.switch_mode, "tab")
        self._tips.append((self.roi_btn, "局部分析与面积占比", "Local analysis and area fraction"))
        self.roi_btn.setToolTip(self.t(*self._tips[-1][1:]))
        modes = QButtonGroup(self)
        for button in (self.grains_btn, self.geometry_btn, self.roi_btn):
            button.setCheckable(True)
            modes.addButton(button)
        self.grains_btn.setChecked(True)
        tabs.addLayout(row(self.grains_btn, self.geometry_btn, self.roi_btn))
        panel.addWidget(switch)
        self.settings_area = QScrollArea(objectName="settings")
        self.settings_area.setWidgetResizable(True)
        self.settings_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        controls = QWidget(objectName="controls")
        box = QVBoxLayout(controls)
        self.settings_layout = box
        box.setContentsMargins(0, 0, 2, 0)
        box.setSpacing(12)
        self.settings_area.setWidget(controls)
        panel.addWidget(self.settings_area, 1)
        calibration = self._section("比例尺标定", "Scale", "ruler")
        self.quality_btn = self.button("精度复核", "Checks", lambda: review(self), "link")
        calibration.addWidget(self.quality_btn)
        box.addLayout(calibration)
        self.scale = QLineEdit()
        self.scale.setPlaceholderText(self.t("输入实测值", "Measured value"))
        self.scale.textChanged.connect(self.calibration_changed)
        box.addLayout(row(self.scale, label("µm / px", "muted")))
        self.auto = self.button("识别标尺", "Detect bar", self.detect, "", "detect")
        self.manual_btn = self.button("标记两端", "Mark ends", self.mark_line, "", "mark")
        self.manual_btn.setCheckable(True)
        for button in (self.auto, self.manual_btn):
            button.setMinimumWidth(1)
        box.addLayout(row(self.auto, self.manual_btn))
        self.scale_help = label("", "muted")
        self.scale_help.setWordWrap(True)
        box.addWidget(self.scale_help)
        box.addWidget(QFrame(objectName="rule"))
        self.measure = MeasurePanel(self)
        box.addWidget(self.measure)
        self.roi = RoiPanel(self)
        box.addWidget(self.roi)
        self.filters = QWidget()
        box.addWidget(self.filters)
        box.addStretch()
        box = QVBoxLayout(self.filters)
        self.filter_layout = box
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(12)
        filters = self._section("颗粒筛选", "Filters", "sliders")
        self.batch_btn = self.button("批量 ▾", "Batch ▾", lambda: desktop_batch.batch_menu(self), "link")
        filters.addWidget(self.batch_btn)
        box.addLayout(filters)
        fields = QGridLayout()
        fields.setHorizontalSpacing(12)
        fields.setVerticalSpacing(6)
        self.min_d, self.max_d = DiameterInput(), DiameterInput()
        for col, (control, value, zh, en) in enumerate(((self.min_d, 0.5, "最小粒径", "Minimum"),
                                                        (self.max_d, 20.0, "最大粒径", "Maximum"))):
            fields.addWidget(self.title(zh + " (µm)", en + " (µm)", "caption"), 0, col)
            control.setRange(0.0, 1000000)
            control.setDecimals(3)
            control.setSingleStep(0.1)
            control.setValue(value)
            control.valueChanged.connect(self.invalidate)
            fields.addWidget(control, 1, col)
        box.addLayout(fields)
        self.offset = OffsetInput()
        self.offset.setRange(-255, 255)
        self.offset.setFixedWidth(76)
        self.offset_slider = QSlider(Qt.Orientation.Horizontal)
        self.offset_slider.setRange(self.offset.minimum(), self.offset.maximum())
        self.offset_slider.setValue(self.offset.value())
        self.offset_slider.setTracking(False)
        self.offset_slider.valueChanged.connect(self.offset.setValue)
        self.offset.valueChanged.connect(self.offset_slider.setValue)
        self.offset.valueChanged.connect(self.invalidate)
        box.addLayout(row(self.title("阈值偏移", "Otsu offset", "caption"), self.offset_slider, self.offset))
        checks = QGridLayout()
        checks.setVerticalSpacing(11)
        checks.setHorizontalSpacing(12)
        self.ws, self.border, self.invert, self.adaptive = [Option() for _ in range(4)]
        for idx, (control, zh, en) in enumerate(((self.ws, "分水岭", "Watershed"),
                                                (self.border, "去除边缘", "Skip edges"),
                                                (self.invert, "暗色颗粒", "Dark grains"),
                                                (self.adaptive, "自适应阈值", "Adaptive"))):
            self.bind(control, zh, en)
            control.setCursor(Qt.CursorShape.PointingHandCursor)
            control.setChecked(idx < 2)
            control.toggled.connect(self.invalidate)
            checks.addWidget(control, idx // 2, idx % 2)
        box.addLayout(checks)
        box.addWidget(self.editor.reset_btn)
        panel.addWidget(QFrame(objectName="rule"))
        self.destination = label("", "muted")
        self.destination.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        folder = label()
        folder.setPixmap(glyph("folder", "#637B86", 17))
        dest = row(folder, self.destination, self.button("更改位置", "Save to…", self.change_folder, "link"))
        dest.setStretch(1, 1)
        panel.addLayout(dest)
        self.preview_btn = self.button("预览当前图", "Preview image", self.preview, "accent", "view")
        self.export_btn = self.button("分析并导出", "Analyze and export", self.export, "primary", "export")
        panel.addWidget(self.preview_btn)
        panel.addWidget(self.export_btn)
        self.measure_export = self.button("导出测量 CSV", "Export CSV", self.measure.export, "primary", "export")
        panel.addWidget(self.measure_export)
        self.roi_preview = self.button("预览面积占比", "Preview ROI", self.preview, "accent", "view")
        self.roi_export = self.button("导出当前 ROI", "Export current ROI", self.roi.export, "primary", "export")
        panel.addWidget(self.roi_preview)
        panel.addWidget(self.roi_export)

    def switch_mode(self):
        self.cancel_line()
        self.settings_area.verticalScrollBar().setValue(0)
        if self.data:
            if self.roi_btn.isChecked() and self.roi.result is not None:
                self.segmented.setChecked(True)
            elif not self.grains_btn.isChecked():
                self.original.setChecked(True)
            elif self.analysis is not None:
                self.segmented.setChecked(True)
            self.show_image()
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "chart"):
            self._adapt()

    def _adapt(self):
        self.subtitle.setVisible(self.width() >= 1150)
        self.news.setVisible(self.width() >= 1020)
        spacing = max(4, min(12, (self.height() - 610) // 11))
        self.settings_layout.setSpacing(spacing)
        self.filter_layout.setSpacing(spacing)
        self.panel.layout().setSpacing(7 if self.height() < 690 else 11)
        self._adapt_help()
        for item in (self.chart, self.chart_title, self.chart_rule, self.dimensions):
            item.setVisible(self.width() >= 1010)
        self.hint.setVisible(self.width() >= 1080)

    def _adapt_help(self):
        shared = self.data and (self.data.bars or len(self.data.entries) > 1)
        self.scale_help.setVisible(self.height() >= 680 or self.geometry_btn.isChecked() or bool(shared))
        self.measure.history.setMaximumHeight(max(88, min(140, self.height() - 635)))
        self.measure.layout().setSpacing(5 if self.height() < 690 else 10)
        self.roi.layout().setSpacing(4 if self.height() < 700 else 10)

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
        for button, zh, en in self._tips:
            button.setToolTip(self.t(zh, en))
            button.setAccessibleName(self.t(zh, en))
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
            self.note(self.t("就绪", "Ready"))

    def refresh(self):
        loaded = self.data is not None
        busy = self.worker is not None
        self.progress.setVisible(busy)
        if self.dot.property("busy") != busy:
            self.dot.setProperty("busy", busy)
            self.dot.style().unpolish(self.dot)
            self.dot.style().polish(self.dot)
        for widget in (self.toolbar, self.view_tools):
            widget.setVisible(loaded)
        for b in (self.open_btn, self.folder_btn, self.panel_btn, self.language, self.browse, self.project_btn):
            b.setEnabled(not busy)
        self.panel.setEnabled(not busy)
        self.files.setEnabled(loaded and not busy)
        self.back.setEnabled(loaded and not busy and self.index > 0)
        self.next.setEnabled(loaded and not busy and self.index + 1 < len(self.data.entries))
        self.fit_btn.setEnabled(loaded)
        self.original.setEnabled(not busy and self.manual is None)
        self.segmented.setEnabled(not busy and self.analysis is not None and self.manual is None)
        self.hint.setText(self.t("滚轮缩放，拖动平移", "Scroll to zoom, drag to pan"))
        self.show_output.setVisible(self.last_result is not None)
        self.lock.setVisible(self.last_result is None)
        self.privacy.setVisible(self.last_result is None)
        multi = loaded and bool(self.data.bars)
        self.scale.setEnabled(loaded)
        self.quality_btn.setEnabled(loaded)
        self.quality_btn.setText(self.t("精度复核", "Checks") + (" •" if self.index in self.project.calibration
                                    or self.project.sensitivity else ""))
        self.scale.setReadOnly(multi)
        for btn in (self.auto, self.manual_btn):
            btn.setEnabled(loaded and not multi)
        if multi:
            self.scale_help.setText(self.t("组合图模式，每个子图独立标定。", "Each panel has its own calibration."))
        elif loaded and len(self.data.entries) > 1:
            self.scale_help.setText(self.t("请确认所有图片使用相同比例尺。", "Use one scale for all images in a folder."))
        else:
            self.scale_help.setText(self.t("可直接输入比例尺，或用图中标尺标定。", "Enter a scale or use the image’s scale bar."))
        self.preview_btn.setEnabled(loaded)
        self.export_btn.setEnabled(loaded)
        self.batch_btn.setEnabled(loaded and not self.project.pending)
        n_groups = len(set(self.project.groups) - {""})
        self.batch_btn.setText(self.t(f"{n_groups} 组 ▾", f"{n_groups} groups ▾") if n_groups
                               else self.t("批量 ▾", "Batch ▾"))
        self.export_btn.setText(self.t("对比并导出", "Compare and export") if n_groups
                                else self.t("分析并导出", "Analyze and export"))
        name = str(self.output) if self.output else self.t("默认保存到图片旁", "Beside source")
        self.destination.setToolTip(name)
        self.destination.setText(self.destination.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, 165))
        self.measure.refresh()
        self.roi.refresh()
        self.editor.refresh()
        self.project.changed()
        self._adapt_help()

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
        elif not self.allow_discard():
            event.ignore()
        else:
            super().closeEvent(event)

    def allow_discard(self):
        if self.project.path:
            dirty = not self.project.autosave() or self.project.pending
        else:
            dirty = (self.measure.dirty or self.editor.dirty or self.project.pending
                     or any(self.roi.history.values()) or self.project.calibration or self.project.groups)
        if self.test or not dirty:
            return True
        buttons = QMessageBox.StandardButton
        choices = buttons.Discard | buttons.Cancel
        if self.project.pending:
            prompt = self.t("仍有未完成的取点。取消以返回绘制，或放弃未保存的工作。",
                            "Drawing in progress. Cancel to finish drawing or discard unsaved work.")
        else:
            choices |= buttons.Save
            prompt = self.t("是否将未保存的工作保存为项目？", "Save your work as a project?")
        choice = QMessageBox.question(self, "Liji", prompt, choices, buttons.Cancel)
        if choice == buttons.Save:
            return self.project.save(as_new=self.project.save_error)
        return choice == buttons.Discard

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
        if self.worker or not self.allow_discard():
            return
        if path.suffix.lower() == ".liji" and not path.is_dir():
            self.project.open(path)
            return
        self.start(lambda jobs, report: jobs.open_data(path, length), lambda data: self.loaded(path, data))

    def loaded(self, path, data):
        self.project.reset()
        self.source, self.data = path, data
        self.last_result = None
        self.editor.clear()
        self.measure.clear()
        self.roi.history.clear()
        self.roi.result = None
        self.roi.pending.clear()
        self.files.blockSignals(True)
        self.files.clear()
        for i, entry in enumerate(data.entries, 1):
            self.files.addItem(f"{i} / {len(data.entries)}    {entry[0]}")
        self.files.blockSignals(False)
        self.roi.sync_depth(new_source=True)
        self.scale.clear()
        self.settings_area.verticalScrollBar().setValue(0)
        self.pages.setCurrentWidget(self.view)
        self.change_image()
        if not data.bars and self.grains_btn.isChecked():
            self.note(self.t("请先输入比例尺，或通过标尺校准。", "Enter µm/px or calibrate using a scale bar."))

    def change_image(self):
        if not self.data or self.index < 0:
            return
        self.cancel_line()
        self.invalidate()
        h, w = self.rgb.shape[:2]
        self.dimensions.setText(f"{w} × {h} px")
        self.files.setToolTip(self.files.currentText())
        if self.data.bars:
            bar, _ = self.data.bars[self.index]
            self.scale.setText(f"{bar[0] / bar[1]:.10g}")
            self.view.line((bar[3], bar[2]), (bar[4], bar[2]))
        else:
            self.view.guide.hide()
        self.view.fit()
        self.ready()

    def invalidate(self):
        self.editor.pending.clear()
        self.analysis = self.overlay = self.filtered = None
        self.roi.result = None
        self.original.setChecked(True)
        self.chart.set_values()
        for value in self.metrics:
            value.setText("—")
        if self.data:
            self.view.guide.hide()
            self.show_image()
            if not self.grains_btn.isChecked():
                self.ready()
            else:
                self.note(self.t("参数已更新，请重新预览。", "Settings changed. Preview again."))
        self.refresh()

    def calibration_changed(self):
        if self.data and not self.data.bars and any(self.measure.records.values()):
            self.measure.dirty = True
        self.invalidate()

    def show_image(self, clicked=False):
        if self.data:
            if clicked:
                self.editor.pending.clear()
            overlay = self.overlay
            if self.roi_btn.isChecked():
                overlay = self.roi.result.overlay if self.roi.result is not None else None
            image = self.rgb if self.original.isChecked() or overlay is None else overlay
            self.view.set_image(image)
            if clicked:
                self.refresh()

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
        self.editor.pending.clear()
        self.measure.pending.clear()
        self.roi.pending.clear()
        self.manual_btn.setChecked(False)
        self.view.guide.hide()
        self.refresh()
        if self.data:
            self.ready()

    def mark_line(self, checked):
        self.cancel_line()
        if checked:
            self.manual = []
            self.manual_btn.setChecked(True)
            self.original.setChecked(True)
            self.refresh()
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
        if self.roi_btn.isChecked() and self.data:
            self.roi.click(x, y)
            return
        if self.geometry_btn.isChecked() and self.data:
            self.measure.click(x, y)
            return
        self.editor.click(x, y)

    @property
    def removed(self):
        """Desktop exclusions by image, separate from legacy centroid matching."""
        return {i: [e for e in edits if e.kind == "exclude"]
                for i, (_, edits) in self.editor.history.items() if any(e.kind == "exclude" for e in edits)}

    def undo(self):
        if self.roi_btn.isChecked() and not self.worker:
            self.roi.undo()
            return
        if self.geometry_btn.isChecked() and not self.worker:
            self.measure.undo()
            return
        if not self.worker:
            self.editor.undo()

    def settings(self, indices):
        scaling = self.parse_scale(self.scale.text())
        if not scaling:
            self.scale.setFocus()
            return None
        try:
            common = dict(scaling=scaling, **desktop_batch.capture(self).options())
            return [self.project.settings(i, self.editor.settings(i, self.data.settings(i, common, {})))
                    for i in indices]
        except ValueError as exc:
            self.error(str(exc))

    def preview(self):
        if self.worker or not self.data:
            return
        if self.roi_btn.isChecked():
            self.roi.preview()
            return
        if self.geometry_btn.isChecked():
            if self.measure.kind == "area" and len(self.measure.pending) >= 3:
                self.measure.finish()
            return
        if self.editor.pending:
            if self.editor.finish_btn.isEnabled() and self.editor.kind in ("redraw", "add"):
                self.editor.finish()
            return
        settings = self.settings([self.index])
        if settings:
            self.cancel_line()
            rgb = self.rgb
            self.start(lambda jobs, report: jobs.preview(rgb, settings[0]), self.render_preview)

    def render_preview(self, analysis):
        self.analysis = analysis
        self.filtered, self.overlay, stats, removed = analysis.filtered(())
        self.segmented.setChecked(True)
        self.chart.set_values(self.filtered["equivalent_diameter_area"] if stats else None)
        self.show_image()
        self.refresh()
        if stats:
            for i, (widget, value) in enumerate(zip(self.metrics, stats)):
                widget.setText(str(value) if i == 0 else f"{value:.3f}")
            self.note(self.t(f"预览完成，已剔除 {removed} 个颗粒。", f"Preview ready. Excluded {removed} particles.")
                      if removed else self.t("预览完成", "Preview ready"))
        else:
            for widget in self.metrics:
                widget.setText("—")
            self.note(self.t("没有符合条件的颗粒，请调整参数。", "No particles found. Adjust the filters."))

    def export(self):
        if self.worker or not self.data or self.editor.pending:
            return
        settings = self.settings(range(len(self.data.entries)))
        if settings:
            self.cancel_line()
            folder = self.output or (self.source if self.source.is_dir() else self.source.parent)
            data = self.data
            groups = self.project.groups
            self.start(lambda jobs, report: jobs.export(data, settings, folder, report, groups), self.exported)

    def exported(self, result):
        self.last_result, count, warnings = result
        if not warnings:
            self.editor.saved = self.editor.history.copy()
        self.refresh()
        total = len(self.data.entries)
        self.note(self.t(f"已导出 {count}/{total} 个对象，点击右侧查看结果。",
                         f"Exported {count}/{total}. Open the results folder on the right."))
        if warnings and not self.test:
            QMessageBox.warning(self, "Liji", "\n".join(warnings))
        if self.project.groups and not self.test:
            desktop_batch.show_results(self, self.last_result)

    def reveal(self):
        if self.last_result and not QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last_result))):
            self.error(str(self.last_result))


def create_app():
    app = QApplication.instance() or QApplication(sys.argv)
    if sys.platform == "win32":
        font = app.font()
        font.setFamilies(["Segoe UI", "Microsoft YaHei UI"])
        app.setFont(font)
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
