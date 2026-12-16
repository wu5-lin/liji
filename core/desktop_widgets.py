"""Native image viewport and application mark, shared by the source and binary builds."""
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QDoubleSpinBox, QFrame, QGraphicsScene,
                               QGraphicsView, QSpinBox, QStyle, QStyleOptionButton,
                               QStyleOptionSpinBox, QWidget)

from desktop_art import TEAL, stroke


def mark(size=256):
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 100, size / 100)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#08786F"))
    painter.drawRoundedRect(QRectF(0, 0, 100, 100), 24, 24)
    for x, y, r, color in ((36, 40, 19, "#FFFFFF"), (71, 26, 9, "#A4E8DA"),
                            (64, 66, 17, "#F7C75E"), (26, 75, 7, "#A4E8DA")):
        painter.setBrush(QColor(color))
        painter.drawEllipse(QPointF(x, y), r, r)
    painter.setBrush(QColor("#08786F"))
    painter.drawEllipse(QPointF(36, 40), 10, 10)
    painter.end()
    return image


class ImageView(QGraphicsView):
    clicked = Signal(float, float)
    zoom_changed = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.photo = self.scene().addPixmap(QPixmap())
        self.photo.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.guide = self.scene().addLine(0, 0, 0, 0)
        pen = QPen(QColor("#FFCC48"), 3)
        pen.setCosmetic(True)
        self.guide.setPen(pen)
        self.guide.hide()
        self.setObjectName("viewer")
        self.setDragMode(self.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(self.ViewportAnchor.AnchorUnderMouse)
        self.setAcceptDrops(False)
        self._press = None
        self._zoom = 0
        self._marks = self._pending = ()

    def set_marks(self, marks, pending):
        self._marks, self._pending = tuple(marks), tuple(pending)
        self.viewport().update()

    def drawForeground(self, painter, rect):
        """Map image coordinates into the viewport, keeping line weights and IDs readable."""
        if not (self._marks or self._pending):
            return
        transform = painter.worldTransform()
        painter.save()
        painter.resetTransform()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for index, mark in enumerate((*self._marks, None), 1):
            points = mark.points if mark else self._pending
            if not points:
                continue
            path = [transform.map(QPointF(x, y)) for x, y in points]
            if mark and mark.kind in ("area", "roi", "exclude"):
                path.append(path[0])
            color = QColor("#6BF4DC" if mark else "#FFCD58")
            if mark and mark.kind in ("roi", "exclude"):
                color = QColor("#FFCD58" if mark.kind == "roi" else "#FF866D")
            ink = QColor("#122F39")
            if len(path) > 1:
                for shade, width in ((ink, 4), (color, 2)):
                    painter.setPen(QPen(shade, width))
                    painter.drawPolyline(path)
            painter.setPen(QPen(ink, 1.5))
            painter.setBrush(color)
            for point in path[:len(points)]:
                painter.drawEllipse(point, 3.5, 3.5)
            if mark and mark.kind not in ("roi", "exclude"):
                text = str(index)
                width = max(20, painter.fontMetrics().horizontalAdvance(text)+8)
                badge = QRectF(path[0].x()+5, path[0].y()-24, width, 20)
                painter.drawRoundedRect(badge, 6, 6)
                painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

    def set_image(self, pixels, reset=False):
        h, w = pixels.shape[:2]
        image = QImage(pixels.data, w, h, pixels.strides[0], QImage.Format.Format_RGB888)
        self.photo.setPixmap(QPixmap.fromImage(image.copy()))
        self.scene().setSceneRect(self.photo.boundingRect())
        if reset:
            self.guide.hide()
            self.fit()

    def fit(self):
        self._zoom = 0
        if not self.photo.pixmap().isNull():
            self.fitInView(self.photo, Qt.AspectRatioMode.KeepAspectRatio)
        self.update_zoom()

    def update_zoom(self):
        self.zoom_changed.emit(max(1, round(self.transform().m11() * 100)), self._zoom)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self._zoom:
            self.fit()

    def zoom(self, step):
        level = max(0, min(20, self._zoom + step))
        if not level:
            self.fit()
        else:
            factor = 1.25 ** (level - self._zoom)
            self.scale(factor, factor)
            self._zoom = level
            self.update_zoom()

    def wheelEvent(self, event):
        self.zoom(1 if event.angleDelta().y() > 0 else -1)
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        pos = event.position()
        if self._press is not None and (pos - self._press).manhattanLength() < 4:
            p = self.viewportTransform().inverted()[0].map(pos)
            if self.photo.boundingRect().contains(p):
                self.clicked.emit(p.x(), p.y())
        self._press = None

    def line(self, start, end):
        self.guide.setLine(*start, *end)
        self.guide.show()


class DropZone(QFrame):
    """A subtle reference grid on the empty canvas only."""
    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as p:
            p.setPen(QPen(QColor("#B5D5CF"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for x in range(16, self.width() - 10, 22):
                for y in range(16, self.height() - 10, 22):
                    radius = ((x-self.width()/2) / 200)**2 + ((y-self.height()/2) / 165)**2
                    if radius > 1:
                        p.setOpacity(min(0.65, (radius - 1) / 3))
                        p.drawPoint(x, y)


class _ArrowPainter:
    """Use native spin-box hit areas with the same chevrons across platforms."""
    def paintEvent(self, event):
        super().paintEvent(event)
        option = QStyleOptionSpinBox()
        self.initStyleOption(option)
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor("#56717D" if self.isEnabled() else "#A5B5BB"), 1.5,
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            for part, sign in ((QStyle.SubControl.SC_SpinBoxUp, 1), (QStyle.SubControl.SC_SpinBoxDown, -1)):
                ctr = self.style().subControlRect(QStyle.ComplexControl.CC_SpinBox, option, part, self).center()
                x, y = ctr.x(), ctr.y()
                stroke(p, (x-3, y+sign, x, y-2*sign, x+3, y+sign))


class DiameterInput(_ArrowPainter, QDoubleSpinBox):
    pass


class OffsetInput(_ArrowPainter, QSpinBox):
    pass


class Option(QCheckBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            option = QStyleOptionButton()
            self.initStyleOption(option)
            rect = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self)
            with QPainter(self) as p:
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.translate(rect.center())
                p.setPen(QPen(QColor("white"), 1.9, Qt.PenStyle.SolidLine,
                              Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                stroke(p, (-4, 0, -1, 3, 5, -3))


class Distribution(QWidget):
    """Equal-width bins of the current filtered particle diameters, in µm."""
    def __init__(self):
        super().__init__()
        self.setMinimumSize(110, 34)
        self.counts = self.edges = ()

    def set_values(self, values=None):
        if values is None or not len(values):
            self.counts = self.edges = ()
        else:
            import numpy as np
            lo, hi = min(values), max(values)
            if lo == hi:
                # Avoid creating an arbitrary range around a single measured diameter.
                self.counts, self.edges = (len(values),), (lo, hi)
            else:
                self.counts, self.edges = np.histogram(values, bins=24, range=(lo, hi))
        self.setToolTip("")
        self.update()

    def event(self, event):
        if event.type() == QEvent.Type.ToolTip and len(self.counts):
            from PySide6.QtWidgets import QToolTip
            i = min(len(self.counts) - 1, max(0, int(event.pos().x() / self.width() * len(self.counts))))
            last = "]" if i == len(self.counts) - 1 else ")"
            QToolTip.showText(event.globalPos(),
                              f"[{self.edges[i]:.5g}, {self.edges[i + 1]:.5g}{last} µm   ·   n = {self.counts[i]}", self)
            return True
        return super().event(event)

    def paintEvent(self, event):
        if not len(self.counts):
            return
        peak = max(self.counts)
        pitch = self.width() / len(self.counts)
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            for i, count in enumerate(self.counts):
                if count:
                    height = self.height() * count / peak
                    p.setBrush(QColor(TEAL if count == peak else "#6FC6B6"))
                    width = min(14., max(1., pitch - 1.5))
                    p.drawRoundedRect(QRectF((i + 0.5) * pitch - width/2, self.height()-height,
                                             width, height), 1.4, 1.4)
