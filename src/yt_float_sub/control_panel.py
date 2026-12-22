"""Modern dark control panel UI with live connection status, quick actions, and settings."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .adb_monitor import DeviceStatus, PlaybackSnapshot
from .config import AppConfig
from .overlay_ui import format_ms


PRIMARY_LANG_OPTIONS = [
    ("自动识别（推荐）", "auto"),
    ("英语 (en)", "en"),
    ("日语 (ja)", "ja"),
    ("韩语 (ko)", "ko"),
    ("简体中文 (zh-Hans)", "zh-Hans"),
    ("法语 (fr)", "fr"),
    ("德语 (de)", "de"),
    ("西班牙语 (es)", "es"),
]

SECONDARY_LANG_OPTIONS = [
    ("简体中文 (zh-Hans)", "zh-Hans"),
    ("繁体中文 (zh-Hant)", "zh-Hant"),
    ("英语 (en)", "en"),
    ("日语 (ja)", "ja"),
    ("关闭副字幕", "none"),
]


APP_STYLESHEET = """
QMainWindow, QWidget#scrollContent {
    background-color: #0F131A;
    color: #E6EDF7;
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
    font-size: 13px;
}
QScrollArea {
    border: none;
    background-color: #0F131A;
}
QFrame#card {
    background-color: #171D28;
    border: 1px solid #252E3E;
    border-radius: 14px;
}
QLabel#appTitle {
    font-size: 19px;
    font-weight: 700;
    color: #FFFFFF;
}
QLabel#appSubtitle {
    font-size: 12px;
    color: #8B98B0;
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
    font-size: 14px;
    font-weight: 600;
    color: #FFFFFF;
}
QLabel#statusSummary {
    font-size: 14px;
    font-weight: 600;
    color: #F4F7FC;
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
    padding: 7px 13px;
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
    """User-friendly main dashboard for connection monitoring, playback & settings."""

    refresh_connection_requested = Signal()
    wireless_connect_requested = Signal(str)
    toggle_overlay_requested = Signal()
    reset_overlay_position_requested = Signal()
    manual_url_submitted = Signal(str)
    offset_changed = Signal(int)
    font_size_changed = Signal(int)
    opacity_changed = Signal(float)
    bilingual_toggled = Signal(bool)
    always_on_top_toggled = Signal(bool)
    lock_toggled = Signal(bool)
    settings_applied = Signal(str, str, str, str)  # primary_lang, secondary_lang, proxy, adb_path

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self._overlay_visible = True
        self._minimize_to_tray = False

        self.setWindowTitle("YT Float Sub · 安卓 YouTube 悬浮字幕")
        self.setWindowIcon(create_app_icon())
        self.resize(560, 740)
        self.setMinimumSize(480, 580)
        self.setStyleSheet(APP_STYLESHEET)

        self._build_ui()
        self.sync_from_config(config)

    def set_minimize_to_tray(self, enabled: bool) -> None:
        self._minimize_to_tray = enabled

    def _build_ui(self) -> None:
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        self.setCentralWidget(scroll)

        container = QWidget()
        container.setObjectName("scrollContent")
        scroll.setWidget(container)

        root = QVBoxLayout(container)
        root.setContentsMargins(20, 18, 20, 20)
        root.setSpacing(14)

        # --- Header ---
        header = QHBoxLayout()
        header.setSpacing(10)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = QLabel("YT Float Sub")
        title_lbl.setObjectName("appTitle")
        sub_lbl = QLabel("手机 YouTube 官方 App 实时同步悬浮字幕")
        sub_lbl.setObjectName("appSubtitle")
        title_col.addWidget(title_lbl)
        title_col.addWidget(sub_lbl)
        header.addLayout(title_col, stretch=1)

        self.conn_badge = QLabel("● 正在检测设备...")
        self.conn_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.conn_badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(header)

        # --- Card 1: Connection Status ---
        conn_card = QFrame()
        conn_card.setObjectName("card")
        conn_layout = QVBoxLayout(conn_card)
        conn_layout.setContentsMargins(16, 14, 16, 14)
        conn_layout.setSpacing(10)

        conn_head = QHBoxLayout()
        conn_title = QLabel("设备连接状态")
        conn_title.setObjectName("cardTitle")
        conn_head.addWidget(conn_title)
        conn_head.addStretch()
        self.yt_app_badge = QLabel("YouTube 未检测")
        self.yt_app_badge.setObjectName("muted")
        conn_head.addWidget(self.yt_app_badge)
        conn_layout.addLayout(conn_head)

        status_row = QHBoxLayout()
        status_row.setSpacing(10)
        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("font-size: 18px; color: #F59E0B;")
        status_row.addWidget(self.status_dot, alignment=Qt.AlignmentFlag.AlignTop)

        status_text_col = QVBoxLayout()
        status_text_col.setSpacing(3)
        self.conn_summary_lbl = QLabel("正在搜索安卓手机...")
        self.conn_summary_lbl.setObjectName("statusSummary")
        self.conn_detail_lbl = QLabel("请通过 USB 连接手机并开启「USB 调试」，或使用无线 ADB。")
        self.conn_detail_lbl.setObjectName("muted")
        self.conn_detail_lbl.setWordWrap(True)
        status_text_col.addWidget(self.conn_summary_lbl)
        status_text_col.addWidget(self.conn_detail_lbl)
        status_row.addLayout(status_text_col, stretch=1)
        conn_layout.addLayout(status_row)

        conn_actions = QHBoxLayout()
        conn_actions.setSpacing(8)
        self.btn_refresh = QPushButton("刷新检测")
        self.btn_refresh.clicked.connect(self.refresh_connection_requested.emit)
        conn_actions.addWidget(self.btn_refresh)

        self.btn_wireless = QPushButton("无线 ADB 连接")
        self.btn_wireless.setObjectName("accentBtn")
        self.btn_wireless.clicked.connect(self._prompt_wireless_connect)
        conn_actions.addWidget(self.btn_wireless)

        conn_actions.addStretch()

        self.btn_toggle_overlay = QPushButton("隐藏悬浮字幕")
        self.btn_toggle_overlay.setObjectName("primaryBtn")
        self.btn_toggle_overlay.clicked.connect(self.toggle_overlay_requested.emit)
        conn_actions.addWidget(self.btn_toggle_overlay)
        conn_layout.addLayout(conn_actions)

        root.addWidget(conn_card)

        # --- Card 2: Now Playing & Subtitle Sync ---
        play_card = QFrame()
        play_card.setObjectName("card")
        play_layout = QVBoxLayout(play_card)
        play_layout.setContentsMargins(16, 14, 16, 14)
        play_layout.setSpacing(10)

        play_head = QHBoxLayout()
        play_title = QLabel("当前播放与字幕")
        play_title.setObjectName("cardTitle")
        play_head.addWidget(play_title)
        play_head.addStretch()
        self.play_time_lbl = QLabel("⏸ 00:00")
        self.play_time_lbl.setStyleSheet(
            "color: #93C5FD; font-weight: 700; font-size: 13px;"
        )
        play_head.addWidget(self.play_time_lbl)
        play_layout.addLayout(play_head)

        self.video_title_lbl = QLabel("尚未检测到播放中的 YouTube 视频")
        self.video_title_lbl.setObjectName("videoTitle")
        self.video_title_lbl.setWordWrap(True)
        play_layout.addWidget(self.video_title_lbl)

        self.sub_status_lbl = QLabel("在手机 YouTube 官方 App 打开任意视频后将自动匹配字幕")
        self.sub_status_lbl.setObjectName("muted")
        self.sub_status_lbl.setWordWrap(True)
        play_layout.addWidget(self.sub_status_lbl)

        # Manual URL override row
        url_row = QHBoxLayout()
        url_row.setSpacing(8)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("自动匹配不准时，可粘贴 YouTube 链接或 Video ID...")
        self.url_input.returnPressed.connect(self._submit_manual_url)
        url_row.addWidget(self.url_input, stretch=1)

        btn_load_url = QPushButton("加载")
        btn_load_url.clicked.connect(self._submit_manual_url)
        url_row.addWidget(btn_load_url)

        btn_auto_url = QPushButton("恢复自动")
        btn_auto_url.clicked.connect(self._clear_manual_url)
        url_row.addWidget(btn_auto_url)
        play_layout.addLayout(url_row)

        # Offset & bilingual controls
        offset_row = QHBoxLayout()
        offset_row.setSpacing(8)
        offset_lbl = QLabel("时间微调:")
        offset_lbl.setObjectName("muted")
        offset_row.addWidget(offset_lbl)

        btn_m = QPushButton("-0.5s")
        btn_m.clicked.connect(lambda: self._shift_offset(-500))
        offset_row.addWidget(btn_m)

        self.btn_offset_reset = QPushButton("0.0s")
        self.btn_offset_reset.setToolTip("点击重置偏移为 0")
        self.btn_offset_reset.clicked.connect(self._reset_offset)
        offset_row.addWidget(self.btn_offset_reset)

        btn_p = QPushButton("+0.5s")
        btn_p.clicked.connect(lambda: self._shift_offset(500))
        offset_row.addWidget(btn_p)

        offset_row.addStretch()

        self.chk_bilingual = QCheckBox("双语字幕")
        self.chk_bilingual.toggled.connect(self.bilingual_toggled.emit)
        offset_row.addWidget(self.chk_bilingual)
        play_layout.addLayout(offset_row)

        root.addWidget(play_card)

        # --- Card 3: Floating Appearance & Settings ---
        cfg_card = QFrame()
        cfg_card.setObjectName("card")
        cfg_layout = QVBoxLayout(cfg_card)
        cfg_layout.setContentsMargins(16, 14, 16, 14)
        cfg_layout.setSpacing(12)

        cfg_title = QLabel("悬浮窗外观与设置")
        cfg_title.setObjectName("cardTitle")
        cfg_layout.addWidget(cfg_title)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        # Font size slider
        grid.addWidget(QLabel("字幕字号"), 0, 0)
        self.font_slider = QSlider(Qt.Orientation.Horizontal)
        self.font_slider.setRange(12, 46)
        self.font_slider.valueChanged.connect(self._on_font_slider)
        grid.addWidget(self.font_slider, 0, 1)
        self.font_val_lbl = QLabel("22px")
        self.font_val_lbl.setMinimumWidth(42)
        self.font_val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(self.font_val_lbl, 0, 2)

        # Opacity slider
        grid.addWidget(QLabel("背景透明度"), 1, 0)
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(15, 98)
        self.opacity_slider.valueChanged.connect(self._on_opacity_slider)
        grid.addWidget(self.opacity_slider, 1, 1)
        self.opacity_val_lbl = QLabel("72%")
        self.opacity_val_lbl.setMinimumWidth(42)
        self.opacity_val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(self.opacity_val_lbl, 1, 2)

        # Primary / Secondary languages
        grid.addWidget(QLabel("主字幕语言"), 2, 0)
        self.primary_lang_combo = QComboBox()
        for label, code in PRIMARY_LANG_OPTIONS:
            self.primary_lang_combo.addItem(label, code)
        grid.addWidget(self.primary_lang_combo, 2, 1, 1, 2)

        grid.addWidget(QLabel("副字幕语言"), 3, 0)
        self.secondary_lang_combo = QComboBox()
        for label, code in SECONDARY_LANG_OPTIONS:
            self.secondary_lang_combo.addItem(label, code)
        grid.addWidget(self.secondary_lang_combo, 3, 1, 1, 2)

        # Proxy
        grid.addWidget(QLabel("HTTP 代理"), 4, 0)
        self.proxy_input = QLineEdit()
        self.proxy_input.setPlaceholderText("例如 http://127.0.0.1:7890（留空直连或读系统代理）")
        grid.addWidget(self.proxy_input, 4, 1, 1, 2)

        # ADB Path
        grid.addWidget(QLabel("ADB 路径"), 5, 0)
        adb_row = QHBoxLayout()
        adb_row.setSpacing(6)
        self.adb_input = QLineEdit()
        self.adb_input.setPlaceholderText("默认 adb，或选择 platform-tools\\adb.exe")
        adb_row.addWidget(self.adb_input, stretch=1)
        btn_browse_adb = QPushButton("浏览...")
        btn_browse_adb.clicked.connect(self._browse_adb)
        adb_row.addWidget(btn_browse_adb)
        grid.addLayout(adb_row, 5, 1, 1, 2)

        cfg_layout.addLayout(grid)

        # Window toggles row
        toggle_row = QHBoxLayout()
        toggle_row.setSpacing(14)
        self.chk_top = QCheckBox("悬浮窗始终置顶")
        self.chk_top.toggled.connect(self.always_on_top_toggled.emit)
        toggle_row.addWidget(self.chk_top)

        self.chk_lock = QCheckBox("锁定悬浮窗位置与大小")
        self.chk_lock.toggled.connect(self.lock_toggled.emit)
        toggle_row.addWidget(self.chk_lock)
        toggle_row.addStretch()
        cfg_layout.addLayout(toggle_row)

        # Bottom action buttons
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)
        btn_reset_pos = QPushButton("重置悬浮窗位置")
        btn_reset_pos.clicked.connect(self.reset_overlay_position_requested.emit)
        bottom_row.addWidget(btn_reset_pos)
        bottom_row.addStretch()

        btn_apply = QPushButton("保存并应用设置")
        btn_apply.setObjectName("primaryBtn")
        btn_apply.clicked.connect(self._apply_settings)
        bottom_row.addWidget(btn_apply)
        cfg_layout.addLayout(bottom_row)

        root.addWidget(cfg_card)
        root.addStretch()

        # Initial badge style
        self._apply_badge_style("warning", "正在检测设备...")

    # --- Sync UI state ---

    def sync_from_config(self, config: AppConfig) -> None:
        self.config = config

        self.font_slider.blockSignals(True)
        self.font_slider.setValue(config.primary_font_size)
        self.font_val_lbl.setText(f"{config.primary_font_size}px")
        self.font_slider.blockSignals(False)

        self.opacity_slider.blockSignals(True)
        pct = int(round(config.bg_opacity * 100))
        self.opacity_slider.setValue(pct)
        self.opacity_val_lbl.setText(f"{pct}%")
        self.opacity_slider.blockSignals(False)

        self.chk_bilingual.blockSignals(True)
        self.chk_bilingual.setChecked(config.show_bilingual)
        self.chk_bilingual.blockSignals(False)

        self.chk_top.blockSignals(True)
        self.chk_top.setChecked(config.always_on_top)
        self.chk_top.blockSignals(False)

        self.chk_lock.blockSignals(True)
        self.chk_lock.setChecked(config.locked)
        self.chk_lock.blockSignals(False)

        self._select_combo_data(self.primary_lang_combo, config.primary_lang)
        self._select_combo_data(self.secondary_lang_combo, config.secondary_lang)
        self.proxy_input.setText(config.proxy)
        self.adb_input.setText(config.adb_path)
        self.update_offset_display(config.offset_ms)

    @staticmethod
    def _select_combo_data(combo: QComboBox, value: str) -> None:
        for idx in range(combo.count()):
            if str(combo.itemData(idx)).lower() == value.lower():
                combo.setCurrentIndex(idx)
                return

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
        self.status_dot.setStyleSheet(f"font-size: 18px; color: {fg};")

    def update_device_status(
        self, status: DeviceStatus, snapshot: Optional[PlaybackSnapshot]
    ) -> None:
        short_badge = (
            f"已连接 · {status.model}" if status.connected and status.model else status.summary
        )
        self._apply_badge_style(status.level, short_badge)
        self.conn_summary_lbl.setText(status.summary)
        self.conn_detail_lbl.setText(status.detail)

        if not status.connected:
            self.yt_app_badge.setText("YouTube 未连接")
            self.yt_app_badge.setStyleSheet("color: #8B98B0; font-size: 12px;")
            return

        if snapshot is None:
            self.yt_app_badge.setText("等待手机打开 YouTube")
            self.yt_app_badge.setStyleSheet("color: #F59E0B; font-size: 12px; font-weight: 600;")
        elif snapshot.is_playing:
            self.yt_app_badge.setText(f"YouTube 播放中 ({snapshot.speed:.2g}x)")
            self.yt_app_badge.setStyleSheet("color: #22C55E; font-size: 12px; font-weight: 600;")
        else:
            self.yt_app_badge.setText("YouTube 已暂停")
            self.yt_app_badge.setStyleSheet("color: #93C5FD; font-size: 12px; font-weight: 600;")

        if snapshot and snapshot.title:
            artist_suffix = f"  ·  {snapshot.artist}" if snapshot.artist else ""
            self.video_title_lbl.setText(f"{snapshot.title}{artist_suffix}")

    def update_playback_time(self, position_ms: int, is_playing: bool) -> None:
        icon = "▶" if is_playing else "⏸"
        self.play_time_lbl.setText(f"{icon} {format_ms(position_ms)}")

    def update_subtitle_status(self, message: str, video_title: str = "") -> None:
        self.sub_status_lbl.setText(message)
        if video_title:
            self.video_title_lbl.setText(video_title)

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

    # --- Internal UI handlers ---

    def _prompt_wireless_connect(self) -> None:
        address, ok = QInputDialog.getText(
            self,
            "无线 ADB 连接",
            "输入手机局域网 IP（例如 192.168.1.100 或 192.168.1.100:5555）：\n"
            "提示：首次使用无线调试，请先在手机「开发者选项 → 无线调试」中开启，\n"
            "或先插 USB 运行一次 adb tcpip 5555。",
        )
        if ok and address.strip():
            self.wireless_connect_requested.emit(address.strip())

    def _submit_manual_url(self) -> None:
        text = self.url_input.text().strip()
        if text:
            self.manual_url_submitted.emit(text)

    def _clear_manual_url(self) -> None:
        self.url_input.clear()
        self.manual_url_submitted.emit("")

    def _shift_offset(self, delta_ms: int) -> None:
        new_offset = self.config.offset_ms + delta_ms
        self.config.offset_ms = new_offset
        self.update_offset_display(new_offset)
        self.offset_changed.emit(new_offset)

    def _reset_offset(self) -> None:
        self.config.offset_ms = 0
        self.update_offset_display(0)
        self.offset_changed.emit(0)

    def _on_font_slider(self, value: int) -> None:
        self.font_val_lbl.setText(f"{value}px")
        self.font_size_changed.emit(value)

    def _on_opacity_slider(self, value: int) -> None:
        self.opacity_val_lbl.setText(f"{value}%")
        self.opacity_changed.emit(value / 100.0)

    def _browse_adb(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择 adb 可执行文件",
            "",
            "ADB 可执行文件 (adb.exe adb);;所有文件 (*)",
        )
        if path:
            self.adb_input.setText(path)

    def _apply_settings(self) -> None:
        p_lang = str(self.primary_lang_combo.currentData())
        s_lang = str(self.secondary_lang_combo.currentData())
        proxy = self.proxy_input.text().strip()
        adb_path = self.adb_input.text().strip() or "adb"
        self.settings_applied.emit(p_lang, s_lang, proxy, adb_path)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._minimize_to_tray:
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)
