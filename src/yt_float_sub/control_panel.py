"""Modern 3-view main window: Focus Subtitle Home, Full Transcript, and Dedicated Settings."""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .adb_monitor import DeviceStatus, PlaybackSnapshot
from .config import AppConfig
from .overlay_ui import format_ms
from .settings_view import SettingsView
from .sync_engine import SubtitleCue
from .transcript_view import TranscriptView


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


class ControlPanelWindow(QMainWindow):
    """Three-view desktop window: Focus Subtitle Home / Full Transcript / Settings."""

    refresh_connection_requested = Signal()
    toggle_overlay_requested = Signal()
    toggle_phone_play_pause_requested = Signal()
    manual_url_submitted = Signal(str)
    offset_changed = Signal(int)

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self._overlay_visible = True
        self._minimize_to_tray = False
        self._is_phone_playing = False
        self._current_en = ""
        self._current_zh = ""

        self.setWindowTitle("YT Float Sub · 安卓 YouTube 悬浮字幕")
        self.setWindowIcon(create_app_icon())
        self.resize(1020, 680)
        self.setMinimumSize(780, 540)
        self.setStyleSheet(APP_STYLESHEET)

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
        topbar.setFixedHeight(56)
        top_layout = QHBoxLayout(topbar)
        top_layout.setContentsMargins(18, 0, 18, 0)
        top_layout.setSpacing(10)

        self.conn_badge = QLabel("● 正在检测设备...")
        top_layout.addWidget(self.conn_badge)

        self.yt_app_badge = QLabel("YouTube 未检测")
        self.yt_app_badge.setObjectName("muted")
        top_layout.addWidget(self.yt_app_badge)

        top_layout.addStretch()

        btn_refresh = QPushButton("刷新连接")
        btn_refresh.clicked.connect(self.refresh_connection_requested.emit)
        top_layout.addWidget(btn_refresh)

        self.btn_toggle_overlay = QPushButton("隐藏悬浮字幕")
        self.btn_toggle_overlay.setObjectName("primaryBtn")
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

        # Focused Subtitle Display Card
        focus_card = QFrame()
        focus_card.setObjectName("focusCard")
        fc_layout = QVBoxLayout(focus_card)
        fc_layout.setContentsMargins(32, 24, 32, 24)
        fc_layout.setSpacing(16)

        # Top micro row inside focus card
        meta_row = QHBoxLayout()
        self.sub_status_lbl = QLabel("在手机 YouTube 官方 App 打开任意视频后将自动同步")
        self.sub_status_lbl.setObjectName("muted")
        meta_row.addWidget(self.sub_status_lbl, stretch=1)

        self.btn_copy_current = QPushButton("复制当前句")
        self.btn_copy_current.setStyleSheet("padding: 4px 10px; font-size: 11px;")
        self.btn_copy_current.clicked.connect(self._copy_current_focus)
        meta_row.addWidget(self.btn_copy_current)
        fc_layout.addLayout(meta_row)

        fc_layout.addStretch(1)

        # Previous cue (dimmed context)
        self.prev_lbl = QLabel("")
        self.prev_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.prev_lbl.setWordWrap(True)
        self.prev_lbl.setStyleSheet("color: rgba(148, 163, 184, 130); font-size: 14px;")
        fc_layout.addWidget(self.prev_lbl)

        # Current primary subtitle (selectable, large, centered)
        self.cur_primary_lbl = QLabel("等待手机播放 YouTube 视频...")
        self.cur_primary_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cur_primary_lbl.setWordWrap(True)
        self.cur_primary_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        fc_layout.addWidget(self.cur_primary_lbl)

        # Current secondary subtitle (translated, selectable)
        self.cur_secondary_lbl = QLabel("")
        self.cur_secondary_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cur_secondary_lbl.setWordWrap(True)
        self.cur_secondary_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        fc_layout.addWidget(self.cur_secondary_lbl)

        # Next cue (dimmed context)
        self.next_lbl = QLabel("")
        self.next_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.next_lbl.setWordWrap(True)
        self.next_lbl.setStyleSheet("color: rgba(148, 163, 184, 130); font-size: 14px;")
        fc_layout.addWidget(self.next_lbl)

        fc_layout.addStretch(1)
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

    def sync_from_config(self, config: AppConfig) -> None:
        self.config = config
        self.settings_view.sync_from_config(config)
        self.update_offset_display(config.offset_ms)
        self.apply_focus_styles()

    def apply_focus_styles(self) -> None:
        fam = self.config.font_family or "Microsoft YaHei UI"
        p_size = max(20, min(36, self.config.primary_font_size + 2))
        s_size = max(16, min(28, self.config.secondary_font_size + 1))

        p_font = QFont(fam, p_size)
        p_font.setBold(True)
        self.cur_primary_lbl.setFont(p_font)
        self.cur_primary_lbl.setStyleSheet(
            f"color: {self.config.primary_color or '#FFFFFF'};"
        )

        s_font = QFont(fam, s_size)
        self.cur_secondary_lbl.setFont(s_font)
        self.cur_secondary_lbl.setStyleSheet(
            f"color: {self.config.secondary_color or '#FFE082'}; "
            f"margin-top: {max(0, self.config.bilingual_gap)}px;"
        )
        self.cur_secondary_lbl.setVisible(self.config.show_bilingual)

    def _apply_badge_style(self, level: str, text: str) -> None:
        palette = {
            "connected": ("#22C55E", "rgba(34, 197, 94, 0.16)", "rgba(34, 197, 94, 0.45)"),
            "warning": ("#F59E0B", "rgba(245, 158, 11, 0.16)", "rgba(245, 158, 11, 0.45)"),
            "error": ("#EF4444", "rgba(239, 68, 68, 0.16)", "rgba(239, 68, 68, 0.45)"),
        }
        fg, bg, border = palette.get(level, palette["warning"])
        self.conn_badge.setText(f"● {text}")
        self.conn_badge.setStyleSheet(
            f"color: {fg}; background-color: {bg}; border: 1px solid {border}; "
            f"border-radius: 13px; padding: 5px 12px; font-weight: 700; font-size: 12px;"
        )

    def update_device_status(
        self, status: DeviceStatus, snapshot: Optional[PlaybackSnapshot]
    ) -> None:
        short_badge = (
            f"已连接 · {status.model}" if status.connected and status.model else status.summary
        )
        self._apply_badge_style(status.level, short_badge)
        self.conn_detail_lbl.setText(status.detail or status.summary)

        if not status.connected:
            self._is_phone_playing = False
            self.yt_app_badge.setText("未连接手机")
            self.yt_app_badge.setStyleSheet("color: #8B98B0; font-size: 12px;")
            return

        if snapshot is None:
            self._is_phone_playing = False
            self.yt_app_badge.setText("等待播放 YouTube / 网易云 / Spotify")
            self.yt_app_badge.setStyleSheet("color: #F59E0B; font-size: 12px; font-weight: 600;")
        elif snapshot.is_playing:
            self._is_phone_playing = True
            self.yt_app_badge.setText(
                f"{snapshot.source_display_name} 播放中 ({snapshot.speed:.2g}x)"
            )
            self.yt_app_badge.setStyleSheet("color: #22C55E; font-size: 12px; font-weight: 600;")
            self.btn_phone_play_pause.setText("暂停手机")
        else:
            self._is_phone_playing = False
            self.yt_app_badge.setText(f"{snapshot.source_display_name} 已暂停")
            self.yt_app_badge.setStyleSheet("color: #93C5FD; font-size: 12px; font-weight: 600;")
            self.btn_phone_play_pause.setText("继续播放")

        if snapshot and snapshot.title:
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
        if prev_text != self.prev_lbl.text():
            self.prev_lbl.setText(prev_text)
        if cur_primary != self.cur_primary_lbl.text():
            self.cur_primary_lbl.setText(cur_primary or "...")
        if self.config.show_bilingual:
            if cur_secondary != self.cur_secondary_lbl.text():
                self.cur_secondary_lbl.setText(cur_secondary)
            self.cur_secondary_lbl.setVisible(bool(cur_secondary))
        else:
            self.cur_secondary_lbl.setVisible(False)
        if next_text != self.next_lbl.text():
            self.next_lbl.setText(next_text)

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
        self.transcript_view.load_cues(cues, initial_translations)

    def update_transcript_translations(self, updates: Dict[int, str]) -> None:
        self.transcript_view.update_translations(updates)

    def highlight_transcript_index(self, idx: int) -> None:
        self.transcript_view.highlight_cue_index(idx)

    def set_full_translate_running(self, running: bool, progress_text: str = "") -> None:
        self.transcript_view.set_full_translate_running(running, progress_text)

    def update_overlay_visible(self, visible: bool) -> None:
        self._overlay_visible = visible
        self.btn_toggle_overlay.setText("隐藏悬浮字幕" if visible else "显示悬浮字幕")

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
