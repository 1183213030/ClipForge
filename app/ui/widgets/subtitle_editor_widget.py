"""
Subtitle Editor Widget for ClipForge Stage 5.4.
Displays subtitle entries in an interactive table, supporting direct in-place editing
of subtitle text and start/end timestamps, updating EditProject without altering video or audio.
"""

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QIcon, QColor
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QTableWidget, QTableWidgetItem, QHeaderView,
    QMessageBox, QSpinBox, QFrame, QComboBox,
    QPushButton, QFileDialog, QColorDialog
)

from app.core.edit_project import EditProject
from app.core.font_manager import FontManager
from app.core.subtitle_processor import (
    SUBTITLE_STYLE_PRESETS,
    CUSTOM_STYLE_PRESET_KEY,
    ass_color_to_hex,
    hex_to_ass_color,
    get_subtitle_style_preset,
)
from app.core.user_preferences import UserPreferencesStore
from app.ui.widgets.subtitle_card import _style_color_swatch_btn
from app.ui.widgets.subtitle_preview_label import OutlinedSubtitlePreview
from app.ui.ui_helpers import tinted_icon


class SubtitleEditorWidget(QWidget):
    subtitle_clicked = Signal(float)  # start_time (seconds)
    project_modified = Signal()

    def __init__(
        self,
        icons_dir: Path,
        parent: Optional[QWidget] = None,
        prefs_store: Optional[UserPreferencesStore] = None,
    ):
        super().__init__(parent)
        self.icons_dir = icons_dir
        self.project_root = self.icons_dir.parent.parent
        self.font_manager = FontManager(self.project_root / "resources" / "fonts")
        self.prefs_store = prefs_store or UserPreferencesStore()
        self.project: Optional[EditProject] = None
        self._is_populating = False
        self._current_preview_text = "金龙王还被封印在神禁之地"

        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # Header with Title and Subtitle Count
        hdr = QHBoxLayout()
        self.lbl_title = QLabel("字幕台词列表 (双击修改)")
        self.lbl_title.setStyleSheet("font-weight: 700; color: #111827; font-size: 13.5px;")
        self.lbl_count = QLabel("0 条字幕")
        self.lbl_count.setStyleSheet("color: #6B7280; font-size: 11.5px;")
        hdr.addWidget(self.lbl_title)
        hdr.addStretch()
        hdr.addWidget(self.lbl_count)
        layout.addLayout(hdr)

        # Font and Size Toolbar & Live Typography Preview Strip (Stage 5.6.3)
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        lbl_font_size = QLabel("渲染字号:")
        lbl_font_size.setStyleSheet("color: #4B5563; font-size: 12px; font-weight: 600;")
        toolbar.addWidget(lbl_font_size)

        self.spin_font_size = QSpinBox()
        self.spin_font_size.setRange(8, 36)
        self.spin_font_size.setValue(10)
        self.spin_font_size.setSingleStep(1)
        self.spin_font_size.setSuffix(" px")
        self.spin_font_size.setMinimumWidth(96)
        self.spin_font_size.setToolTip("调节推文字幕渲染字号 (范围 8 - 36 px，对标客户样片默认 10 px)")
        self.spin_font_size.valueChanged.connect(self._on_font_size_changed)
        toolbar.addWidget(self.spin_font_size)

        toolbar.addSpacing(6)
        lbl_font_name = QLabel("字体:")
        lbl_font_name.setStyleSheet("color: #4B5563; font-size: 12px; font-weight: 600;")
        toolbar.addWidget(lbl_font_name)

        self.combo_font = QComboBox()
        self._refresh_font_list()
        self.combo_font.currentTextChanged.connect(self._on_font_name_changed)
        toolbar.addWidget(self.combo_font)

        self.btn_add_font = QPushButton("添加新字体")
        self.btn_add_font.setIcon(tinted_icon(self.icons_dir, "plus.svg", "#374151", 14))
        self.btn_add_font.setIconSize(QSize(13, 13))
        self.btn_add_font.setToolTip("选择外部 TTF / OTF / TTC 字体文件导入并在视频渲染中使用")
        self.btn_add_font.clicked.connect(self._on_add_font_clicked)
        toolbar.addWidget(self.btn_add_font)

        toolbar.addStretch()
        layout.addLayout(toolbar)

        # Second toolbar row: Subtitle Style Preset (syncs with project & persisted default)
        style_bar = QHBoxLayout()
        style_bar.setSpacing(8)
        lbl_style = QLabel("字幕样式:")
        lbl_style.setStyleSheet("color: #4B5563; font-size: 12px; font-weight: 600;")
        style_bar.addWidget(lbl_style)

        self.combo_style = QComboBox()
        for key, preset in SUBTITLE_STYLE_PRESETS.items():
            self.combo_style.addItem(preset.label, key)
        self.combo_style.addItem("自定义配色 (自由选色)", CUSTOM_STYLE_PRESET_KEY)
        self.combo_style.setToolTip("切换字幕风格预设并设为默认样式")
        self.combo_style.currentIndexChanged.connect(self._on_style_preset_changed)
        style_bar.addWidget(self.combo_style, 1)

        self.btn_primary_color = QPushButton("字色")
        self.btn_primary_color.setCursor(Qt.PointingHandCursor)
        self.btn_primary_color.setToolTip("点击自定义字幕文字颜色")
        self.btn_primary_color.clicked.connect(self._on_pick_primary_color)
        style_bar.addWidget(self.btn_primary_color)

        self.btn_outline_color = QPushButton("描边")
        self.btn_outline_color.setCursor(Qt.PointingHandCursor)
        self.btn_outline_color.setToolTip("点击自定义字幕描边颜色")
        self.btn_outline_color.clicked.connect(self._on_pick_outline_color)
        style_bar.addWidget(self.btn_outline_color)
        layout.addLayout(style_bar)

        # Mini Live Typography Preview Strip (Dark stage for contrast on white/black outlined text)
        self.preview_strip = QFrame()
        self.preview_strip.setMinimumHeight(48)
        self.preview_strip.setStyleSheet("""
            QFrame {
                background-color: #1E2430;
                border: 1px solid #2D3548;
                border-radius: 10px;
                padding: 4px 8px;
            }
        """)
        preview_layout = QHBoxLayout(self.preview_strip)
        preview_layout.setContentsMargins(6, 4, 6, 4)

        self.lbl_preview_text = OutlinedSubtitlePreview(self._current_preview_text)
        self.lbl_preview_text.setAlignment(Qt.AlignCenter)
        preview_layout.addWidget(self.lbl_preview_text)
        layout.addWidget(self.preview_strip)
        self._update_preview_strip()

        # Subtitle Table
        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["#", "开始 (s)", "结束 (s)", "台词字幕内容"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)

        self.table.cellChanged.connect(self._on_cell_changed)
        self.table.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self.table, stretch=1)

    def set_project(self, project: EditProject):
        self.project = project
        self.refresh()

    def refresh(self):
        if not self.project:
            self.table.setRowCount(0)
            self.lbl_count.setText("0 条字幕")
            return

        self._is_populating = True
        subs = self.project.subtitle_track
        self.table.setRowCount(len(subs))
        self.lbl_count.setText(f"{len(subs)} 条字幕")

        # Synchronize font size and font name controls with project render_settings
        self.spin_font_size.blockSignals(True)
        self.spin_font_size.setValue(self.project.render_settings.font_size)
        self.spin_font_size.blockSignals(False)

        if hasattr(self, "combo_font"):
            self.combo_font.blockSignals(True)
            font_target = self.project.render_settings.font_name or "Microsoft YaHei"
            if self.combo_font.findText(font_target) == -1:
                self.combo_font.addItem(font_target)
            self.combo_font.setCurrentText(font_target)
            self.combo_font.blockSignals(False)

        if hasattr(self, "combo_style"):
            self.combo_style.blockSignals(True)
            preset_key = getattr(self.project.render_settings, "style_preset", None)
            idx = self.combo_style.findData(preset_key)
            if idx != -1:
                self.combo_style.setCurrentIndex(idx)
            self.combo_style.blockSignals(False)
            self._sync_color_buttons()

        if subs:
            self._update_preview_strip(subs[0].edited_text)
        else:
            self._update_preview_strip()

        for row, item in enumerate(subs):
            # Index (read-only)
            idx_item = QTableWidgetItem(f"{item.subtitle_id:03d}")
            idx_item.setFlags(idx_item.flags() & ~Qt.ItemIsEditable)
            idx_item.setTextAlignment(Qt.AlignCenter)
            idx_item.setForeground(Qt.GlobalColor.darkGray)

            # Start time
            start_item = QTableWidgetItem(f"{item.start_time:.2f}")
            start_item.setTextAlignment(Qt.AlignCenter)

            # End time
            end_item = QTableWidgetItem(f"{item.end_time:.2f}")
            end_item.setTextAlignment(Qt.AlignCenter)

            # Edited text
            text_item = QTableWidgetItem(item.edited_text)
            if item.is_modified:
                text_item.setForeground(QColor("#007AFF"))

            self.table.setItem(row, 0, idx_item)
            self.table.setItem(row, 1, start_item)
            self.table.setItem(row, 2, end_item)
            self.table.setItem(row, 3, text_item)

        self._is_populating = False

    def _on_item_clicked(self, item: QTableWidgetItem):
        if self._is_populating or not self.project:
            return
        row = item.row()
        if 0 <= row < len(self.project.subtitle_track):
            sub = self.project.subtitle_track[row]
            self._update_preview_strip(sub.edited_text)
            self.subtitle_clicked.emit(sub.start_time)

    def _sync_color_buttons(self):
        if not hasattr(self, "btn_primary_color"):
            return
        if self.project:
            fg = ass_color_to_hex(self.project.render_settings.primary_color, "#000000")
            ol = ass_color_to_hex(self.project.render_settings.outline_color, "#FFFFFF")
        else:
            preset = get_subtitle_style_preset(self.combo_style.currentData())
            fg, ol = preset.preview_fg, preset.preview_outline
        _style_color_swatch_btn(self.btn_primary_color, fg)
        _style_color_swatch_btn(self.btn_outline_color, ol)

    def _on_pick_primary_color(self):
        cur_hex = ass_color_to_hex(self.project.render_settings.primary_color, "#000000") if self.project else "#000000"
        chosen = QColorDialog.getColor(QColor(cur_hex), self, "选择字幕文字颜色")
        if not chosen.isValid():
            return
        ass_col = hex_to_ass_color(chosen.name(), "&H00000000")
        if self.project:
            self.project.set_subtitle_style(style_preset=CUSTOM_STYLE_PRESET_KEY, primary_color=ass_col)
            self.project_modified.emit()
        self.combo_style.blockSignals(True)
        idx = self.combo_style.findData(CUSTOM_STYLE_PRESET_KEY)
        if idx != -1:
            self.combo_style.setCurrentIndex(idx)
        self.combo_style.blockSignals(False)
        try:
            self.prefs_store.save_subtitle_prefs({
                "style_preset": CUSTOM_STYLE_PRESET_KEY,
                "primary_color": ass_col,
                "outline_color": self.project.render_settings.outline_color if self.project else "&H00FFFFFF",
            })
        except Exception:
            pass
        self._sync_color_buttons()
        self._update_preview_strip()

    def _on_pick_outline_color(self):
        cur_hex = ass_color_to_hex(self.project.render_settings.outline_color, "#FFFFFF") if self.project else "#FFFFFF"
        chosen = QColorDialog.getColor(QColor(cur_hex), self, "选择字幕描边颜色")
        if not chosen.isValid():
            return
        ass_col = hex_to_ass_color(chosen.name(), "&H00FFFFFF")
        if self.project:
            self.project.set_subtitle_style(style_preset=CUSTOM_STYLE_PRESET_KEY, outline_color=ass_col)
            self.project_modified.emit()
        self.combo_style.blockSignals(True)
        idx = self.combo_style.findData(CUSTOM_STYLE_PRESET_KEY)
        if idx != -1:
            self.combo_style.setCurrentIndex(idx)
        self.combo_style.blockSignals(False)
        try:
            self.prefs_store.save_subtitle_prefs({
                "style_preset": CUSTOM_STYLE_PRESET_KEY,
                "primary_color": self.project.render_settings.primary_color if self.project else "&H00000000",
                "outline_color": ass_col,
            })
        except Exception:
            pass
        self._sync_color_buttons()
        self._update_preview_strip()

    def _on_style_preset_changed(self):
        if self._is_populating:
            return
        preset_key = self.combo_style.currentData()
        if preset_key == CUSTOM_STYLE_PRESET_KEY:
            return
        preset = get_subtitle_style_preset(preset_key)
        if self.project:
            self.project.set_subtitle_style(style_preset=preset.key)
            self.project_modified.emit()
        try:
            self.prefs_store.save_subtitle_prefs({
                "style_preset": preset.key,
                "primary_color": preset.primary_color,
                "outline_color": preset.outline_color,
                "outline_width": preset.outline_width,
                "shadow": preset.shadow,
                "bold": preset.bold,
            })
        except Exception:
            pass
        self._sync_color_buttons()
        self._update_preview_strip()

    def _on_font_size_changed(self, new_val: int):
        if self._is_populating or not self.project:
            return
        try:
            self.project.set_font_size(new_val)
            try:
                self.prefs_store.save_subtitle_prefs({"font_size": int(new_val)})
            except Exception:
                pass
            self._update_preview_strip()
            self.project_modified.emit()
        except Exception as e:
            QMessageBox.warning(self, "字号设置无效", str(e))
            self.spin_font_size.setValue(self.project.render_settings.font_size)

    def _refresh_font_list(self):
        """Populates combo_font with custom and standard fonts."""
        if not hasattr(self, "combo_font"):
            return
        current = self.combo_font.currentText()
        self.combo_font.blockSignals(True)
        self.combo_font.clear()
        fonts = self.font_manager.get_available_fonts()
        for f in fonts:
            self.combo_font.addItem(f)
        target = current or (self.project.render_settings.font_name if self.project else "Microsoft YaHei")
        if target and self.combo_font.findText(target) != -1:
            self.combo_font.setCurrentText(target)
        elif self.combo_font.findText("Microsoft YaHei") != -1:
            self.combo_font.setCurrentText("Microsoft YaHei")
        self.combo_font.blockSignals(False)

    def _on_font_name_changed(self, new_font: str):
        if self._is_populating or not self.project:
            return
        try:
            self.project.set_font_name(new_font)
            try:
                self.prefs_store.save_subtitle_prefs({"font_name": new_font})
            except Exception:
                pass
            self._update_preview_strip()
            self.project_modified.emit()
        except Exception as e:
            QMessageBox.warning(self, "字体设置无效", str(e))
            if hasattr(self, "combo_font"):
                self.combo_font.setCurrentText(self.project.render_settings.font_name)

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
            if self.project:
                self.project.set_font_name(primary_family)
                self.project_modified.emit()
            self._update_preview_strip()
            QMessageBox.information(self, "字体导入成功", f"成功添加并装载新字体: {primary_family}\n({Path(f).name})")
        else:
            QMessageBox.warning(self, "字体导入失败", msg)

    def _update_preview_strip(self, text: Optional[str] = None):
        if text:
            self._current_preview_text = text.replace("\n", " ")
        font_sz = self.spin_font_size.value() if hasattr(self, "spin_font_size") else 16
        font_name = (
            self.combo_font.currentText()
            if hasattr(self, "combo_font") and self.combo_font.currentText()
            else (self.project.render_settings.font_name if self.project else "Microsoft YaHei")
        )
        if self.project:
            rs = self.project.render_settings
            fg_hex = ass_color_to_hex(rs.primary_color, "#FFFFFF")
            outline_hex = ass_color_to_hex(rs.outline_color, "#000000")
            outline_w = rs.outline_width
            shadow = getattr(rs, "shadow", 0)
            bold = getattr(rs, "bold", True)
        else:
            preset = get_subtitle_style_preset(
                self.combo_style.currentData() if hasattr(self, "combo_style") else None
            )
            fg_hex = preset.preview_fg
            outline_hex = preset.preview_outline
            outline_w = preset.outline_width
            shadow = preset.shadow
            bold = preset.bold

        if hasattr(self, "lbl_preview_text"):
            self.lbl_preview_text.setText(self._current_preview_text)
            ui_px = max(13, min(int(font_sz * 1.2), 24))
            self.lbl_preview_text.set_subtitle_style(
                font_name=font_name,
                font_px=ui_px,
                fg_hex=fg_hex,
                outline_hex=outline_hex,
                outline_width=outline_w,
                shadow=shadow,
                bold=bold,
            )

    def _on_cell_changed(self, row: int, col: int):
        if self._is_populating or not self.project:
            return

        sub_id_item = self.table.item(row, 0)
        if not sub_id_item:
            return
        sub_id = int(sub_id_item.text())

        try:
            if col == 1 or col == 2:
                # Timing changed
                start_val = float(self.table.item(row, 1).text())
                end_val = float(self.table.item(row, 2).text())
                self.project.edit_subtitle_timing(sub_id, start_val, end_val)
                self.project_modified.emit()
            elif col == 3:
                # Text changed
                new_text = self.table.item(row, 3).text().strip()
                self.project.edit_subtitle_text(sub_id, new_text)
                self.table.item(row, 3).setForeground(QColor("#007AFF"))
                self.project_modified.emit()
        except Exception as e:
            QMessageBox.warning(self, "修改字幕无效", str(e))
            self.refresh()
