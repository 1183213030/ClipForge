"""
Outlined Subtitle Preview Widget for ClipForge.
Renders flat or shadowed outlined subtitle text via QPainterPath so users can preview
exact fill color, outline color/thickness, boldness, and flat vs. shadowed look in real time.
"""

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget, QSizePolicy


class OutlinedSubtitlePreview(QWidget):
    """Custom QWidget that paints real stroked + filled subtitle typography."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._text = text
        self._font_name = "Microsoft YaHei"
        self._font_px = 16
        self._bold = True
        self._fg_color = QColor("#000000")
        self._outline_color = QColor("#FFFFFF")
        self._outline_width = 2
        self._shadow = 0
        self._alignment = Qt.AlignCenter

        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(40)

    def text(self) -> str:
        return self._text

    def setText(self, text: str):
        self._text = text or ""
        self.update()

    def setAlignment(self, alignment: Qt.AlignmentFlag):
        self._alignment = alignment
        self.update()

    def set_subtitle_style(
        self,
        font_name: str,
        font_px: int,
        fg_hex: str,
        outline_hex: str,
        outline_width: int = 2,
        shadow: int = 0,
        bold: bool = True,
    ):
        self._font_name = font_name or "Microsoft YaHei"
        self._font_px = max(10, int(font_px))
        self._fg_color = QColor(fg_hex or "#FFFFFF")
        self._outline_color = QColor(outline_hex or "#000000")
        self._outline_width = max(0, int(outline_width))
        self._shadow = max(0, int(shadow))
        self._bold = bool(bold)
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(320, max(44, self._font_px + self._outline_width * 4 + 16))

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self._text:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)

        font = QFont(self._font_name)
        font.setPixelSize(self._font_px)
        font.setBold(self._bold)

        fm = QFontMetricsF(font)
        # Keep single-line elided display if overly long
        avail_w = max(40.0, self.width() - 24.0)
        display_text = fm.elidedText(self._text, Qt.ElideRight, avail_w)

        path = QPainterPath()
        path.addText(0.0, 0.0, font, display_text)
        bounds = path.boundingRect()

        # Horizontal alignment (always centered horizontally)
        dx = (self.width() - bounds.width()) / 2.0 - bounds.left()

        # Vertical alignment
        pad_v = max(6.0, self._outline_width * 1.5 + 4.0)
        if self._alignment & Qt.AlignTop:
            dy = pad_v - bounds.top()
        elif self._alignment & Qt.AlignBottom:
            dy = self.height() - pad_v - bounds.bottom()
        else:
            dy = (self.height() - bounds.height()) / 2.0 - bounds.top()

        path.translate(dx, dy)

        # 1. Optional shadow (only when shadow > 0; 0 = completely flat)
        if self._shadow > 0:
            offset = max(1.5, self._shadow * 1.6)
            shadow_path = QPainterPath(path)
            shadow_path.translate(offset, offset)
            shadow_color = QColor(0, 0, 0, 175)
            if self._outline_width > 0:
                spen = QPen(
                    shadow_color,
                    max(2.0, self._outline_width * 2.2),
                    Qt.SolidLine,
                    Qt.RoundCap,
                    Qt.RoundJoin,
                )
                painter.strokePath(shadow_path, spen)
            painter.fillPath(shadow_path, shadow_color)

        # 2. Outer stroke (drawn behind fill so inner glyph stays crisp)
        if self._outline_width > 0:
            # Map ASS outline_width (1..8) proportionally to visible preview stroke
            stroke_px = max(2.0, self._outline_width * 2.4)
            pen = QPen(
                self._outline_color,
                stroke_px,
                Qt.SolidLine,
                Qt.RoundCap,
                Qt.RoundJoin,
            )
            painter.strokePath(path, pen)

        # 3. Main text fill
        painter.fillPath(path, self._fg_color)
        painter.end()
