"""Modern dual-pane dark control panel with live connection status, settings, and full bilingual transcript."""

from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QRect,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from .adb_monitor import DeviceStatus, PlaybackSnapshot
from .config import AppConfig
from .overlay_ui import format_ms
from .sync_engine import SubtitleCue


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
QMainWindow, QWidget#scrollContent, QWidget#rootWidget {
    background-color: #0F131A;
    color: #E6EDF7;
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
    font-size: 13px;
}
QScrollArea {
    border: none;
    background-color: #0F131A;
}
QSplitter::handle {
    background-color: #1E2635;
    width: 2px;
}
QFrame#card {
    background-color: #171D28;
    border: 1px solid #252E3E;
    border-radius: 14px;
}
QListView#transcriptView {
    background-color: #121721;
    border: 1px solid #232C3D;
    border-radius: 10px;
    outline: none;
    padding: 4px;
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


# --- High-performance full-transcript model & delegate ---

ROLE_TIME = Qt.ItemDataRole.UserRole + 1
ROLE_PRIMARY = Qt.ItemDataRole.UserRole + 2
ROLE_SECONDARY = Qt.ItemDataRole.UserRole + 3
ROLE_ACTIVE = Qt.ItemDataRole.UserRole + 4


class TranscriptListModel(QAbstractListModel):
    """Stores full video cues and per-index translations for smooth 3000+ item rendering."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._cues: List[SubtitleCue] = []
        self._translations: Dict[int, str] = {}
        self._active_index: int = -1

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._cues)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._cues)):
            return None
        row = index.row()
        cue = self._cues[row]
        if role == ROLE_TIME:
            return format_ms(cue.start_ms)
        if role == ROLE_PRIMARY:
            return cue.text
        if role == ROLE_SECONDARY:
            return self._translations.get(row, "")
        if role == ROLE_ACTIVE:
            return row == self._active_index
        if role == Qt.ItemDataRole.DisplayRole:
            tr = self._translations.get(row, "")
            return f"{cue.text}\n{tr}" if tr else cue.text
        return None

    def set_cues(
        self, cues: List[SubtitleCue], initial_translations: Optional[Dict[int, str]] = None
    ) -> None:
        self.beginResetModel()
        self._cues = list(cues)
        self._translations = dict(initial_translations or {})
        self._active_index = -1
        self.endResetModel()

    def update_translations(self, updates: Dict[int, str]) -> None:
        if not updates:
            return
        min_r = len(self._cues)
        max_r = -1
        for idx, text in updates.items():
            if 0 <= idx < len(self._cues):
                self._translations[idx] = text
                if idx < min_r:
                    min_r = idx
                if idx > max_r:
                    max_r = idx
        if max_r >= min_r:
            self.dataChanged.emit(self.index(min_r), self.index(max_r))

    def set_active_index(self, new_index: int) -> bool:
        if new_index == self._active_index:
            return False
        old = self._active_index
        self._active_index = new_index
        if 0 <= old < len(self._cues):
            self.dataChanged.emit(self.index(old), self.index(old))
        if 0 <= new_index < len(self._cues):
            self.dataChanged.emit(self.index(new_index), self.index(new_index))
        return True

    def translated_count(self) -> int:
        return sum(1 for v in self._translations.values() if v.strip())

    def export_full_text(self) -> str:
        blocks: List[str] = []
        for idx, cue in enumerate(self._cues):
            ts = format_ms(cue.start_ms)
            tr = self._translations.get(idx, "").strip()
            if tr:
                blocks.append(f"[{ts}]\n{cue.text}\n{tr}")
            else:
                blocks.append(f"[{ts}]\n{cue.text}")
        return "\n\n".join(blocks)


class TranscriptItemDelegate(QStyledItemDelegate):
    """Renders each cue cleanly: timestamp + English paragraph + Chinese paragraph."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.time_font = QFont("Consolas", 10)
        self.time_font.setBold(True)
        self.en_font = QFont("Microsoft YaHei UI", 12)
        self.zh_font = QFont("Microsoft YaHei UI", 11)

    def _text_rect_height(self, font: QFont, text: str, width: int) -> int:
        if not text:
            return 0
        fm = QFontMetrics(font)
        rect = fm.boundingRect(
            0, 0, max(120, width), 1000, Qt.TextFlag.TextWordWrap, text
        )
        return rect.height()

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        avail_w = max(240, option.rect.width() - 92)
        en_text = index.data(ROLE_PRIMARY) or ""
        zh_text = index.data(ROLE_SECONDARY) or ""

        en_h = self._text_rect_height(self.en_font, en_text, avail_w)
        zh_h = self._text_rect_height(self.zh_font, zh_text, avail_w)
        total_h = 18 + en_h + (6 + zh_h if zh_h else 0) + 10
        return QSize(option.rect.width(), max(52, total_h))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = option.rect.adjusted(4, 3, -4, -3)
        is_active = bool(index.data(ROLE_ACTIVE))
        is_selected = bool(option.state & QStyleOptionViewItem.StateFlag.State_Selected)

        path = QPainterPath()
        path.addRoundedRect(rect, 10, 10)

        if is_active:
            painter.fillPath(path, QColor(37, 99, 235, 58))
            painter.setPen(QPen(QColor(59, 130, 246, 180), 1.2))
            painter.drawPath(path)
            # Left accent bar
            bar = QRect(rect.left() + 2, rect.top() + 8, 4, rect.height() - 16)
            painter.fillRect(bar, QColor("#3B82F6"))
        elif is_selected:
            painter.fillPath(path, QColor(30, 41, 59, 170))
        else:
            painter.fillPath(path, QColor(23, 29, 40, 190))

        ts = index.data(ROLE_TIME) or ""
        en_text = index.data(ROLE_PRIMARY) or ""
        zh_text = index.data(ROLE_SECONDARY) or ""

        # Timestamp column
        painter.setFont(self.time_font)
        painter.setPen(QColor("#93C5FD") if is_active else QColor("#64748B"))
        ts_rect = QRect(rect.left() + 14, rect.top() + 10, 56, 22)
        painter.drawText(ts_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, ts)

        # Text column
        text_left = rect.left() + 74
        text_w = max(120, rect.right() - text_left - 12)
        y = rect.top() + 9

        painter.setFont(self.en_font)
        painter.setPen(QColor("#FFFFFF") if is_active else QColor("#E2E8F0"))
        en_h = self._text_rect_height(self.en_font, en_text, text_w)
        painter.drawText(
            QRect(text_left, y, text_w, en_h + 4),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
            en_text,
        )
        y += en_h + 6

        if zh_text:
            painter.setFont(self.zh_font)
            painter.setPen(QColor("#FFE082") if is_active else QColor("#CBD5E1"))
            zh_h = self._text_rect_height(self.zh_font, zh_text, text_w)
            painter.drawText(
                QRect(text_left, y, text_w, zh_h + 4),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                zh_text,
            )

        painter.restore()


