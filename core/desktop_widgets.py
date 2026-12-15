"""Native image viewport and application mark, shared by the source and binary builds."""
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsScene, QGraphicsView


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
        self.fitInView(self.photo, Qt.AspectRatioMode.KeepAspectRatio)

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
            p = self.mapToScene(pos.toPoint())
            if self.photo.boundingRect().contains(p):
                self.clicked.emit(p.x(), p.y())
        self._press = None

    def line(self, start, end):
        self.guide.setLine(*start, *end)
        self.guide.show()


STYLE = """
QMainWindow, QWidget#root { background: #F0F4F6; }
QWidget { color: #183242; font-size: 14px; }
QFrame#card, QFrame#header { background: white; border: 1px solid #DAE3E8; border-radius: 13px; }
QFrame#header { border-width: 0 0 1px 0; border-radius: 0; }
QLabel#brand { font-size: 23px; font-weight: 700; color: #073938; }
QLabel#muted { color: #617381; font-size: 13px; }
QLabel#version { color: #11675D; background: #E2F4EF; font-size: 12px;
                font-weight: 600; padding: 3px 8px; border-radius: 5px; }
QLabel#section { color: #123746; font-weight: 600; font-size: 15px; }
QLabel#metric { font-size: 22px; font-weight: 600; }
QPushButton, QComboBox, QLineEdit, QAbstractSpinBox {
    background: #FFFFFF; border: 1px solid #CAD7DD; border-radius: 7px;
    padding: 6px 10px; min-height: 21px; }
QPushButton { font-weight: 500; }
QPushButton:hover, QComboBox:hover { background: #F0F8F7; border-color: #6CAFA7; }
QPushButton:pressed, QPushButton:checked { background: #D4F2ED; color: #08594E; }
QPushButton#primary { background: #08786F; border-color: #08786F; color: white; font-weight: 600; }
QPushButton#primary:hover { background: #06655E; }
QPushButton#accent { background: #E4F5F1; color: #08625A; border-color: #C4E6DF; }
QPushButton#small { font-size: 13px; min-height: 18px; padding: 5px 9px; }
QPushButton:disabled, QPushButton#primary:disabled, QPushButton#accent:disabled {
    background: #EFF3F5; color: #899AA5; border-color: #DCE4E8; }
QLineEdit:focus, QAbstractSpinBox:focus { border-color: #08786F; }
QLineEdit:disabled, QAbstractSpinBox:disabled, QCheckBox:disabled { color: #93A0A7; }
QCheckBox { spacing: 7px; }
QCheckBox::indicator { width: 16px; height: 16px; }
QGraphicsView#viewer, QFrame#empty { background: #122934; border: none; border-radius: 9px; }
QLabel#dropTitle { font-size: 21px; color: #F4FCFC; font-weight: 600; }
QLabel#dropText { font-size: 13px; color: #A9C5CE; }
QLabel#file { color: #183242; font-weight: 600; }
QFrame#rule { background: #E0E8EC; max-height: 1px; min-height: 1px; }
QProgressBar { border: 0; background: #D8E4E8; border-radius: 2px; max-height: 4px; }
QProgressBar::chunk { background: #08786F; }
QToolTip { background: white; color: #183242; border: 1px solid #CBD6DC; }
"""
