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


ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def ico_bytes() -> bytes:
    """L'icône au format .ico (images PNG), pour le menu Démarrer et
    « Applications installées » (V3). Demande une QGuiApplication."""
    import struct

    from PySide6.QtCore import QBuffer, QByteArray, QIODevice

    images = []
    for size in ICO_SIZES:
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        _draw(size, ACTIVE_COLOR).save(buffer, "PNG")
        buffer.close()
        images.append((size, bytes(data.data())))
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, payload = b"", b""
    for size, png in images:
        side = 0 if size >= 256 else size  # 0 veut dire 256 dans le format .ico
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset)
        payload += png
        offset += len(png)
    return header + entries + payload
