"""
Subtitle Settings and Live Typography Preview Card Widget for ClipForge.
Configures style presets, custom text/outline colors, font family, font size, outline width,
boldness, flat/shadow toggle, and screen alignment, persisting user choices across restarts.
"""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon, QColor
from PySide6.QtWidgets import (
    QFrame, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel,
    QComboBox, QSpinBox, QPushButton, QFileDialog, QCheckBox, QColorDialog
)

from app.core.font_manager import FontManager
from app.core.subtitle_processor import (
    SubtitleConfig,
    SubtitlePosition,
    SUBTITLE_STYLE_PRESETS,
    DEFAULT_STYLE_PRESET_KEY,
    CUSTOM_STYLE_PRESET_KEY,
    ass_color_to_hex,
    hex_to_ass_color,
    get_subtitle_style_preset,
)
from app.core.user_preferences import UserPreferencesStore
from app.ui.widgets.subtitle_preview_label import OutlinedSubtitlePreview
from app.ui.ui_helpers import tinted_icon, tinted_pixmap


WINDOWS_COMMON_FONTS = [
    "Microsoft YaHei",
    "SimHei",
    "KaiTi",
    "FangSong",
    "SimSun",
    "Segoe UI",
    "Arial"
]


def _style_color_swatch_btn(btn: QPushButton, hex_color: str):
    c = QColor(hex_color)
    # Choose contrasting text color on swatch button
    luminance = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
    text_col = "#0f172a" if luminance > 150 else "#f8fafc"
    btn.setStyleSheet(
        f"QPushButton {{"
        f"  background-color: {hex_color};"
        f"  color: {text_col};"
        f"  border: 1.5px solid #CBD5E1;"
        f"  border-radius: 8px;"
        f"  padding: 2px 10px;"
        f"  font-size: 11.5px;"
        f"  font-weight: 600;"
        f"  min-width: 56px;"
        f"  min-height: 26px;"
        f"}}"
        f"QPushButton:hover {{ border: 1.5px solid #007AFF; }}"
    )


