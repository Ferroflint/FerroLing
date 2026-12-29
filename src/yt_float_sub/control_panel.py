"""Modern 3-view main window: Focus Subtitle Home, Full Transcript, and Dedicated Settings."""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import QModelIndex, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListView,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from .adb_monitor import DeviceStatus, PlaybackSnapshot
from .config import AppConfig
from .overlay_ui import format_ms
from .settings_view import SettingsView
from .sync_engine import SubtitleCue
from .transcript_view import (
    ROLE_ACTIVE,
    ROLE_PRIMARY,
    ROLE_SECONDARY,
    TranscriptListModel,
    TranscriptView,
)


APP_STYLESHEET = """
QMainWindow, QWidget#rootWidget, QWidget#scrollContent {
    background-color: #0E1219;
    color: #E6EDF7;
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
    font-size: 13px;
}
QLabel {
    color: #CBD5E1;
    background-color: transparent;
}
QScrollArea {
    border: none;
    background-color: transparent;
}
QScrollBar:vertical {
    background: #10151F;
    width: 8px;
    margin: 2px;
    border-radius: 4px;
}
QScrollBar::handle:vertical {
    background: #334155;
    min-height: 28px;
    border-radius: 4px;
}
QScrollBar::handle:vertical:hover {
    background: #475569;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
QFrame#sidebar {
    background-color: #131823;
    border-right: 1px solid #202838;
}
QFrame#topbar {
    background-color: #131823;
    border-bottom: 1px solid #202838;
}
QFrame#card {
    background-color: #171D28;
    border: 1px solid #252E3E;
    border-radius: 14px;
}
QFrame#focusCard {
    background-color: #141A24;
    border: 1px solid #232D3F;
    border-radius: 18px;
}
QListView#transcriptView {
    background-color: #111620;
    border: 1px solid #232C3D;
    border-radius: 10px;
    outline: none;
    padding: 4px;
}
QPushButton#navBtn {
    background-color: transparent;
    color: #94A3B8;
    border: none;
    border-radius: 10px;
    padding: 11px 14px;
    text-align: left;
    font-size: 13px;
    font-weight: 600;
}
QPushButton#navBtn:hover {
    background-color: #1C2434;
    color: #E2E8F0;
}
QPushButton#navBtn:checked {
    background-color: rgba(59, 130, 246, 0.2);
    color: #93C5FD;
    border-left: 3px solid #3B82F6;
}
QLabel#appTitle {
    font-size: 17px;
    font-weight: 700;
    color: #FFFFFF;
}
QLabel#cardTitle {
    font-size: 14px;
    font-weight: 700;
    color: #DCE5F4;
}
QLabel#muted {
    color: #8B98B0;
    font-size: 12px;
}
QLabel#videoTitle {
    font-size: 13px;
    font-weight: 600;
    color: #E2E8F0;
}
QLineEdit, QComboBox {
    background-color: #10151F;
    border: 1px solid #2B364A;
    border-radius: 8px;
    padding: 6px 10px;
    color: #EAF0FA;
    selection-background-color: #3B82F6;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #4F8CFF;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox QAbstractItemView {
    background-color: #171D28;
    border: 1px solid #2B364A;
    color: #EAF0FA;
    selection-background-color: #2A4373;
}
QPushButton {
    background-color: #222B3B;
    color: #E6EDF7;
    border: 1px solid #2F3B50;
    border-radius: 8px;
    padding: 6px 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #2A3549;
    border-color: #3F4E69;
}
QPushButton:pressed {
    background-color: #1C2433;
}
QPushButton#primaryBtn {
    background-color: #3B82F6;
    border: 1px solid #4F8CFF;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton#primaryBtn:hover {
    background-color: #2563EB;
}
QPushButton#accentBtn {
    background-color: #1E3A5F;
    border: 1px solid #305C94;
    color: #93C5FD;
    font-weight: 600;
}
QPushButton#accentBtn:hover {
    background-color: #254875;
}
QPushButton#sourceTab {
    background-color: #1A2130;
    color: #94A3B8;
    border: 1px solid #263145;
    border-radius: 13px;
    padding: 4px 11px;
    font-size: 12px;
    font-weight: 500;
}
QPushButton#sourceTab:hover {
    background-color: #232D40;
    color: #E2E8F0;
}
QPushButton#sourceTab:checked {
    background-color: rgba(59, 130, 246, 0.24);
    color: #93C5FD;
    border: 1px solid #3B82F6;
    font-weight: 700;
}
QCheckBox {
    spacing: 7px;
    color: #DCE5F4;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid #3B4963;
    background-color: #10151F;
}
QCheckBox::indicator:checked {
    background-color: #3B82F6;
    border-color: #4F8CFF;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #232C3D;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: #3B82F6;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    width: 15px;
    height: 15px;
    margin: -5px 0;
    border-radius: 7px;
    background: #FFFFFF;
    border: 2px solid #3B82F6;
}
"""


