"""
UI Helpers for ClipForge Light Bento Theme.
Provides Lucide SVG tinting for crisp light/dark contrast and soft Bento card shadows.
"""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor
from PySide6.QtWidgets import QWidget, QGraphicsDropShadowEffect


def tinted_icon(icons_dir: Path, filename: str, color: str = "#374151", size: int = 24) -> QIcon:
    """Loads a Lucide SVG icon and tints its strokes to the specified hex color."""
    path = icons_dir / filename
    if not path.is_file():
        return QIcon()

    src_icon = QIcon(str(path))
    pm = src_icon.pixmap(QSize(size, size))
    if pm.isNull():
        return src_icon

    tinted = QPixmap(pm.size())
    tinted.setDevicePixelRatio(pm.devicePixelRatio())
    tinted.fill(Qt.transparent)

    painter = QPainter(tinted)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.drawPixmap(0, 0, pm)
    painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
    painter.fillRect(tinted.rect(), QColor(color))
    painter.end()

    return QIcon(tinted)


def tinted_pixmap(icons_dir: Path, filename: str, color: str = "#374151", size: int = 18) -> QPixmap:
    """Returns a tinted QPixmap from a Lucide SVG icon."""
    icon = tinted_icon(icons_dir, filename, color=color, size=size * 2)
    return icon.pixmap(QSize(size, size))


def apply_card_shadow(
    widget: QWidget,
    blur_radius: int = 22,
    y_offset: int = 4,
    alpha: int = 16,
    color_hex: str = "#0F172A",
) -> QGraphicsDropShadowEffect:
    """Applies a subtle, airy Bento card drop shadow matching modern light desktop UI."""
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(blur_radius)
    shadow.setOffset(0, y_offset)
    c = QColor(color_hex)
    c.setAlpha(alpha)
    shadow.setColor(c)
    widget.setGraphicsEffect(shadow)
    return shadow
