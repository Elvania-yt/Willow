"""Icône de Willow, dessinée par le code (aucun fichier image à fournir).

Une feuille blanche sur un disque vert ; le disque devient gris en pause.
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

ACTIVE_COLOR = QColor("#3A8F5C")
PAUSED_COLOR = QColor("#8A8A8A")
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def _draw(size: int, color: QColor) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    p.drawEllipse(QRectF(0, 0, size, size))

    s = float(size)
    base, tip = QPointF(0.28 * s, 0.74 * s), QPointF(0.74 * s, 0.26 * s)
    leaf = QPainterPath(base)
    leaf.quadTo(QPointF(0.22 * s, 0.26 * s), tip)
    leaf.quadTo(QPointF(0.76 * s, 0.70 * s), base)
    p.setBrush(QColor("white"))
    p.drawPath(leaf)

    if size >= 24:  # la nervure n'est lisible qu'à partir d'une certaine taille
        p.setPen(QPen(color, max(1.0, s / 32)))
        p.drawLine(QPointF(0.34 * s, 0.66 * s), QPointF(0.66 * s, 0.34 * s))
    p.end()
    return pixmap


def app_icon(paused: bool = False) -> QIcon:
    color = PAUSED_COLOR if paused else ACTIVE_COLOR
    icon = QIcon()
    for size in SIZES:
        icon.addPixmap(_draw(size, color))
    return icon
