"""
Main Window for ClipForge Application.
Integrates asset management, subtitle typography, video encoding settings,
batch timeline planning, and async task monitoring in a clean light Bento UI.
"""

import os
from pathlib import Path
import subprocess
import sys
from typing import Optional

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon, QCloseEvent
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter,
    QLabel, QPushButton, QSpinBox, QLineEdit, QFileDialog,
    QProgressBar, QScrollArea, QMessageBox, QFrame, QStackedWidget
)

from app.core.media_probe import probe_media
from app.core.timeline_builder import TimelineBuilder
from app.services.task_service import TaskService, TaskRecord, BatchStatistics, TaskState
from app.ui.threads import BatchExportThread, DetectHardwareThread
from app.ui.pages.workbench_page import WorkbenchPage
from app.ui.pages.color_matrix_page import ColorMatrixPage
from app.ui.widgets.asset_card import AssetCardWidget
from app.ui.widgets.subtitle_card import SubtitleCardWidget
from app.ui.widgets.video_card import VideoCardWidget
from app.ui.widgets.task_item_widget import TaskItemWidget
from app.ui.ui_helpers import tinted_icon, tinted_pixmap, apply_card_shadow
from app.utils.path_utils import ensure_dir


class MainWindow(QMainWindow):
    _PAGE_TITLES = [
        "批量混剪",
        "精细编辑工作台",
        "矩阵调色大师",
    ]

    def __init__(self, project_root: Optional[Path] = None):
        super().__init__()
        if getattr(sys, "frozen", False):
            base_dir = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
            exe_dir = Path(sys.executable).parent
            self.project_root = project_root or base_dir
            self.icons_dir = self.project_root / "resources" / "icons"
            self.default_output_dir = ensure_dir(exe_dir / "output")
            self.task_service = TaskService(log_dir=exe_dir / "logs")
        else:
            self.project_root = project_root or Path(__file__).resolve().parent.parent.parent
            self.icons_dir = self.project_root / "resources" / "icons"
            self.default_output_dir = ensure_dir(self.project_root / "output")
            self.task_service = TaskService(log_dir=self.project_root / "logs")

        self.export_thread: Optional[BatchExportThread] = None
        self._hw_detect_thread: Optional[DetectHardwareThread] = None
        self._user_changed_workers: bool = False
        self._sidebar_collapsed: bool = False
        self.task_widgets: dict[str, TaskItemWidget] = {}
        self.latest_manifest_path: Optional[Path] = None

        self._init_window()
        self._init_ui()
        self._load_theme()
        self._start_hw_detection()

    def _init_window(self):
        self.setWindowTitle("ClipForge 3.0 - 智能短视频工坊")
        self.setMinimumSize(1160, 780)
        self.resize(1320, 860)

        logo_path = self.icons_dir / "logo.png"
        if logo_path.is_file():
            self.setWindowIcon(QIcon(str(logo_path)))

    def _load_theme(self):
        qss_path = self.project_root / "resources" / "styles" / "light_theme.qss"
        if not qss_path.is_file():
            qss_path = self.project_root / "resources" / "styles" / "dark_theme.qss"
        if qss_path.is_file():
            self.setStyleSheet(qss_path.read_text(encoding="utf-8"))

    def _init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        root_layout = QHBoxLayout(central_widget)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # 1. Left Collapsible Sidebar (Reference-inspired)
        self.sidebar = self._create_sidebar()
        root_layout.addWidget(self.sidebar)

        # 2. Right Main Content Area
        content_host = QWidget()
        content_layout = QVBoxLayout(content_host)
        content_layout.setContentsMargins(24, 18, 24, 18)
        content_layout.setSpacing(14)

        # Top Page Header (Large bold title + Right green ready indicator)
        content_layout.addLayout(self._create_page_header())

        # Stacked Pages
        self.stack = QStackedWidget()

        # Page 0: Batch Mix Bento Workspace
        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(14)

        # Left Column: Scrollable Config Cards
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.NoFrame)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left_content = QWidget()
        left_layout = QVBoxLayout(left_content)
        left_layout.setContentsMargins(2, 2, 8, 8)
        left_layout.setSpacing(14)

        self.asset_card = AssetCardWidget(self.icons_dir)
        self.subtitle_card = SubtitleCardWidget(self.icons_dir)
        self.video_card = VideoCardWidget(self.icons_dir)

        apply_card_shadow(self.asset_card)
        apply_card_shadow(self.subtitle_card)
        apply_card_shadow(self.video_card)

        left_layout.addWidget(self.asset_card)
        left_layout.addWidget(self.subtitle_card)
        left_layout.addWidget(self.video_card)
        left_layout.addStretch()
        left_scroll.setWidget(left_content)

        # Right Column: Hero Batch Control Card & Bento Task Monitor
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(4, 2, 2, 8)
        right_layout.setSpacing(14)

        self.batch_control_card = self._create_batch_control_card()
        self.monitor_card = self._create_monitor_card()
        apply_card_shadow(self.batch_control_card)
        apply_card_shadow(self.monitor_card)

        right_layout.addWidget(self.batch_control_card)
        right_layout.addWidget(self.monitor_card, stretch=1)

        splitter.addWidget(left_scroll)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 6)
        splitter.setStretchFactor(1, 5)

        self.stack.addWidget(splitter)

        # Page 1: Workbench
        self.workbench_page = WorkbenchPage(self.project_root, self.icons_dir)
        self.stack.addWidget(self.workbench_page)

        # Page 2: Color Matrix Studio
        self.color_matrix_page = ColorMatrixPage(self.project_root, self.icons_dir)
        self.stack.addWidget(self.color_matrix_page)

        content_layout.addWidget(self.stack, stretch=1)
        root_layout.addWidget(content_host, stretch=1)

    def _create_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("SidebarFrame")
        sidebar.setFixedWidth(196)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 16, 12, 16)
        layout.setSpacing(6)

        # Top row: Collapse button + Brand logo
        top_row = QHBoxLayout()
        top_row.setContentsMargins(2, 0, 2, 8)
        top_row.setSpacing(8)

        self.btn_toggle_sidebar = QPushButton()
        self.btn_toggle_sidebar.setProperty("class", "SidebarToggleBtn")
        self.btn_toggle_sidebar.setFixedSize(34, 34)
        self.btn_toggle_sidebar.setCursor(Qt.PointingHandCursor)
        self.btn_toggle_sidebar.setToolTip("折叠 / 展开侧边栏")
        self.btn_toggle_sidebar.setIcon(tinted_icon(self.icons_dir, "panel-left.svg", "#4B5563", 20))
        self.btn_toggle_sidebar.setIconSize(QSize(18, 18))
        self.btn_toggle_sidebar.clicked.connect(self._toggle_sidebar)
        top_row.addWidget(self.btn_toggle_sidebar)

        self.lbl_brand = QLabel("ClipForge")
        self.lbl_brand.setStyleSheet(
            "font-size: 15px; font-weight: 800; color: #111827; letter-spacing: -0.3px;"
        )
        top_row.addWidget(self.lbl_brand)
        top_row.addStretch()
        layout.addLayout(top_row)

        # Navigation Buttons
        self.btn_nav_batch = QPushButton("  批量混剪")
        self.btn_nav_batch.setProperty("class", "SidebarNavBtnActive")
        self.btn_nav_batch.setCursor(Qt.PointingHandCursor)
        self.btn_nav_batch.setMinimumHeight(42)
        self.btn_nav_batch.setIcon(tinted_icon(self.icons_dir, "layout-dashboard.svg", "#007AFF", 20))
        self.btn_nav_batch.setIconSize(QSize(18, 18))
        self.btn_nav_batch.clicked.connect(lambda: self._switch_page(0))

        self.btn_nav_workbench = QPushButton("  编辑工作台")
        self.btn_nav_workbench.setProperty("class", "SidebarNavBtn")
        self.btn_nav_workbench.setCursor(Qt.PointingHandCursor)
        self.btn_nav_workbench.setMinimumHeight(42)
        self.btn_nav_workbench.setIcon(tinted_icon(self.icons_dir, "scissors.svg", "#4B5563", 20))
        self.btn_nav_workbench.setIconSize(QSize(18, 18))
        self.btn_nav_workbench.clicked.connect(lambda: self._switch_page(1))

        self.btn_nav_color = QPushButton("  矩阵调色")
        self.btn_nav_color.setProperty("class", "SidebarNavBtn")
        self.btn_nav_color.setCursor(Qt.PointingHandCursor)
        self.btn_nav_color.setMinimumHeight(42)
        self.btn_nav_color.setIcon(tinted_icon(self.icons_dir, "palette.svg", "#4B5563", 20))
        self.btn_nav_color.setIconSize(QSize(18, 18))
        self.btn_nav_color.clicked.connect(lambda: self._switch_page(2))

        layout.addWidget(self.btn_nav_batch)
        layout.addWidget(self.btn_nav_workbench)
        layout.addWidget(self.btn_nav_color)

        layout.addStretch()

        # Subtle Version Footer
        self.lbl_version = QLabel("v3.0 · 本地引擎")
        self.lbl_version.setStyleSheet("color: #6B7280; font-size: 11px; padding-left: 10px;")
        layout.addWidget(self.lbl_version)

        return sidebar

    def _toggle_sidebar(self):
        self._sidebar_collapsed = not self._sidebar_collapsed
        if self._sidebar_collapsed:
            self.sidebar.setFixedWidth(64)
            self.lbl_brand.hide()
            self.lbl_version.hide()
            self.btn_nav_batch.setText("")
            self.btn_nav_workbench.setText("")
            self.btn_nav_color.setText("")
            self.btn_nav_batch.setToolTip("批量混剪")
            self.btn_nav_workbench.setToolTip("精细编辑工作台")
            self.btn_nav_color.setToolTip("矩阵调色大师")
        else:
            self.sidebar.setFixedWidth(196)
            self.lbl_brand.show()
            self.lbl_version.show()
            self.btn_nav_batch.setText("  批量混剪")
            self.btn_nav_workbench.setText("  编辑工作台")
            self.btn_nav_color.setText("  矩阵调色")

    def _create_page_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 2)
        header.setSpacing(12)

        self.lbl_page_title = QLabel(self._PAGE_TITLES[0])
        self.lbl_page_title.setProperty("class", "PageTitle")
        header.addWidget(self.lbl_page_title)

        header.addStretch()

        badge_offline = QLabel("纯本地运行 · 零云端依赖")
        badge_offline.setProperty("class", "BadgeSuccess")
        header.addWidget(badge_offline)

        # Signature circular green status indicator (matching reference top-right)
        status_dot = QLabel()
        status_dot.setFixedSize(34, 34)
        status_dot.setAlignment(Qt.AlignCenter)
        status_dot.setToolTip("本地 FFmpeg 渲染引擎就绪")
        status_dot.setPixmap(tinted_pixmap(self.icons_dir, "check.svg", "#065F46", 16))
        status_dot.setStyleSheet(
            "background-color: #86EFAC; border-radius: 17px; border: 1px solid #4ADE80;"
        )
        header.addWidget(status_dot)
        return header

    def _switch_page(self, index: int):
        self.stack.setCurrentIndex(index)
        if 0 <= index < len(self._PAGE_TITLES):
            self.lbl_page_title.setText(self._PAGE_TITLES[index])

        if index == 0 and hasattr(self, "subtitle_card"):
            self.subtitle_card.reload_from_preferences()

        nav_items = [
            (self.btn_nav_batch, "layout-dashboard.svg"),
            (self.btn_nav_workbench, "scissors.svg"),
            (self.btn_nav_color, "palette.svg"),
        ]
        for idx, (btn, icon_name) in enumerate(nav_items):
            is_active = (idx == index)
            btn.setProperty("class", "SidebarNavBtnActive" if is_active else "SidebarNavBtn")
            btn.setIcon(tinted_icon(self.icons_dir, icon_name, "#007AFF" if is_active else "#4B5563", 20))
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _create_batch_control_card(self) -> QFrame:
        card = QFrame()
        card.setProperty("class", "CardFrame")
        outer = QHBoxLayout(card)
        outer.setContentsMargins(20, 18, 22, 18)
        outer.setSpacing(18)

        # Left side: Status header + Export parameters
        left_col = QVBoxLayout()
        left_col.setSpacing(12)

        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(8)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(tinted_pixmap(self.icons_dir, "sliders.svg", "#007AFF", 17))
        hdr_row.addWidget(icon_lbl)

        title = QLabel("批量导出控制")
        title.setProperty("class", "SectionTitle")
        hdr_row.addWidget(title)

        self.lbl_run_status = QLabel("未运行")
        self.lbl_run_status.setProperty("class", "BadgePending")
        hdr_row.addWidget(self.lbl_run_status)
        hdr_row.addStretch()
        left_col.addLayout(hdr_row)

        # Row 1: Version count + Concurrency
        row1 = QHBoxLayout()
        row1.setSpacing(10)

        lbl_cnt = QLabel("单篇混剪版本")
        lbl_cnt.setProperty("class", "SubText")
        row1.addWidget(lbl_cnt)

        self.spin_count = QSpinBox()
        self.spin_count.setRange(1, 50)
        self.spin_count.setValue(1)
        self.spin_count.setAlignment(Qt.AlignCenter)
        self.spin_count.setMinimumWidth(92)
        self.spin_count.setToolTip("单篇模式下生成的不同画面混剪版本数；多篇批量模式下可在左侧任务清单中为各小说独立定制")
        row1.addWidget(self.spin_count)

        row1.addSpacing(8)
        lbl_wk = QLabel("并行并发数")
        lbl_wk.setProperty("class", "SubText")
        row1.addWidget(lbl_wk)

        self.spin_workers = QSpinBox()
        max_cpu_workers = max(4, min(8, os.cpu_count() or 4))
        self.spin_workers.setRange(1, max_cpu_workers)
        self.spin_workers.setValue(2)
        self.spin_workers.setAlignment(Qt.AlignCenter)
        self.spin_workers.setMinimumWidth(112)
        self.spin_workers.setSuffix(" 任务")
        self.spin_workers.setToolTip("设置同时并行渲染的任务数 (建议 2~4 任务，配合硬件加速可大幅缩短总耗时)")
        self.spin_workers.valueChanged.connect(self._on_workers_spin_changed)
        row1.addWidget(self.spin_workers)
        row1.addStretch()
        left_col.addLayout(row1)

        # Row 2: Output Directory
        row2 = QHBoxLayout()
        row2.setSpacing(8)
        lbl_out = QLabel("输出目录")
        lbl_out.setProperty("class", "SubText")
        row2.addWidget(lbl_out)

        self.input_output_dir = QLineEdit(str(self.default_output_dir))
        self.input_output_dir.setReadOnly(True)
        self.input_output_dir.setToolTip(str(self.default_output_dir))
        btn_browse_out = QPushButton("更改目录")
        btn_browse_out.setCursor(Qt.PointingHandCursor)
        btn_browse_out.setIcon(tinted_icon(self.icons_dir, "folder-open.svg", "#374151", 16))
        btn_browse_out.setIconSize(QSize(14, 14))
        btn_browse_out.clicked.connect(self._browse_output_dir)

        row2.addWidget(self.input_output_dir, stretch=1)
        row2.addWidget(btn_browse_out)
        left_col.addLayout(row2)

        outer.addLayout(left_col, stretch=1)

        # Right side: Signature Circular Royal-Blue Play Action + Cancel Button
        action_col = QVBoxLayout()
        action_col.setAlignment(Qt.AlignCenter)
        action_col.setSpacing(8)

        self.btn_start = QPushButton()
        self.btn_start.setProperty("class", "HeroPlayBtn")
        self.btn_start.setFixedSize(60, 60)
        self.btn_start.setCursor(Qt.PointingHandCursor)
        self.btn_start.setToolTip("开始批量混剪导出")
        self.btn_start.setIcon(tinted_icon(self.icons_dir, "play.svg", "#FFFFFF", 26))
        self.btn_start.setIconSize(QSize(24, 24))
        self.btn_start.clicked.connect(self._start_batch_export)
        apply_card_shadow(self.btn_start, blur_radius=18, y_offset=6, alpha=70, color_hex="#007AFF")

        self.lbl_start_hint = QLabel("开始导出")
        self.lbl_start_hint.setAlignment(Qt.AlignCenter)
        self.lbl_start_hint.setStyleSheet("color: #007AFF; font-size: 12px; font-weight: 700;")

        self.btn_cancel_all = QPushButton("全部取消")
        self.btn_cancel_all.setProperty("class", "DangerBtn")
        self.btn_cancel_all.setCursor(Qt.PointingHandCursor)
        self.btn_cancel_all.setFixedHeight(30)
        self.btn_cancel_all.setEnabled(False)
        self.btn_cancel_all.clicked.connect(self._cancel_all_tasks)

        action_col.addWidget(self.btn_start, alignment=Qt.AlignCenter)
        action_col.addWidget(self.lbl_start_hint, alignment=Qt.AlignCenter)
        action_col.addWidget(self.btn_cancel_all, alignment=Qt.AlignCenter)

        outer.addLayout(action_col)
        return card

    def _create_monitor_card(self) -> QFrame:
        card = QFrame()
        card.setProperty("class", "CardFrame")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        # Header Row
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        icon_lbl = QLabel()
        icon_lbl.setPixmap(tinted_pixmap(self.icons_dir, "eye.svg", "#007AFF", 17))
        top_row.addWidget(icon_lbl)

        title = QLabel("任务监视与实时进度")
        title.setProperty("class", "SectionTitle")
        top_row.addWidget(title)
        top_row.addStretch()

        self.btn_open_out_dir = QPushButton("打开输出目录")
        self.btn_open_out_dir.setCursor(Qt.PointingHandCursor)
        self.btn_open_out_dir.setIcon(tinted_icon(self.icons_dir, "external-link.svg", "#374151", 15))
        self.btn_open_out_dir.setIconSize(QSize(13, 13))
        self.btn_open_out_dir.clicked.connect(self._open_output_dir)

        self.btn_view_manifest = QPushButton("查看导出清单")
        self.btn_view_manifest.setCursor(Qt.PointingHandCursor)
        self.btn_view_manifest.setIcon(tinted_icon(self.icons_dir, "file-text.svg", "#374151", 15))
        self.btn_view_manifest.setIconSize(QSize(13, 13))
        self.btn_view_manifest.setEnabled(False)
        self.btn_view_manifest.clicked.connect(self._view_manifest)

        top_row.addWidget(self.btn_open_out_dir)
        top_row.addWidget(self.btn_view_manifest)
        layout.addLayout(top_row)

        # Bento 4-KPI Metric Strip (matching reference numeric metric cards)
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(10)

        self.lbl_stat_total, tile_total = self._make_metric_tile("总任务", "0", "#111827")
        self.lbl_stat_running, tile_running = self._make_metric_tile("导出中", "0", "#007AFF")
        self.lbl_stat_success, tile_success = self._make_metric_tile("成功", "0", "#10B981")
        self.lbl_stat_failed, tile_failed = self._make_metric_tile("失败", "0", "#EF4444")

        kpi_row.addWidget(tile_total, stretch=1)
        kpi_row.addWidget(tile_running, stretch=1)
        kpi_row.addWidget(tile_success, stretch=1)
        kpi_row.addWidget(tile_failed, stretch=1)
        layout.addLayout(kpi_row)

        # Overall Weighted Progress Bar
        self.overall_progress_bar = QProgressBar()
        self.overall_progress_bar.setRange(0, 100)
        self.overall_progress_bar.setValue(0)
        self.overall_progress_bar.setFixedHeight(14)
        layout.addWidget(self.overall_progress_bar)

        # Prewarm cache status banner
        self.lbl_prewarm_status = QLabel("")
        self.lbl_prewarm_status.setStyleSheet(
            "color: #007AFF; font-size: 12px; font-weight: 600; padding: 2px 0;"
        )
        self.lbl_prewarm_status.hide()
        layout.addWidget(self.lbl_prewarm_status)

        # Task Items Scroll Area
        self.task_scroll = QScrollArea()
        self.task_scroll.setWidgetResizable(True)
        self.task_scroll.setFrameShape(QFrame.NoFrame)

        self.task_container = QWidget()
        self.task_container_layout = QVBoxLayout(self.task_container)
        self.task_container_layout.setContentsMargins(0, 0, 2, 0)
        self.task_container_layout.setSpacing(8)

        self.lbl_empty_tasks = QLabel("暂无任务数据 · 配置左侧素材后点击右上角蓝色按钮开始导出")
        self.lbl_empty_tasks.setAlignment(Qt.AlignCenter)
        self.lbl_empty_tasks.setStyleSheet("color: #9CA3AF; font-size: 12.5px; padding: 36px 12px;")
        self.task_container_layout.addWidget(self.lbl_empty_tasks)
        self.task_container_layout.addStretch()

        self.task_scroll.setWidget(self.task_container)
        layout.addWidget(self.task_scroll, stretch=1)

        return card

    def _make_metric_tile(self, label: str, initial_val: str, accent_color: str) -> tuple[QLabel, QFrame]:
        tile = QFrame()
        tile.setProperty("class", "MetricTile")
        tl = QVBoxLayout(tile)
        tl.setContentsMargins(12, 10, 12, 10)
        tl.setSpacing(2)

        lbl_name = QLabel(label)
        lbl_name.setProperty("class", "MetricLabel")

        lbl_val = QLabel(initial_val)
        lbl_val.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {accent_color};")

        tl.addWidget(lbl_name)
        tl.addWidget(lbl_val)
        return lbl_val, tile

    def _set_run_badge(self, text: str, css_class: str):
        self.lbl_run_status.setText(text)
        self.lbl_run_status.setProperty("class", css_class)
        self.lbl_run_status.style().unpolish(self.lbl_run_status)
        self.lbl_run_status.style().polish(self.lbl_run_status)

    def _start_hw_detection(self):
        """Probes available GPU hardware encoder asynchronously on startup."""
        self._hw_detect_thread = DetectHardwareThread(self)
        self._hw_detect_thread.sig_detected.connect(self._on_hw_detected)
        self._hw_detect_thread.start()

    def _on_hw_detected(self, profile, rec_workers: int):
        self.video_card.set_detected_hardware(profile)
        if not self._user_changed_workers and rec_workers >= 1:
            clamped = min(max(1, rec_workers), self.spin_workers.maximum())
            self.spin_workers.blockSignals(True)
            self.spin_workers.setValue(clamped)
            self.spin_workers.blockSignals(False)

    def _on_workers_spin_changed(self, _val: int):
        self._user_changed_workers = True

    def _browse_output_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择成品输出目录")
        if d:
            self.input_output_dir.setText(d)
            self.input_output_dir.setToolTip(d)

    def _start_batch_export(self):
        # 1. Validation before export
        novel_tasks = self.asset_card.get_novel_tasks(default_count=self.spin_count.value())
        scan_res = self.asset_card.scan_result
        output_dir = self.input_output_dir.text()

        if not novel_tasks:
            if self.asset_card.is_batch_mode:
                QMessageBox.warning(self, "输入检查", "请先在多篇小说清单中添加至少 1 本小说任务（支持目录自动配对或多选文件添加）！")
            else:
                QMessageBox.warning(self, "输入检查", "请先选择有效的小说配音音频文件！")
            return

        if not scan_res or scan_res.valid_count == 0:
            QMessageBox.warning(self, "输入检查", "请先选择视频素材文件夹并确保扫描到至少 1 个有效视频！")
            return

        if not output_dir or not Path(output_dir).is_dir():
            QMessageBox.warning(self, "输入检查", "指定的输出目录不存在或不可写！")
            return

        # 2. Build TimelinePlans and tasks for each novel task
        sub_cfg = self.subtitle_card.get_subtitle_config()
        tpl_path = self.asset_card.template_path if self.asset_card.enable_template else None
        export_opts = self.video_card.get_export_options(
            sub_config=sub_cfg,
            template_png_path=tpl_path,
            enable_template=self.asset_card.enable_template and bool(tpl_path)
        )

        self.task_service.clear_all_tasks()
        all_new_tasks = []
        builder = TimelineBuilder()

        try:
            for item in novel_tasks:
                if not item.is_valid:
                    continue

                audio_dur = item.audio_duration
                if audio_dur <= 0:
                    audio_meta = probe_media(item.audio_path)
                    if not audio_meta.is_valid_audio:
                        raise ValueError(f"小说音频文件无效或无法读取: {item.audio_path}")
                    audio_dur = audio_meta.duration
                    item.audio_duration = audio_dur

                count = item.export_count if self.asset_card.is_batch_mode else self.spin_count.value()
                plans = builder.build_plans_from_scan(
                    scan_res=scan_res,
                    audio_duration=audio_dur,
                    count=max(1, count),
                )

                created = self.task_service.create_batch(
                    plans=plans,
                    audio_path=item.audio_path,
                    srt_path=item.srt_path,
                    output_dir=output_dir,
                    options=export_opts,
                    filename_prefix=item.novel_title
                )
                all_new_tasks.extend(created)
        except Exception as e:
            QMessageBox.critical(self, "组合计划生成失败", f"构建视频编排时间轴失败:\n{str(e)}")
            return

        if not all_new_tasks:
            QMessageBox.warning(self, "任务检查", "未能创建任何有效导出任务，请检查小说音频与时长设置。")
            return

        # Clear existing task widgets
        for w in self.task_widgets.values():
            w.setParent(None)
        self.task_widgets.clear()
        self.lbl_empty_tasks.hide()

        for t in all_new_tasks:
            w = TaskItemWidget(
                task=t,
                icons_dir=self.icons_dir,
                on_cancel=self._cancel_single_task,
                on_retry=self._retry_single_task
            )
            self.task_widgets[t.task_id] = w
            self.task_container_layout.insertWidget(
                self.task_container_layout.count() - 1, w
            )

        # 4. Lock inputs and start export thread
        self.btn_start.setEnabled(False)
        self.lbl_start_hint.setText("导出中...")
        self.btn_cancel_all.setEnabled(True)
        self.spin_count.setEnabled(False)
        self.spin_workers.setEnabled(False)
        self._set_run_badge("运行中", "BadgeRunning")

        self.task_service.max_workers = self.spin_workers.value()

        self.export_thread = BatchExportThread(self.task_service)
        self.export_thread.sig_task_updated.connect(self._on_task_updated)
        self.export_thread.sig_batch_updated.connect(self._on_batch_updated)
        self.export_thread.sig_prewarm_progress.connect(self._on_prewarm_progress)
        self.export_thread.sig_finished.connect(self._on_batch_finished)
        self.export_thread.start()

    def _on_prewarm_progress(self, done: int, total: int, clip_name: str):
        if done < total:
            self.lbl_prewarm_status.setText(
                f"正在并行预处理加速缓存 ({done}/{total}): {clip_name}"
            )
            self.lbl_prewarm_status.show()
        else:
            self.lbl_prewarm_status.setText(
                f"素材加速缓存已就绪 ({total}/{total})，正在高速并行渲染..."
            )
            self.lbl_prewarm_status.show()

    def _on_task_updated(self, task: TaskRecord):
        if task.state == TaskState.RUNNING and task.progress > 0.01:
            self.lbl_prewarm_status.hide()
        widget = self.task_widgets.get(task.task_id)
        if widget:
            widget.update_task_state(task)

    def _on_batch_updated(self, stats: BatchStatistics):
        self.overall_progress_bar.setValue(int(stats.weighted_progress * 100))
        self.lbl_stat_total.setText(str(stats.total))
        self.lbl_stat_running.setText(str(stats.running))
        self.lbl_stat_success.setText(str(stats.success))
        self.lbl_stat_failed.setText(str(stats.failed))

    def _on_batch_finished(self, stats: BatchStatistics):
        self.lbl_prewarm_status.hide()
        self.btn_start.setEnabled(True)
        self.lbl_start_hint.setText("开始导出")
        self.btn_cancel_all.setEnabled(False)
        self.spin_count.setEnabled(True)
        self.spin_workers.setEnabled(True)

        if stats.failed == 0 and stats.cancelled == 0:
            self._set_run_badge("已完成", "BadgeSuccess")
        else:
            self._set_run_badge("已结束", "BadgePending")

        out_dir = self.input_output_dir.text()
        self.latest_manifest_path = self.task_service.generate_manifest(out_dir)
        self.btn_view_manifest.setEnabled(True)

        if stats.failed == 0 and stats.cancelled == 0:
            QMessageBox.information(
                self,
                "批量导出完成",
                f"已全部导出完成！共生成 {stats.success} 条视频。\n\n已归档导出记录: {self.latest_manifest_path.name}"
            )
        else:
            QMessageBox.warning(
                self,
                "批次执行结束",
                f"批次已结束: 成功 {stats.success} 条, 失败 {stats.failed} 条, 取消 {stats.cancelled} 条。\n可通过任务列表单独重试失败项。"
            )

    def _cancel_single_task(self, task_id: str):
        self.task_service.cancel_task(task_id)

    def _retry_single_task(self, task_id: str):
        ok = self.task_service.retry_task(task_id)
        if ok and (not self.export_thread or not self.export_thread.isRunning()):
            self.task_service.max_workers = self.spin_workers.value()
            self.btn_start.setEnabled(False)
            self.lbl_start_hint.setText("导出中...")
            self.btn_cancel_all.setEnabled(True)
            self.spin_count.setEnabled(False)
            self.spin_workers.setEnabled(False)
            self._set_run_badge("运行中", "BadgeRunning")
            self.export_thread = BatchExportThread(self.task_service)
            self.export_thread.sig_task_updated.connect(self._on_task_updated)
            self.export_thread.sig_batch_updated.connect(self._on_batch_updated)
            self.export_thread.sig_prewarm_progress.connect(self._on_prewarm_progress)
            self.export_thread.sig_finished.connect(self._on_batch_finished)
            self.export_thread.start()

    def _cancel_all_tasks(self):
        self.task_service.cancel_all()

    def _open_output_dir(self):
        out_dir = self.input_output_dir.text()
        if os.path.isdir(out_dir):
            if os.name == "nt":
                subprocess.Popen(f'explorer "{out_dir}"')
            else:
                os.system(f'open "{out_dir}"')

    def _view_manifest(self):
        if self.latest_manifest_path and self.latest_manifest_path.is_file():
            if os.name == "nt":
                subprocess.Popen(f'notepad.exe "{self.latest_manifest_path}"')

    def closeEvent(self, event: QCloseEvent):
        """Intercepts window close to avoid orphaned FFmpeg processes."""
        stats = self.task_service.get_statistics()
        if stats.running > 0:
            reply = QMessageBox.question(
                self,
                "退出确认",
                f"当前有 {stats.running} 个视频正在导出中。\n关闭程序将立即终止视频渲染进程，是否确认退出？",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                self.task_service.cancel_all()
                if self.export_thread and self.export_thread.isRunning():
                    self.export_thread.terminate()
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()
