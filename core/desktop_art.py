"""Scalable artwork for the native controls. No external fonts or icon files."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

TEAL = "#08796F"
INK = "#405566"

# Each stroke is an open polyline on a 24-unit grid, followed by any circles.
GLYPHS = {
    "image": ([(3, 5, 21, 5, 21, 19, 3, 19, 3, 5), (3, 16, 8, 11, 13, 16, 16, 13, 21, 18)], [(15.5, 9, 1.4)]),
    "folder": ([(3, 18, 3, 5, 9, 5, 11, 8, 20, 8, 20, 11), (3, 19, 6, 11, 22, 11, 19, 19, 3, 19)], []),
    "panels": ([(3, 4, 21, 4, 21, 20, 3, 20, 3, 4), (12, 4, 12, 20), (12, 12, 21, 12)], []),
    "history": ([(3, 4, 3, 9, 8, 9), (12, 7, 12, 12, 15, 14)], [(12, 12, 8.5)]),
    "language": ([(2, 6, 14, 6), (8, 3, 8, 6), (12, 6, 10, 11, 6, 15, 3, 17),
                  (5, 9, 10, 15), (12, 21, 17, 10, 22, 21), (14, 17, 20, 17)], []),
    "left": ([(15, 6, 9, 12, 15, 18)], []),
    "right": ([(9, 6, 15, 12, 9, 18)], []),
    "plus": ([(5, 12, 19, 12), (12, 5, 12, 19)], []),
    "minus": ([(5, 12, 19, 12)], []),
    "fit": ([(3, 9, 3, 4, 8, 4), (16, 4, 21, 4, 21, 9), (3, 15, 3, 20, 8, 20),
             (16, 20, 21, 20, 21, 15), (8, 9, 16, 9, 16, 15, 8, 15, 8, 9)], []),
    "undo": ([(8, 5, 3, 10, 8, 15), (3, 10, 14, 10, 18, 11, 20, 14, 20, 18)], []),
    "ruler": ([(3, 15, 15, 3, 21, 9, 9, 21, 3, 15), (6, 12, 8, 14), (9, 9, 12, 12), (12, 6, 14, 8)], []),
    "detect": ([(3, 8, 3, 4, 8, 4), (16, 4, 21, 4, 21, 8), (3, 16, 3, 20, 8, 20),
                (16, 20, 21, 20, 21, 16), (3, 12, 21, 12)], []),
    "mark": ([(7, 17, 17, 7)], [(5, 19, 2.5), (19, 5, 2.5)]),
    "sliders": ([(3, 7, 6, 7), (12, 7, 21, 7), (3, 17, 12, 17), (18, 17, 21, 17)], [(9, 7, 2.7), (15, 17, 2.7)]),
    "export": ([(12, 3, 12, 15), (7, 10, 12, 15, 17, 10), (4, 15, 4, 20, 20, 20, 20, 15)], []),
    "view": ([(2, 12, 6, 7.5, 12, 6, 18, 7.5, 22, 12, 18, 16.5, 12, 18, 6, 16.5, 2, 12)], [(12, 12, 3)]),
    "lock": ([(5, 10, 19, 10, 19, 21, 5, 21, 5, 10), (8, 10, 8, 6, 10, 3, 14, 3, 16, 6, 16, 10),
              (12, 14, 12, 17)], []),
}


def stroke(painter, points):
    painter.drawPolyline([QPointF(x, y) for x, y in zip(points[::2], points[1::2])])


def glyph(name, color=INK, size=18):
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.GlobalColor.transparent)
    pixmap.setDevicePixelRatio(2)
    with QPainter(pixmap) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size / 24, size / 24)
        p.setPen(QPen(QColor(color), 1.8, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        paths, circles = GLYPHS[name]
        for points in paths:
            stroke(p, points)
        for x, y, radius in circles:
            p.drawEllipse(QPointF(x, y), radius, radius)
    return pixmap


def icon(name, color=INK):
    result = QIcon(glyph(name, color))
    result.addPixmap(glyph(name, "#93A3AF"), QIcon.Mode.Disabled)
    return result


def import_art():
    """Illustrate a stack of micrographs with the Liji particle motif."""
    pixmap = QPixmap(440, 276)
    pixmap.setDevicePixelRatio(2)
    pixmap.fill(Qt.GlobalColor.transparent)
    with QPainter(pixmap) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(110, 69)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#E6F5F1"))
        p.drawEllipse(QPointF(0, 0), 66, 66)
        for angle, x, y, fill, edge in [(-12, -11, -7, "#D1EEE8", "#8CCEC2"),
                                       (8, 11, -3, "#FDFEFE", "#90CABF"),
                                       (0, 0, 5, "#FFFFFF", "#137F74")]:
            p.save()
            p.translate(x, y)
            p.rotate(angle)
            p.setPen(QPen(QColor(edge), 1.8))
            p.setBrush(QColor(fill))
            p.drawRoundedRect(QRectF(-53, -40, 106, 80), 10, 10)
            p.restore()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#116B66"))
        p.drawRoundedRect(QRectF(-46, -28, 92, 66), 5, 5)
        for x, y, r, shade in [(-18, -6, 12, "#83DBCC"), (8, -13, 7, "#E4FFF5"),
                               (25, -3, 5, "#62BDAD"), (8, 12, 13, "#F6C569"),
                               (-30, 22, 7, "#BDFAEA"), (-10, 15, 3, "#7FCABC")]:
            p.setBrush(QColor(shade))
            p.drawEllipse(QPointF(x, y), r, r)
        p.setPen(QPen(QColor("#FFFFFF"), 2))
        stroke(p, (21, 26, 21, 30, 38, 30, 38, 26))
        for x, y, r in [(-80, 6, 5), (79, -23, 4), (66, 38, 3)]:
            p.setPen(QPen(QColor("#49AD9F"), 2))
            stroke(p, (x-r, y, x+r, y))
            stroke(p, (x, y-r, x, y+r))
    return pixmap