class ControlPanelWindow(QMainWindow):
    """Dual-pane dashboard: left control & settings, right full bilingual transcript."""

    refresh_connection_requested = Signal()
    wireless_connect_requested = Signal(str)
    toggle_overlay_requested = Signal()
    reset_overlay_position_requested = Signal()
    manual_url_submitted = Signal(str)
    offset_changed = Signal(int)
    font_size_changed = Signal(int)
    text_opacity_changed = Signal(float)
    bilingual_toggled = Signal(bool)
    always_on_top_toggled = Signal(bool)
    lock_toggled = Signal(bool)
    settings_applied = Signal(str, str, str, str)
    translate_full_requested = Signal()

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self._overlay_visible = True
        self._minimize_to_tray = False

        self.setWindowTitle("YT Float Sub · 安卓 YouTube 悬浮字幕")
        self.setWindowIcon(create_app_icon())
        self.resize(1120, 760)
        self.setMinimumSize(860, 600)
        self.setStyleSheet(APP_STYLESHEET)

        self.transcript_model = TranscriptListModel(self)
        self._build_ui()
        self.sync_from_config(config)

    def set_minimize_to_tray(self, enabled: bool) -> None:
        self._minimize_to_tray = enabled

    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("rootWidget")
        self.setCentralWidget(central)

        outer = QVBoxLayout(central)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(12)

        # --- Top Header ---
        header = QHBoxLayout()
        header.setSpacing(10)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_lbl = QLabel("YT Float Sub")
        title_lbl.setObjectName("appTitle")
        sub_lbl = QLabel("手机 YouTube 官方 App 实时同步悬浮字幕 · 左键拖动 · 滚轮调字号 · 点词复制 · 右键隐藏")
        sub_lbl.setObjectName("appSubtitle")
        title_col.addWidget(title_lbl)
        title_col.addWidget(sub_lbl)
        header.addLayout(title_col, stretch=1)

        self.conn_badge = QLabel("● 正在检测设备...")
        self.conn_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.conn_badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        outer.addLayout(header)

        # --- Dual-Pane Splitter ---
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        outer.addWidget(splitter, stretch=1)

        # Left pane (scrollable controls)
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setMinimumWidth(410)
        left_scroll.setMaximumWidth(500)

        left_container = QWidget()
        left_container.setObjectName("scrollContent")
        left_scroll.setWidget(left_container)

        left_col = QVBoxLayout(left_container)
        left_col.setContentsMargins(0, 0, 10, 0)
        left_col.setSpacing(12)

        left_col.addWidget(self._build_connection_card())
        left_col.addWidget(self._build_playback_card())
        left_col.addWidget(self._build_settings_card())
        left_col.addStretch()

        splitter.addWidget(left_scroll)

        # Right pane (full bilingual transcript)
        right_card = self._build_transcript_card()
        splitter.addWidget(right_card)
        splitter.setSizes([440, 650])

        self._apply_badge_style("warning", "正在检测设备...")

    def _build_connection_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(15, 13, 15, 13)
        layout.setSpacing(9)

        head = QHBoxLayout()
        t = QLabel("设备连接状态")
        t.setObjectName("cardTitle")
        head.addWidget(t)
        head.addStretch()
        self.yt_app_badge = QLabel("YouTube 未检测")
        self.yt_app_badge.setObjectName("muted")
        head.addWidget(self.yt_app_badge)
        layout.addLayout(head)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("font-size: 18px; color: #F59E0B;")
        row.addWidget(self.status_dot, alignment=Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(2)
        self.conn_summary_lbl = QLabel("正在搜索安卓手机...")
        self.conn_summary_lbl.setObjectName("statusSummary")
        self.conn_detail_lbl = QLabel("请通过 USB 连接手机并开启「USB 调试」，或使用无线 ADB。")
        self.conn_detail_lbl.setObjectName("muted")
        self.conn_detail_lbl.setWordWrap(True)
        col.addWidget(self.conn_summary_lbl)
        col.addWidget(self.conn_detail_lbl)
        row.addLayout(col, stretch=1)
        layout.addLayout(row)

        actions = QHBoxLayout()
        actions.setSpacing(7)
        btn_refresh = QPushButton("刷新检测")
        btn_refresh.clicked.connect(self.refresh_connection_requested.emit)
        actions.addWidget(btn_refresh)

        btn_wireless = QPushButton("无线 ADB")
        btn_wireless.setObjectName("accentBtn")
        btn_wireless.clicked.connect(self._prompt_wireless_connect)
        actions.addWidget(btn_wireless)

        actions.addStretch()

        self.btn_toggle_overlay = QPushButton("隐藏悬浮字幕")
        self.btn_toggle_overlay.setObjectName("primaryBtn")
        self.btn_toggle_overlay.clicked.connect(self.toggle_overlay_requested.emit)
        actions.addWidget(self.btn_toggle_overlay)
        layout.addLayout(actions)
        return card

    def _build_playback_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(15, 13, 15, 13)
        layout.setSpacing(9)

        head = QHBoxLayout()
        t = QLabel("当前播放与微调")
        t.setObjectName("cardTitle")
        head.addWidget(t)
        head.addStretch()
        self.play_time_lbl = QLabel("⏸ 00:00")
        self.play_time_lbl.setStyleSheet("color: #93C5FD; font-weight: 700; font-size: 13px;")
        head.addWidget(self.play_time_lbl)
        layout.addLayout(head)

        self.video_title_lbl = QLabel("尚未检测到播放中的 YouTube 视频")
        self.video_title_lbl.setObjectName("videoTitle")
        self.video_title_lbl.setWordWrap(True)
        layout.addWidget(self.video_title_lbl)

        self.sub_status_lbl = QLabel("在手机 YouTube 官方 App 打开任意视频后自动匹配")
        self.sub_status_lbl.setObjectName("muted")
        self.sub_status_lbl.setWordWrap(True)
        layout.addWidget(self.sub_status_lbl)

        url_row = QHBoxLayout()
        url_row.setSpacing(6)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("粘贴 YouTube 链接或 Video ID 手动加载...")
        self.url_input.returnPressed.connect(self._submit_manual_url)
        url_row.addWidget(self.url_input, stretch=1)

        btn_load = QPushButton("加载")
        btn_load.clicked.connect(self._submit_manual_url)
        url_row.addWidget(btn_load)

        btn_auto = QPushButton("自动")
        btn_auto.setToolTip("恢复自动匹配手机当前视频")
        btn_auto.clicked.connect(self._clear_manual_url)
        url_row.addWidget(btn_auto)
        layout.addLayout(url_row)

        offset_row = QHBoxLayout()
        offset_row.setSpacing(6)
        lbl = QLabel("时间微调:")
        lbl.setObjectName("muted")
        offset_row.addWidget(lbl)

        btn_m = QPushButton("-0.5s")
        btn_m.clicked.connect(lambda: self._shift_offset(-500))
        offset_row.addWidget(btn_m)

        self.btn_offset_reset = QPushButton("0.0s")
        self.btn_offset_reset.clicked.connect(self._reset_offset)
        offset_row.addWidget(self.btn_offset_reset)

        btn_p = QPushButton("+0.5s")
        btn_p.clicked.connect(lambda: self._shift_offset(500))
        offset_row.addWidget(btn_p)

        offset_row.addStretch()

        self.chk_bilingual = QCheckBox("双语字幕")
        self.chk_bilingual.toggled.connect(self.bilingual_toggled.emit)
        offset_row.addWidget(self.chk_bilingual)
        layout.addLayout(offset_row)
        return card

    def _build_settings_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(15, 13, 15, 13)
        layout.setSpacing(10)

        t = QLabel("悬浮字幕外观与设置")
        t.setObjectName("cardTitle")
        layout.addWidget(t)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(9)

        # Font size
        grid.addWidget(QLabel("文字大小"), 0, 0)
        self.font_slider = QSlider(Qt.Orientation.Horizontal)
        self.font_slider.setRange(14, 56)
        self.font_slider.valueChanged.connect(self._on_font_slider)
        grid.addWidget(self.font_slider, 0, 1)
        self.font_val_lbl = QLabel("24px")
        self.font_val_lbl.setMinimumWidth(40)
        self.font_val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(self.font_val_lbl, 0, 2)

        # Text opacity
        grid.addWidget(QLabel("文字透明度"), 1, 0)
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(20, 100)
        self.opacity_slider.valueChanged.connect(self._on_opacity_slider)
        grid.addWidget(self.opacity_slider, 1, 1)
        self.opacity_val_lbl = QLabel("95%")
        self.opacity_val_lbl.setMinimumWidth(40)
        self.opacity_val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(self.opacity_val_lbl, 1, 2)

        # Languages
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
        self.proxy_input.setPlaceholderText("留空直连，或填 http://127.0.0.1:7890")
        grid.addWidget(self.proxy_input, 4, 1, 1, 2)

        # ADB Path
        grid.addWidget(QLabel("ADB 路径"), 5, 0)
        adb_row = QHBoxLayout()
        adb_row.setSpacing(6)
        self.adb_input = QLineEdit()
        adb_row.addWidget(self.adb_input, stretch=1)
        btn_browse = QPushButton("浏览...")
        btn_browse.clicked.connect(self._browse_adb)
        adb_row.addWidget(btn_browse)
        grid.addLayout(adb_row, 5, 1, 1, 2)

        layout.addLayout(grid)

        toggles = QHBoxLayout()
        self.chk_top = QCheckBox("悬浮窗置顶")
        self.chk_top.toggled.connect(self.always_on_top_toggled.emit)
        toggles.addWidget(self.chk_top)

        self.chk_lock = QCheckBox("锁定位置")
        self.chk_lock.toggled.connect(self.lock_toggled.emit)
        toggles.addWidget(self.chk_lock)
        toggles.addStretch()
        layout.addLayout(toggles)

        bottom = QHBoxLayout()
        btn_reset = QPushButton("重置悬浮窗位置")
        btn_reset.clicked.connect(self.reset_overlay_position_requested.emit)
        bottom.addWidget(btn_reset)
        bottom.addStretch()

        btn_apply = QPushButton("保存并应用")
        btn_apply.setObjectName("primaryBtn")
        btn_apply.clicked.connect(self._apply_settings)
        bottom.addWidget(btn_apply)
        layout.addLayout(bottom)
        return card

    def _build_transcript_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        t = QLabel("全文字幕（中英对照）")
        t.setObjectName("cardTitle")
        head.addWidget(t)

        self.transcript_stats_lbl = QLabel("等待加载字幕...")
        self.transcript_stats_lbl.setObjectName("muted")
        head.addWidget(self.transcript_stats_lbl)
        head.addStretch()

        self.chk_auto_scroll = QCheckBox("自动跟随")
        self.chk_auto_scroll.setChecked(True)
        head.addWidget(self.chk_auto_scroll)

        self.btn_translate_full = QPushButton("加载全文翻译")
        self.btn_translate_full.setObjectName("primaryBtn")
        self.btn_translate_full.clicked.connect(self.translate_full_requested.emit)
        head.addWidget(self.btn_translate_full)

        btn_copy_all = QPushButton("复制全文")
        btn_copy_all.clicked.connect(self._copy_full_transcript)
        head.addWidget(btn_copy_all)
        layout.addLayout(head)

        self.transcript_hint_lbl = QLabel("提示：点击任意一行即可一键复制该段中英字幕")
        self.transcript_hint_lbl.setObjectName("muted")
        layout.addWidget(self.transcript_hint_lbl)

        self.transcript_view = QListView()
        self.transcript_view.setObjectName("transcriptView")
        self.transcript_view.setModel(self.transcript_model)
        self.transcript_view.setItemDelegate(TranscriptItemDelegate(self.transcript_view))
        self.transcript_view.setResizeMode(QListView.ResizeMode.Adjust)
        self.transcript_view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.transcript_view.setSpacing(2)
        self.transcript_view.clicked.connect(self._on_transcript_item_clicked)
        layout.addWidget(self.transcript_view, stretch=1)
        return card

    # --- Public update methods ---

    def sync_from_config(self, config: AppConfig) -> None:
        self.config = config

        self.font_slider.blockSignals(True)
        self.font_slider.setValue(config.primary_font_size)
        self.font_val_lbl.setText(f"{config.primary_font_size}px")
        self.font_slider.blockSignals(False)

        self.opacity_slider.blockSignals(True)
        pct = int(round(config.text_opacity * 100))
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

    def load_transcript_cues(
        self, cues: List[SubtitleCue], initial_translations: Optional[Dict[int, str]] = None
    ) -> None:
        self.transcript_model.set_cues(cues, initial_translations)
        self._refresh_transcript_stats()

    def update_transcript_translations(self, updates: Dict[int, str]) -> None:
        self.transcript_model.update_translations(updates)
        self._refresh_transcript_stats()

    def set_full_translate_running(self, running: bool, progress_text: str = "") -> None:
        if running:
            self.btn_translate_full.setText(progress_text or "停止翻译")
        else:
            self.btn_translate_full.setText("加载全文翻译")

    def highlight_transcript_index(self, idx: int) -> None:
        changed = self.transcript_model.set_active_index(idx)
        if changed and idx >= 0 and self.chk_auto_scroll.isChecked():
            model_idx = self.transcript_model.index(idx)
            self.transcript_view.scrollTo(
                model_idx, QAbstractItemView.ScrollHint.PositionAtCenter
            )

    def _refresh_transcript_stats(self) -> None:
        total = self.transcript_model.rowCount()
        done = self.transcript_model.translated_count()
        if total == 0:
            self.transcript_stats_lbl.setText("暂无字幕")
        else:
            self.transcript_stats_lbl.setText(f"共 {total} 句 · 已译 {done} 句")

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

    def _on_transcript_item_clicked(self, index: QModelIndex) -> None:
        en = index.data(ROLE_PRIMARY) or ""
        zh = index.data(ROLE_SECONDARY) or ""
        text = f"{en}\n{zh}" if zh else en
        if text.strip():
            QApplication.clipboard().setText(text)
            ts = index.data(ROLE_TIME) or ""
            self.transcript_hint_lbl.setText(f"已复制 [{ts}] 字幕到剪贴板")

    def _copy_full_transcript(self) -> None:
        full = self.transcript_model.export_full_text()
        if not full:
            return
        QApplication.clipboard().setText(full)
        self.transcript_hint_lbl.setText(
            f"已复制全部 {self.transcript_model.rowCount()} 句字幕到剪贴板"
        )

    def _prompt_wireless_connect(self) -> None:
        address, ok = QInputDialog.getText(
            self,
            "无线 ADB 连接",
            "输入手机局域网 IP（例如 192.168.1.100 或 192.168.1.100:5555）：",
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
        self.text_opacity_changed.emit(value / 100.0)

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