class SubtitleCardWidget(QFrame):
    def __init__(
        self,
        icons_dir: Path,
        parent=None,
        prefs_store: Optional[UserPreferencesStore] = None,
    ):
        super().__init__(parent)
        self.icons_dir = icons_dir
        self.setProperty("class", "CardFrame")
        self.project_root = self.icons_dir.parent.parent
        self.font_manager = FontManager(self.project_root / "resources" / "fonts")
        self.prefs_store = prefs_store or UserPreferencesStore()
        self._is_loading_prefs = False
        self._primary_hex = "#000000"
        self._outline_hex = "#FFFFFF"
        self._init_ui()
        self.reload_from_preferences()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        # Header
        header_layout = QHBoxLayout()
        header_layout.setSpacing(8)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(tinted_pixmap(self.icons_dir, "subtitles.svg", "#007AFF", 17))
        title_lbl = QLabel("字幕与排版样式")
        title_lbl.setProperty("class", "SectionTitle")
        header_layout.addWidget(icon_lbl)
        header_layout.addWidget(title_lbl)
        header_layout.addStretch()

        self.lbl_saved_hint = QLabel("已记住默认样式")
        self.lbl_saved_hint.setProperty("class", "BadgePending")
        header_layout.addWidget(self.lbl_saved_hint)
        layout.addLayout(header_layout)

        # Controls Grid
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        # Row 0: Style Preset + Bold / Flat options
        grid.addWidget(QLabel("字幕样式:"), 0, 0)
        self.combo_style = QComboBox()
        for key, preset in SUBTITLE_STYLE_PRESETS.items():
            self.combo_style.addItem(preset.label, key)
        self.combo_style.addItem("自定义配色 (自由选色)", CUSTOM_STYLE_PRESET_KEY)
        self.combo_style.setToolTip("选择后自动设为默认样式，下次打开软件保持该样式")
        self.combo_style.currentIndexChanged.connect(self._on_style_preset_changed)
        grid.addWidget(self.combo_style, 0, 1)

        style_opts_layout = QHBoxLayout()
        style_opts_layout.setSpacing(10)
        self.chk_bold = QCheckBox("加粗")
        self.chk_bold.setChecked(True)
        self.chk_bold.setToolTip("开启粗体字重，贴合剪映解说字幕质感")
        self.chk_bold.stateChanged.connect(self._on_style_detail_changed)
        style_opts_layout.addWidget(self.chk_bold)

        self.chk_flat = QCheckBox("无阴影(扁平)")
        self.chk_flat.setChecked(True)
        self.chk_flat.setToolTip("关闭阴影投影，避免字体浮在画面上或过于立体")
        self.chk_flat.stateChanged.connect(self._on_style_detail_changed)
        style_opts_layout.addWidget(self.chk_flat)
        style_opts_layout.addStretch()
        grid.addLayout(style_opts_layout, 0, 2, 1, 2)

        # Row 1: Custom Text Color & Outline Color Swatches + Outline Width
        grid.addWidget(QLabel("配色微调:"), 1, 0)
        color_layout = QHBoxLayout()
        color_layout.setSpacing(8)

        self.btn_primary_color = QPushButton("文字色")
        self.btn_primary_color.setCursor(Qt.PointingHandCursor)
        self.btn_primary_color.setToolTip("点击自定义字幕文字填充颜色")
        self.btn_primary_color.clicked.connect(self._on_pick_primary_color)
        color_layout.addWidget(self.btn_primary_color)

        self.btn_outline_color = QPushButton("描边色")
        self.btn_outline_color.setCursor(Qt.PointingHandCursor)
        self.btn_outline_color.setToolTip("点击自定义字幕外描边颜色")
        self.btn_outline_color.clicked.connect(self._on_pick_outline_color)
        color_layout.addWidget(self.btn_outline_color)
        color_layout.addStretch()
        grid.addLayout(color_layout, 1, 1)

        grid.addWidget(QLabel("描边宽度:"), 1, 2)
        self.spin_stroke = QSpinBox()
        self.spin_stroke.setRange(0, 8)
        self.spin_stroke.setValue(2)
        self.spin_stroke.setMinimumWidth(96)
        self.spin_stroke.setSuffix(" px")
        self.spin_stroke.setToolTip("外描边粗细 (推荐 2 - 3 px，设为 0 可关闭描边)")
        self.spin_stroke.valueChanged.connect(self._on_style_detail_changed)
        grid.addWidget(self.spin_stroke, 1, 3)

        # Row 2: Font Family & Add Font Button + Font Size
        grid.addWidget(QLabel("中文字体:"), 2, 0)
        font_layout = QHBoxLayout()
        font_layout.setSpacing(6)

        self.combo_font = QComboBox()
        self._refresh_font_list()
        self.combo_font.currentTextChanged.connect(self._on_style_detail_changed)
        font_layout.addWidget(self.combo_font, 1)

        self.btn_add_font = QPushButton("添加新字体")
        self.btn_add_font.setCursor(Qt.PointingHandCursor)
        self.btn_add_font.setIcon(tinted_icon(self.icons_dir, "plus.svg", "#374151", 14))
        self.btn_add_font.setIconSize(QSize(13, 13))
        self.btn_add_font.setToolTip("选择外部 TTF / OTF / TTC 字体文件导入并在视频渲染中使用")
        self.btn_add_font.clicked.connect(self._on_add_font_clicked)
        font_layout.addWidget(self.btn_add_font)

        grid.addLayout(font_layout, 2, 1)

        grid.addWidget(QLabel("字幕字号:"), 2, 2)
        self.spin_size = QSpinBox()
        self.spin_size.setRange(8, 48)
        self.spin_size.setValue(10)
        self.spin_size.setMinimumWidth(96)
        self.spin_size.setSuffix(" px")
        self.spin_size.setToolTip("推文字幕渲染字号 (范围 8 - 48 px，样片推荐 9 - 10 px)")
        self.spin_size.valueChanged.connect(self._on_style_detail_changed)
        grid.addWidget(self.spin_size, 2, 3)

        # Row 3: Position Alignment
        grid.addWidget(QLabel("字幕位置:"), 3, 0)
        self.combo_pos = QComboBox()
        self.combo_pos.addItem("画面正中央 (小说推文推荐)", SubtitlePosition.CENTER)
        self.combo_pos.addItem("底部居中 (传统短视频)", SubtitlePosition.BOTTOM)
        self.combo_pos.addItem("顶部居中", SubtitlePosition.TOP)
        self.combo_pos.currentIndexChanged.connect(self._on_style_detail_changed)
        grid.addWidget(self.combo_pos, 3, 1, 1, 3)

        layout.addLayout(grid)

        # Font Status Message Label
        self.lbl_font_status = QLabel("")
        self.lbl_font_status.setProperty("class", "SubText")
        self.lbl_font_status.setVisible(False)
        layout.addWidget(self.lbl_font_status)

        # Live Mini Preview Frame (Neutral dark stage so light/dark stroked subtitles stay legible)
        self.preview_frame = QFrame()
        self.preview_frame.setStyleSheet(
            "QFrame { background-color: #1E2430; border: 1px solid #2D3548; border-radius: 12px; }"
        )
        self.preview_frame.setMinimumHeight(68)
        preview_layout = QVBoxLayout(self.preview_frame)
        preview_layout.setContentsMargins(12, 8, 12, 8)

        self.preview_lbl = OutlinedSubtitlePreview("金龙王还被封印在神禁之地")
        self.preview_lbl.setAlignment(Qt.AlignCenter)
        preview_layout.addWidget(self.preview_lbl)

        layout.addWidget(self.preview_frame)

    def _sync_color_buttons(self):
        _style_color_swatch_btn(self.btn_primary_color, self._primary_hex)
        _style_color_swatch_btn(self.btn_outline_color, self._outline_hex)

    def reload_from_preferences(self):
        """Loads persisted subtitle preferences and applies them to controls."""
        self._is_loading_prefs = True
        try:
            prefs = self.prefs_store.get_subtitle_prefs()
            preset_key = prefs.get("style_preset", DEFAULT_STYLE_PRESET_KEY)

            if preset_key == CUSTOM_STYLE_PRESET_KEY:
                style_idx = self.combo_style.findData(CUSTOM_STYLE_PRESET_KEY)
                if style_idx != -1:
                    self.combo_style.setCurrentIndex(style_idx)
                self._primary_hex = ass_color_to_hex(prefs.get("primary_color", "&H00000000"), "#000000")
                self._outline_hex = ass_color_to_hex(prefs.get("outline_color", "&H00FFFFFF"), "#FFFFFF")
                default_ow, default_bold, default_shadow = 2, True, 0
            else:
                preset = get_subtitle_style_preset(preset_key)
                style_idx = self.combo_style.findData(preset.key)
                if style_idx != -1:
                    self.combo_style.setCurrentIndex(style_idx)
                self._primary_hex = preset.preview_fg
                self._outline_hex = preset.preview_outline
                default_ow, default_bold, default_shadow = preset.outline_width, preset.bold, preset.shadow

            self._sync_color_buttons()

            font_name = prefs.get("font_name") or "Microsoft YaHei"
            if self.combo_font.findText(font_name) != -1:
                self.combo_font.setCurrentText(font_name)

            font_size = int(prefs.get("font_size", 10))
            self.spin_size.setValue(max(8, min(48, font_size)))

            pos_str = str(prefs.get("position", "center"))
            target_pos = SubtitlePosition.CENTER
            if pos_str == SubtitlePosition.BOTTOM.value:
                target_pos = SubtitlePosition.BOTTOM
            elif pos_str == SubtitlePosition.TOP.value:
                target_pos = SubtitlePosition.TOP
            pos_idx = self.combo_pos.findData(target_pos)
            if pos_idx == -1:
                pos_idx = self.combo_pos.findData(target_pos.value)
            if pos_idx != -1:
                self.combo_pos.setCurrentIndex(pos_idx)

            outline_width = int(prefs.get("outline_width", default_ow))
            self.spin_stroke.setValue(max(0, min(8, outline_width)))

            bold = bool(prefs.get("bold", default_bold))
            self.chk_bold.setChecked(bold)

            shadow = int(prefs.get("shadow", default_shadow))
            self.chk_flat.setChecked(shadow == 0)
        finally:
            self._is_loading_prefs = False

        self._update_preview()

    def _persist_prefs(self):
        if self._is_loading_prefs:
            return
        preset_key = self.combo_style.currentData() or DEFAULT_STYLE_PRESET_KEY
        pos_data = self.combo_pos.currentData() or SubtitlePosition.CENTER
        pos_val = pos_data.value if isinstance(pos_data, SubtitlePosition) else str(pos_data)
        try:
            self.prefs_store.save_subtitle_prefs({
                "style_preset": str(preset_key),
                "primary_color": hex_to_ass_color(self._primary_hex, "&H00000000"),
                "outline_color": hex_to_ass_color(self._outline_hex, "&H00FFFFFF"),
                "font_name": self.combo_font.currentText(),
                "font_size": self.spin_size.value(),
                "position": pos_val,
                "outline_width": self.spin_stroke.value(),
                "shadow": 0 if self.chk_flat.isChecked() else 1,
                "bold": self.chk_bold.isChecked(),
            })
        except Exception:
            pass

    def _on_style_preset_changed(self):
        """Applies preset defaults (colors, outline, bold, flat/shadow) and persists immediately."""
        if self._is_loading_prefs:
            return
        preset_key = self.combo_style.currentData()
        if preset_key != CUSTOM_STYLE_PRESET_KEY:
            preset = get_subtitle_style_preset(preset_key)
            self._is_loading_prefs = True
            try:
                self._primary_hex = preset.preview_fg
                self._outline_hex = preset.preview_outline
                self._sync_color_buttons()
                self.spin_stroke.setValue(preset.outline_width)
                self.chk_bold.setChecked(preset.bold)
                self.chk_flat.setChecked(preset.shadow == 0)
            finally:
                self._is_loading_prefs = False

        self._update_preview()
        self._persist_prefs()

    def set_custom_colors(self, primary_hex: Optional[str] = None, outline_hex: Optional[str] = None):
        """Applies custom text/outline hex colors, switches preset to custom, and persists."""
        if primary_hex:
            self._primary_hex = primary_hex.upper()
        if outline_hex:
            self._outline_hex = outline_hex.upper()
        self._sync_color_buttons()
        self._is_loading_prefs = True
        try:
            idx = self.combo_style.findData(CUSTOM_STYLE_PRESET_KEY)
            if idx != -1:
                self.combo_style.setCurrentIndex(idx)
        finally:
            self._is_loading_prefs = False
        self._update_preview()
        self._persist_prefs()

    def _on_pick_primary_color(self):
        chosen = QColorDialog.getColor(QColor(self._primary_hex), self, "选择字幕文字颜色")
        if chosen.isValid():
            self.set_custom_colors(primary_hex=chosen.name())

    def _on_pick_outline_color(self):
        chosen = QColorDialog.getColor(QColor(self._outline_hex), self, "选择字幕描边颜色")
        if chosen.isValid():
            self.set_custom_colors(outline_hex=chosen.name())

    def _on_style_detail_changed(self):
        if self._is_loading_prefs:
            return
        self._update_preview()
        self._persist_prefs()

    def _refresh_font_list(self):
        """Populates combo_font with custom and standard fonts."""
        current = self.combo_font.currentText()
        self.combo_font.blockSignals(True)
        self.combo_font.clear()
        fonts = self.font_manager.get_available_fonts()
        for f in fonts:
            self.combo_font.addItem(f)
        if current and self.combo_font.findText(current) != -1:
            self.combo_font.setCurrentText(current)
        elif self.combo_font.findText("Microsoft YaHei") != -1:
            self.combo_font.setCurrentText("Microsoft YaHei")
        self.combo_font.blockSignals(False)

    def _on_add_font_clicked(self):
        """Opens file dialog for user to select and import new font file."""
        f, _ = QFileDialog.getOpenFileName(
            self,
            "选择自定义字体文件",
            "",
            "字体文件 (*.ttf *.otf *.ttc *.woff *.woff2);;所有文件 (*.*)"
        )
        if not f:
            return

        ok, msg, families = self.font_manager.import_font_file(f)
        if ok and families:
            self._refresh_font_list()
            primary_family = families[0]
            self.combo_font.setCurrentText(primary_family)
            self.lbl_font_status.setText(f"已添加并应用新字体: {primary_family} ({Path(f).name})")
            self.lbl_font_status.setStyleSheet("color: #059669; font-size: 11.5px; font-weight: 500;")
            self.lbl_font_status.setVisible(True)
            self._update_preview()
            self._persist_prefs()
        else:
            self.lbl_font_status.setText(f"字体导入失败: {msg}")
            self.lbl_font_status.setStyleSheet("color: #DC2626; font-size: 11.5px;")
            self.lbl_font_status.setVisible(True)

    def _update_preview(self):
        font_name = self.combo_font.currentText()
        font_size = self.spin_size.value()
        pos_data = self.combo_pos.currentData()

        align = Qt.AlignCenter
        if pos_data == SubtitlePosition.TOP or pos_data == SubtitlePosition.TOP.value:
            align = Qt.AlignTop | Qt.AlignHCenter
        elif pos_data == SubtitlePosition.BOTTOM or pos_data == SubtitlePosition.BOTTOM.value:
            align = Qt.AlignBottom | Qt.AlignHCenter

        self.preview_lbl.setAlignment(align)
        ui_px = max(14, min(int(font_size * 1.6), 28))
        self.preview_lbl.set_subtitle_style(
            font_name=font_name,
            font_px=ui_px,
            fg_hex=self._primary_hex,
            outline_hex=self._outline_hex,
            outline_width=self.spin_stroke.value(),
            shadow=0 if self.chk_flat.isChecked() else 1,
            bold=self.chk_bold.isChecked(),
        )

    def get_subtitle_config(self) -> SubtitleConfig:
        raw_pos = self.combo_pos.currentData() or SubtitlePosition.CENTER
        try:
            pos = raw_pos if isinstance(raw_pos, SubtitlePosition) else SubtitlePosition(str(raw_pos))
        except ValueError:
            pos = SubtitlePosition.CENTER
        preset_key = self.combo_style.currentData() or DEFAULT_STYLE_PRESET_KEY
        return SubtitleConfig(
            font_name=self.combo_font.currentText(),
            font_size=self.spin_size.value(),
            primary_color=hex_to_ass_color(self._primary_hex, "&H00000000"),
            outline_color=hex_to_ass_color(self._outline_hex, "&H00FFFFFF"),
            outline_width=self.spin_stroke.value(),
            shadow=0 if self.chk_flat.isChecked() else 1,
            bold=self.chk_bold.isChecked(),
            style_preset=str(preset_key),
            position=pos,
            margin_v=0 if pos == SubtitlePosition.CENTER else (80 if pos == SubtitlePosition.BOTTOM else 40),
            margin_l=30,
            margin_r=30,
            max_line_chars=24,
            fonts_dir=str(self.font_manager.fonts_dir)
        )