def create_app_icon() -> QIcon:
    """Generate a crisp rounded gradient app icon with CC badge."""
    size = 64
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#3B82F6"))
    grad.setColorAt(1.0, QColor("#6366F1"))

    path = QPainterPath()
    path.addRoundedRect(4, 4, size - 8, size - 8, 16, 16)
    painter.fillPath(path, grad)

    painter.setPen(QColor("#FFFFFF"))
    font = QFont("Segoe UI", 22, QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "CC")
    painter.end()

    return QIcon(pixmap)


class FocusSubtitleDelegate(QStyledItemDelegate):
    """Centered immersive lyric/subtitle flow renderer for the Focus Home view."""

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config

    def _fonts(self, is_active: bool):
        fam = self.config.font_family or "Microsoft YaHei UI"
        if is_active:
            p_size = max(18, min(32, self.config.primary_font_size + 1))
            s_size = max(14, min(24, self.config.secondary_font_size))
        else:
            p_size = max(13, min(20, self.config.primary_font_size - 6))
            s_size = max(11, min(16, self.config.secondary_font_size - 5))
        p_font = QFont(fam, p_size)
        p_font.setBold(is_active)
        s_font = QFont(fam, s_size)
        return p_font, s_font

    @staticmethod
    def _text_h(font: QFont, text: str, width: int) -> int:
        if not text:
            return 0
        fm = QFontMetrics(font)
        return fm.boundingRect(
            0, 0, max(160, width), 1000, Qt.TextFlag.TextWordWrap, text
        ).height()

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        is_active = bool(index.data(ROLE_ACTIVE))
        p_font, s_font = self._fonts(is_active)
        avail_w = max(240, option.rect.width() - 80)
        en = index.data(ROLE_PRIMARY) or ""
        zh = (index.data(ROLE_SECONDARY) or "") if self.config.show_bilingual else ""

        en_h = self._text_h(p_font, en, avail_w)
        zh_h = self._text_h(s_font, zh, avail_w)
        gap = max(4, self.config.bilingual_gap) if zh_h else 0
        pad = 24 if is_active else 14
        return QSize(option.rect.width(), max(44, en_h + gap + zh_h + pad))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        is_active = bool(index.data(ROLE_ACTIVE))
        is_hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        rect = option.rect.adjusted(20, 4, -20, -4)

        if is_active:
            path = QPainterPath()
            path.addRoundedRect(rect, 12, 12)
            painter.fillPath(path, QColor(59, 130, 246, 28))
        elif is_hovered:
            path = QPainterPath()
            path.addRoundedRect(rect, 10, 10)
            painter.fillPath(path, QColor(255, 255, 255, 14))

        p_font, s_font = self._fonts(is_active)
        en = index.data(ROLE_PRIMARY) or ""
        zh = (index.data(ROLE_SECONDARY) or "") if self.config.show_bilingual else ""
        text_w = max(160, rect.width() - 32)
        en_h = self._text_h(p_font, en, text_w)
        zh_h = self._text_h(s_font, zh, text_w)
        gap = max(4, self.config.bilingual_gap) if zh_h else 0
        total_h = en_h + gap + zh_h
        y = rect.top() + max(4, (rect.height() - total_h) // 2)

        painter.setFont(p_font)
        if is_active:
            painter.setPen(QColor(self.config.primary_color or "#FFFFFF"))
        elif is_hovered:
            painter.setPen(QColor(226, 232, 240, 210))
        else:
            painter.setPen(QColor(148, 163, 184, 125))
        painter.drawText(
            QRect(rect.left() + 16, y, text_w, en_h + 4),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
            en,
        )
        y += en_h + gap

        if zh:
            painter.setFont(s_font)
            if is_active:
                painter.setPen(QColor(self.config.secondary_color or "#FFE082"))
            elif is_hovered:
                painter.setPen(QColor(255, 224, 130, 170))
            else:
                painter.setPen(QColor(148, 163, 184, 90))
            painter.drawText(
                QRect(rect.left() + 16, y, text_w, zh_h + 4),
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                zh,
            )

        painter.restore()


class FocusSubtitleListView(QListView):
    """Scrollable centered subtitle flow that pauses auto-follow briefly when user scrolls."""

    user_scrolled = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet(
            "QListView { background: transparent; border: none; outline: none; }"
        )

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        self.user_scrolled.emit()
        super().wheelEvent(event)


class ControlPanelWindow(QMainWindow):
    """Three-view desktop window: Focus Subtitle Home / Full Transcript / Settings."""

    refresh_connection_requested = Signal()
    toggle_overlay_requested = Signal()
    toggle_phone_play_pause_requested = Signal()
    manual_url_submitted = Signal(str)
    offset_changed = Signal(int)
    seek_cue_requested = Signal(int)  # target start_ms
    player_selected = Signal(str)  # "" = auto follow, or package name

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self._overlay_visible = True
        self._minimize_to_tray = False
        self._is_phone_playing = False
        self._current_en = ""
        self._current_zh = ""
        self._selected_package = ""  # "" means auto-follow active player
        self._last_sessions_sig: tuple = ()
        self._focus_cues: List[SubtitleCue] = []
        self._focus_auto_follow_paused = False
        self._focus_resume_timer = QTimer(self)
        self._focus_resume_timer.setSingleShot(True)
        self._focus_resume_timer.setInterval(4000)
        self._focus_resume_timer.timeout.connect(self._resume_focus_auto_follow)

        self.setWindowTitle("YT Float Sub · 安卓 YouTube 悬浮字幕")
        self.setWindowIcon(create_app_icon())
        self.resize(1020, 680)
        self.setMinimumSize(780, 540)
        self.setStyleSheet(APP_STYLESHEET)

        self.focus_model = TranscriptListModel(self)
        self.focus_delegate = FocusSubtitleDelegate(config, self)
        self.transcript_view = TranscriptView(self)
        self.settings_view = SettingsView(config, self)

        self._build_ui()
        self.sync_from_config(config)

    def set_minimize_to_tray(self, enabled: bool) -> None:
        self._minimize_to_tray = enabled

    def _build_ui(self) -> None:
        root_widget = QWidget(self)
        root_widget.setObjectName("rootWidget")
        self.setCentralWidget(root_widget)

        shell = QHBoxLayout(root_widget)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        # --- Left Navigation Sidebar ---
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(180)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(12, 18, 12, 16)
        side_layout.setSpacing(8)

        brand = QLabel("YT Float Sub")
        brand.setObjectName("appTitle")
        brand.setContentsMargins(8, 0, 0, 8)
        side_layout.addWidget(brand)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)

        self.btn_nav_focus = self._make_nav_btn("专注字幕", 0)
        self.btn_nav_full = self._make_nav_btn("全文字幕", 1)
        self.btn_nav_settings = self._make_nav_btn("偏好设置", 2)

        side_layout.addWidget(self.btn_nav_focus)
        side_layout.addWidget(self.btn_nav_full)
        side_layout.addWidget(self.btn_nav_settings)
        side_layout.addStretch()

        # Sidebar bottom quick status & gesture guide
        guide = QLabel(
            "悬浮窗快捷键\n"
            "· 左键拖动位置\n"
            "· 长按左键复制整句\n"
            "· 单击词汇复制\n"
            "· 滚轮调节字号\n"
            "· 中键开关翻译\n"
            "· 右键暂停 / 播放"
        )
        guide.setObjectName("muted")
        guide.setStyleSheet(
            "color: #64748B; font-size: 11px; line-height: 1.5; "
            "background: #10151F; border: 1px solid #1F2937; border-radius: 10px; padding: 10px;"
        )
        side_layout.addWidget(guide)

        shell.addWidget(sidebar)

        # --- Right Main Content Area ---
        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        # Global Top Status Bar
        topbar = QFrame()
        topbar.setObjectName("topbar")
        topbar.setFixedHeight(48)
        top_layout = QHBoxLayout(topbar)
        top_layout.setContentsMargins(14, 0, 14, 0)
        top_layout.setSpacing(8)

        self.conn_badge = QLabel("● 检测中")
        self.conn_badge.setSizePolicy(
            self.conn_badge.sizePolicy().horizontalPolicy(),
            self.conn_badge.sizePolicy().verticalPolicy(),
        )
        top_layout.addWidget(self.conn_badge, alignment=Qt.AlignmentFlag.AlignVCenter)

        # Compact horizontal player source tab bar
        self.player_tabs_container = QWidget()
        self.player_tabs_layout = QHBoxLayout(self.player_tabs_container)
        self.player_tabs_layout.setContentsMargins(2, 0, 2, 0)
        self.player_tabs_layout.setSpacing(6)
        self.player_tab_group = QButtonGroup(self)
        self.player_tab_group.setExclusive(True)
        top_layout.addWidget(self.player_tabs_container, alignment=Qt.AlignmentFlag.AlignVCenter)

        top_layout.addStretch()

        btn_refresh = QPushButton("刷新")
        btn_refresh.setStyleSheet("padding: 4px 10px; font-size: 12px;")
        btn_refresh.clicked.connect(self.refresh_connection_requested.emit)
        top_layout.addWidget(btn_refresh)
        chameleon_btn_qss = (
            "QPushButton { padding: 4px 10px; font-size: 12px; }"
            "QPushButton:checked { background: #176951; border-color: #1F8A6B; color: white; }"
        )
        self.btn_chameleon = QPushButton("变色龙")
        self.btn_chameleon.setCheckable(True)
        self.btn_chameleon.setToolTip(self.settings_view.chk_chameleon.toolTip())
        self.btn_chameleon.setStyleSheet(chameleon_btn_qss)
        self.btn_chameleon.toggled.connect(self.settings_view.chk_chameleon.setChecked)
        self.settings_view.chk_chameleon.toggled.connect(self.btn_chameleon.setChecked)
        top_layout.addWidget(self.btn_chameleon)
        self.btn_auto_place = QPushButton("自动找空白")
        self.btn_auto_place.setCheckable(True)
        self.btn_auto_place.setStyleSheet(chameleon_btn_qss)
        self.btn_auto_place.setToolTip("变色龙模式下自动移到空白区域。关闭后仍可手动拖动。")
        self.btn_chameleon.toggled.connect(self.btn_auto_place.setEnabled)
        self.btn_auto_place.clicked.connect(self._toggle_auto_place)
        top_layout.addWidget(self.btn_auto_place)

        self.btn_toggle_overlay = QPushButton("隐藏字幕")
        self.btn_toggle_overlay.setObjectName("primaryBtn")
        self.btn_toggle_overlay.setStyleSheet("padding: 4px 12px; font-size: 12px;")
        self.btn_toggle_overlay.clicked.connect(self.toggle_overlay_requested.emit)
        top_layout.addWidget(self.btn_toggle_overlay)

        right_col.addWidget(topbar)

        # Stacked Views
        self.stack = QStackedWidget()
        self.stack.setContentsMargins(18, 16, 18, 16)
        self.focus_view = self._build_focus_view()
        self.stack.addWidget(self.focus_view)
        self.stack.addWidget(self.transcript_view)
        self.stack.addWidget(self.settings_view)
        right_col.addWidget(self.stack, stretch=1)

        shell.addLayout(right_col, stretch=1)

        self.btn_nav_focus.setChecked(True)
        self.stack.setCurrentIndex(0)
        self._apply_badge_style("warning", "正在检测设备...")

    def _make_nav_btn(self, text: str, page_index: int) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("navBtn")
        btn.setCheckable(True)
        btn.clicked.connect(lambda: self.stack.setCurrentIndex(page_index))
        self.nav_group.addButton(btn, page_index)
        return btn

    def _build_focus_view(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)

        # Focused Subtitle Display Card (Scrollable + Click-to-Seek)
        focus_card = QFrame()
        focus_card.setObjectName("focusCard")
        fc_layout = QVBoxLayout(focus_card)
        fc_layout.setContentsMargins(20, 16, 20, 16)
        fc_layout.setSpacing(10)

        # Top micro row inside focus card
        meta_row = QHBoxLayout()
        self.sub_status_lbl = QLabel("在手机播放 YouTube / 网易云 / Spotify 后自动同步 · 滚轮上下浏览 · 点击字幕跳转播放")
        self.sub_status_lbl.setObjectName("muted")
        meta_row.addWidget(self.sub_status_lbl, stretch=1)

        self.btn_copy_current = QPushButton("复制当前句")
        self.btn_copy_current.setStyleSheet("padding: 4px 10px; font-size: 11px;")
        self.btn_copy_current.clicked.connect(self._copy_current_focus)
        meta_row.addWidget(self.btn_copy_current)
        fc_layout.addLayout(meta_row)

        self.focus_list = FocusSubtitleListView(focus_card)
        self.focus_list.setModel(self.focus_model)
        self.focus_list.setItemDelegate(self.focus_delegate)
        self.focus_list.setResizeMode(QListView.ResizeMode.Adjust)
        self.focus_list.user_scrolled.connect(self._on_focus_user_scrolled)
        self.focus_list.clicked.connect(self._on_focus_item_clicked)
        fc_layout.addWidget(self.focus_list, stretch=1)

        layout.addWidget(focus_card, stretch=1)

        # Compact Bottom Playback Control Bar
        bar = QFrame()
        bar.setObjectName("card")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(16, 12, 16, 12)
        bar_layout.setSpacing(10)

        info_col = QVBoxLayout()
        info_col.setSpacing(2)
        self.video_title_lbl = QLabel("尚未检测到播放中的 YouTube 视频")
        self.video_title_lbl.setObjectName("videoTitle")
        self.conn_detail_lbl = QLabel("连接安卓手机并开启 USB 调试即可开始")
        self.conn_detail_lbl.setObjectName("muted")
        info_col.addWidget(self.video_title_lbl)
        info_col.addWidget(self.conn_detail_lbl)
        bar_layout.addLayout(info_col, stretch=1)

        self.play_time_lbl = QLabel("⏸ 00:00")
        self.play_time_lbl.setStyleSheet(
            "color: #93C5FD; font-weight: 700; font-size: 14px; padding: 0 6px;"
        )
        bar_layout.addWidget(self.play_time_lbl)

        self.btn_phone_play_pause = QPushButton("播放 / 暂停")
        self.btn_phone_play_pause.setObjectName("accentBtn")
        self.btn_phone_play_pause.clicked.connect(self.toggle_phone_play_pause_requested.emit)
        bar_layout.addWidget(self.btn_phone_play_pause)

        btn_m = QPushButton("-0.5s")
        btn_m.clicked.connect(lambda: self._shift_offset(-500))
        bar_layout.addWidget(btn_m)

        self.btn_offset_reset = QPushButton("0.0s")
        self.btn_offset_reset.setToolTip("点击重置时间偏移")
        self.btn_offset_reset.clicked.connect(self._reset_offset)
        bar_layout.addWidget(self.btn_offset_reset)

        btn_p = QPushButton("+0.5s")
        btn_p.clicked.connect(lambda: self._shift_offset(500))
        bar_layout.addWidget(btn_p)

        btn_link = QPushButton("手动链接")
        btn_link.clicked.connect(self._prompt_manual_url)
        bar_layout.addWidget(btn_link)

        layout.addWidget(bar)
        return page

    # --- Public updates ---

    def _toggle_auto_place(self):
        self.config.auto_place = self.btn_auto_place.isChecked()
        self.settings_view.appearance_changed.emit()

    def sync_from_config(self, config: AppConfig) -> None:
        self.config = config
        self.settings_view.sync_from_config(config)
        self.btn_chameleon.blockSignals(True)
        self.btn_chameleon.setChecked(config.chameleon)
        self.btn_chameleon.blockSignals(False)
        self.btn_auto_place.blockSignals(True)
        self.btn_auto_place.setEnabled(config.chameleon)
        self.btn_auto_place.setChecked(config.auto_place)
        self.btn_auto_place.blockSignals(False)
        self.update_offset_display(config.offset_ms)
        self.apply_focus_styles()

    def apply_focus_styles(self) -> None:
        self.focus_delegate.config = self.config
        self.focus_list.doItemsLayout()
        self.focus_list.viewport().update()

    def _apply_badge_style(self, level: str, text: str, tooltip: str = "") -> None:
        palette = {
            "connected": ("#22C55E", "rgba(34, 197, 94, 0.14)", "rgba(34, 197, 94, 0.4)"),
            "warning": ("#F59E0B", "rgba(245, 158, 11, 0.14)", "rgba(245, 158, 11, 0.4)"),
            "error": ("#EF4444", "rgba(239, 68, 68, 0.14)", "rgba(239, 68, 68, 0.4)"),
        }
        fg, bg, border = palette.get(level, palette["warning"])
        self.conn_badge.setText(f"● {text}")
        self.conn_badge.setToolTip(tooltip or text)
        self.conn_badge.setStyleSheet(
            f"color: {fg}; background-color: {bg}; border: 1px solid {border}; "
            f"border-radius: 10px; padding: 3px 9px; font-weight: 700; font-size: 11px;"
        )

    def _on_player_tab_clicked(self, pkg: str) -> None:
        if pkg != self._selected_package:
            self._selected_package = pkg
            self.player_selected.emit(pkg)

    def _rebuild_player_tabs(
        self, connected: bool, sessions: List[PlaybackSnapshot]
    ) -> None:
        # Clear existing tab buttons
        for btn in list(self.player_tab_group.buttons()):
            self.player_tab_group.removeButton(btn)
        while self.player_tabs_layout.count():
            item = self.player_tabs_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        if not connected or not sessions:
            lbl = QLabel("等待播放器..." if connected else "未连接")
            lbl.setObjectName("muted")
            self.player_tabs_layout.addWidget(lbl)
            return

        # "自动" tab + one tab per detected app
        tab_specs = [("自动", "", "自动跟随当前正在播放的软件")]
        for s in sessions:
            icon = "▶" if s.is_playing else "⏸"
            tip = f"{s.source_display_name} · {s.title}" if s.title else s.source_display_name
            tab_specs.append((f"{icon} {s.source_display_name}", s.package, tip))

        matched_selected = any(pkg == self._selected_package for _, pkg, _ in tab_specs)
        active_pkg = self._selected_package if matched_selected else ""

        for label, pkg, tip in tab_specs:
            btn = QPushButton(label)
            btn.setObjectName("sourceTab")
            btn.setCheckable(True)
            btn.setToolTip(tip)
            btn.setChecked(pkg == active_pkg)
            btn.clicked.connect(lambda _=False, p=pkg: self._on_player_tab_clicked(p))
            self.player_tab_group.addButton(btn)
            self.player_tabs_layout.addWidget(btn)

    def update_device_status(
        self,
        status: DeviceStatus,
        snapshot: Optional[PlaybackSnapshot],
        all_sessions: Optional[List[PlaybackSnapshot]] = None,
    ) -> None:
        if status.connected:
            mode = "Wi-Fi" if status.is_wireless else "USB"
            short_badge = f"{status.model} · {mode}" if status.model else f"已连接 · {mode}"
        else:
            short_badge = status.summary
        self._apply_badge_style(status.level, short_badge, tooltip=f"{status.summary}\n{status.detail}")
        self.conn_detail_lbl.setText(status.detail or status.summary)

        sessions = list(all_sessions or ([] if snapshot is None else [snapshot]))

        sig = (
            status.connected,
            self._selected_package,
            tuple((s.package, s.is_playing, s.title[:24]) for s in sessions),
        )
        if sig != self._last_sessions_sig:
            self._last_sessions_sig = sig
            self._rebuild_player_tabs(status.connected, sessions)

        if not status.connected or snapshot is None:
            self._is_phone_playing = False
            return

        if snapshot.is_playing:
            self._is_phone_playing = True
            self.btn_phone_play_pause.setText("暂停手机")
        else:
            self._is_phone_playing = False
            self.btn_phone_play_pause.setText("继续播放")

        if snapshot.title:
            artist_suffix = f"  ·  {snapshot.artist}" if snapshot.artist else ""
            self.video_title_lbl.setText(f"{snapshot.title}{artist_suffix}")

    def update_focus_subtitles(
        self,
        prev_text: str,
        cur_primary: str,
        cur_secondary: str,
        next_text: str,
    ) -> None:
        self._current_en = cur_primary
        self._current_zh = cur_secondary

    def update_playback_time(self, position_ms: int, is_playing: bool) -> None:
        icon = "▶" if is_playing else "⏸"
        self.play_time_lbl.setText(f"{icon} {format_ms(position_ms)}")

    def update_subtitle_status(self, message: str, video_title: str = "") -> None:
        self.sub_status_lbl.setText(message)
        if video_title:
            self.video_title_lbl.setText(video_title)

    def load_transcript_cues(
        self, cues: List[SubtitleCue], initial_translations: Optional[Dict[int, str]] = None
    ) -> None:
        self._focus_cues = list(cues)
        self.focus_model.set_cues(cues, initial_translations)
        self.transcript_view.load_cues(cues, initial_translations)

    def update_transcript_translations(self, updates: Dict[int, str]) -> None:
        self.focus_model.update_translations(updates)
        self.transcript_view.update_translations(updates)

    def highlight_transcript_index(self, idx: int) -> None:
        focus_row = self.focus_model.set_active_cue_index(idx)
        if focus_row is not None and not self._focus_auto_follow_paused:
            self.focus_list.scrollTo(
                self.focus_model.index(focus_row),
                QAbstractItemView.ScrollHint.PositionAtCenter,
            )
        self.transcript_view.highlight_cue_index(idx)

    def _on_focus_user_scrolled(self) -> None:
        self._focus_auto_follow_paused = True
        self._focus_resume_timer.start()

    def _resume_focus_auto_follow(self) -> None:
        self._focus_auto_follow_paused = False

    def _on_focus_item_clicked(self, index: QModelIndex) -> None:
        row = index.row()
        if 0 <= row < len(self._focus_cues):
            self._focus_auto_follow_paused = False
            self.seek_cue_requested.emit(self._focus_cues[row].start_ms)

    def set_full_translate_running(self, running: bool, progress_text: str = "") -> None:
        self.transcript_view.set_full_translate_running(running, progress_text)

    def update_overlay_visible(self, visible: bool) -> None:
        self._overlay_visible = visible
        self.btn_toggle_overlay.setText("隐藏字幕" if visible else "显示字幕")

    def update_offset_display(self, offset_ms: int) -> None:
        sign = "+" if offset_ms > 0 else ""
        self.btn_offset_reset.setText(f"{sign}{offset_ms / 1000:.1f}s")

    def show_wireless_result(self, ok: bool, message: str) -> None:
        if ok:
            QMessageBox.information(self, "无线 ADB 连接成功", message)
        else:
            QMessageBox.warning(self, "无线 ADB 连接失败", message)

    # --- Internal handlers ---

    def _copy_current_focus(self) -> None:
        parts = [p for p in (self._current_en.strip(), self._current_zh.strip()) if p]
        if not parts:
            return
        if not self.config.show_bilingual:
            parts = [self._current_en.strip()]
        QApplication.clipboard().setText("\n".join(parts))
        self.sub_status_lbl.setText("已复制当前句字幕到剪贴板")

    def _prompt_manual_url(self) -> None:
        text, ok = QInputDialog.getText(
            self,
            "手动指定 YouTube 视频",
            "粘贴 YouTube 链接或 11 位 Video ID（留空恢复自动匹配）：",
        )
        if ok:
            self.manual_url_submitted.emit(text.strip())

    def _shift_offset(self, delta_ms: int) -> None:
        new_offset = self.config.offset_ms + delta_ms
        self.config.offset_ms = new_offset
        self.update_offset_display(new_offset)
        self.offset_changed.emit(new_offset)

    def _reset_offset(self) -> None:
        self.config.offset_ms = 0
        self.update_offset_display(0)
        self.offset_changed.emit(0)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._minimize_to_tray:
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)
