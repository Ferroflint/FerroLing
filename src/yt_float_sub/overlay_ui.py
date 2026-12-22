"""Floating, resizable, draggable translucent subtitle overlay window (PySide6)."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .config import AppConfig


RESIZE_MARGIN = 10


def format_ms(ms: int) -> str:
    total_sec = max(0, ms // 1000)
    hours, rem = divmod(total_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


class SubtitleOverlayWindow(QWidget):
    """Frameless always-on-top floating subtitle window with 8-way resize & drag."""

    manual_url_submitted = Signal(str)
    offset_changed = Signal(int)
    bilingual_toggled = Signal(bool)
    font_size_changed = Signal(int)
    opacity_changed = Signal(float)
    lock_toggled = Signal(bool)
    always_on_top_toggled = Signal(bool)
    open_panel_requested = Signal()
    hide_requested = Signal()
    quit_requested = Signal()
    refresh_requested = Signal()

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config

        self._dragging = False
        self._drag_offset = QPoint()
        self._resizing = False
        self._resize_edges = ""
        self._resize_start_pos = QPoint()
        self._resize_start_geom = QRect()
        self._hovered = False

        # Debounce config saves when resizing/dragging
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._persist_geometry)

        self._init_window_flags()
        self._init_ui()
        self.setGeometry(
            self.config.window_x,
            self.config.window_y,
            max(360, self.config.window_width),
            max(96, self.config.window_height),
        )
        self.setMinimumSize(360, 96)
        self.setMouseTracking(True)

    def _init_window_flags(self) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.config.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 10, 18, 12)
        root.setSpacing(6)

        # Top control bar (visible on hover)
        self.toolbar = QWidget(self)
        bar_layout = QHBoxLayout(self.toolbar)
        bar_layout.setContentsMargins(0, 0, 0, 0)
        bar_layout.setSpacing(6)

        self.conn_dot = QLabel("●", self.toolbar)
        self.conn_dot.setStyleSheet("color: #F59E0B; font-size: 12px;")
        bar_layout.addWidget(self.conn_dot)

        self.status_label = QLabel("等待连接安卓手机...", self.toolbar)
        self.status_label.setStyleSheet(
            "color: rgba(230, 235, 245, 225); font-size: 12px;"
        )
        bar_layout.addWidget(self.status_label, stretch=1)

        self.time_label = QLabel("⏸ 00:00", self.toolbar)
        self.time_label.setStyleSheet(
            "color: rgba(147, 197, 253, 240); font-size: 12px; font-weight: bold;"
        )
        bar_layout.addWidget(self.time_label)

        btn_style = (
            "QPushButton { background: rgba(255,255,255,24); color: #f0f4f8; "
            "border: 1px solid rgba(255,255,255,25); border-radius: 5px; "
            "padding: 2px 7px; font-size: 11px; }"
            "QPushButton:hover { background: rgba(255,255,255,50); }"
        )

        self.btn_minus = QPushButton("-0.5s", self.toolbar)
        self.btn_minus.setStyleSheet(btn_style)
        self.btn_minus.setToolTip("字幕提前 0.5 秒")
        self.btn_minus.clicked.connect(lambda: self._adjust_offset(-500))
        bar_layout.addWidget(self.btn_minus)

        self.btn_plus = QPushButton("+0.5s", self.toolbar)
        self.btn_plus.setStyleSheet(btn_style)
        self.btn_plus.setToolTip("字幕延后 0.5 秒")
        self.btn_plus.clicked.connect(lambda: self._adjust_offset(500))
        bar_layout.addWidget(self.btn_plus)

        self.btn_panel = QPushButton("控制台", self.toolbar)
        self.btn_panel.setStyleSheet(btn_style)
        self.btn_panel.setToolTip("打开主控制面板")
        self.btn_panel.clicked.connect(self.open_panel_requested.emit)
        bar_layout.addWidget(self.btn_panel)

        self.btn_lock = QPushButton("已锁" if self.config.locked else "锁定", self.toolbar)
        self.btn_lock.setStyleSheet(btn_style)
        self.btn_lock.setToolTip("锁定/解锁位置与大小")
        self.btn_lock.clicked.connect(self._toggle_lock)
        bar_layout.addWidget(self.btn_lock)

        self.btn_hide = QPushButton("×", self.toolbar)
        self.btn_hide.setStyleSheet(
            "QPushButton { background: rgba(239,68,68,120); color: white; "
            "border: none; border-radius: 5px; padding: 2px 7px; font-size: 12px; font-weight: bold; }"
            "QPushButton:hover { background: rgba(239,68,68,215); }"
        )
        self.btn_hide.setToolTip("隐藏悬浮字幕（可在控制台重新打开）")
        self.btn_hide.clicked.connect(self.hide_requested.emit)
        bar_layout.addWidget(self.btn_hide)

        root.addWidget(self.toolbar)

        # Primary subtitle label
        self.primary_label = QLabel("拖动可移动位置，拖拽四边/四角可调整大小", self)
        self.primary_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.primary_label.setWordWrap(True)
        self.primary_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        root.addWidget(self.primary_label, stretch=2)

        # Secondary (translated) subtitle label
        self.secondary_label = QLabel("Ctrl+滚轮调字号 · Alt+滚轮调透明度 · 右键打开菜单", self)
        self.secondary_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.secondary_label.setWordWrap(True)
        self.secondary_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        root.addWidget(self.secondary_label, stretch=1)

        self._apply_text_styles()
        self.secondary_label.setVisible(self.config.show_bilingual)
        self.toolbar.setVisible(True)

    def _apply_text_styles(self) -> None:
        p_font = QFont("Microsoft YaHei UI", self.config.primary_font_size)
        p_font.setBold(True)
        self.primary_label.setFont(p_font)
        self.primary_label.setStyleSheet("color: #FFFFFF; background: transparent;")

        s_font = QFont("Microsoft YaHei UI", self.config.secondary_font_size)
        self.secondary_label.setFont(s_font)
        self.secondary_label.setStyleSheet("color: #FFE082; background: transparent;")

    # --- Public update methods ---

    def set_connection_indicator(self, level: str, summary: str) -> None:
        colors = {
            "connected": "#22C55E",
            "warning": "#F59E0B",
            "error": "#EF4444",
        }
        color = colors.get(level, "#F59E0B")
        self.conn_dot.setStyleSheet(f"color: {color}; font-size: 12px;")
        self.conn_dot.setToolTip(summary)

    def set_status_text(self, text: str) -> None:
        self.status_label.setText(text)

    def set_playback_time(self, position_ms: int, is_playing: bool) -> None:
        icon = "▶" if is_playing else "⏸"
        offset_hint = ""
        if self.config.offset_ms != 0:
            sign = "+" if self.config.offset_ms > 0 else ""
            offset_hint = f" ({sign}{self.config.offset_ms / 1000:.1f}s)"
        self.time_label.setText(f"{icon} {format_ms(position_ms)}{offset_hint}")

    def set_subtitles(self, primary: str, secondary: str) -> None:
        if primary != self.primary_label.text():
            self.primary_label.setText(primary)
        if self.config.show_bilingual:
            if secondary != self.secondary_label.text():
                self.secondary_label.setText(secondary)
            self.secondary_label.setVisible(bool(secondary))
        else:
            self.secondary_label.setVisible(False)

    def apply_font_size(self, size: int) -> None:
        self.config.primary_font_size = max(12, min(48, size))
        self.config.secondary_font_size = max(10, min(40, self.config.primary_font_size - 4))
        self._apply_text_styles()
        self._save_timer.start()

    def apply_opacity(self, opacity: float) -> None:
        self.config.bg_opacity = max(0.15, min(0.98, opacity))
        self.update()
        self._save_timer.start()

    def apply_bilingual(self, enabled: bool) -> None:
        self.config.show_bilingual = enabled
        self.secondary_label.setVisible(enabled and bool(self.secondary_label.text()))
        self._save_timer.start()

    def apply_locked(self, locked: bool) -> None:
        self.config.locked = locked
        self.btn_lock.setText("已锁" if locked else "锁定")
        self.update()
        self._save_timer.start()

    def apply_always_on_top(self, enabled: bool) -> None:
        self.config.always_on_top = enabled
        was_visible = self.isVisible()
        geom = self.geometry()
        self._init_window_flags()
        self.setGeometry(geom)
        if was_visible:
            self.show()
        self._save_timer.start()

    def reset_position(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            w = min(920, max(500, int(avail.width() * 0.55)))
            h = 156
            x = avail.x() + (avail.width() - w) // 2
            y = avail.y() + avail.height() - h - 60
            self.setGeometry(x, y, w, h)
        else:
            self.setGeometry(200, 720, 920, 156)
        self._persist_geometry()

    # --- Painting (translucent rounded box + resize grip hint) ---

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect().adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 14, 14)

        alpha = int(max(0.1, min(1.0, self.config.bg_opacity)) * 255)
        painter.fillPath(path, QColor(15, 19, 26, alpha))

        border_alpha = 165 if self._hovered else 60
        pen = QPen(QColor(148, 163, 184, border_alpha), 1.2)
        painter.setPen(pen)
        painter.drawPath(path)

        if self._hovered and not self.config.locked:
            grip_pen = QPen(QColor(255, 255, 255, 165), 1.5)
            painter.setPen(grip_pen)
            w, h = self.width(), self.height()
            painter.drawLine(w - 14, h - 5, w - 5, h - 14)
            painter.drawLine(w - 9, h - 5, w - 5, h - 9)

    # --- Hover show/hide toolbar ---

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self.toolbar.setVisible(True)
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        if not self._dragging and not self._resizing:
            self.toolbar.setVisible(False)
            self.unsetCursor()
        self.update()
        super().leaveEvent(event)

    # --- 8-direction resize & drag ---

    def _hit_test_edges(self, pos: QPoint) -> str:
        if self.config.locked:
            return ""
        edges = ""
        if pos.y() <= RESIZE_MARGIN:
            edges += "T"
        elif pos.y() >= self.height() - RESIZE_MARGIN:
            edges += "B"
        if pos.x() <= RESIZE_MARGIN:
            edges += "L"
        elif pos.x() >= self.width() - RESIZE_MARGIN:
            edges += "R"
        return edges

    def _update_cursor_for_edges(self, edges: str) -> None:
        cursor_map = {
            "TL": Qt.CursorShape.SizeFDiagCursor,
            "BR": Qt.CursorShape.SizeFDiagCursor,
            "TR": Qt.CursorShape.SizeBDiagCursor,
            "BL": Qt.CursorShape.SizeBDiagCursor,
            "T": Qt.CursorShape.SizeVerCursor,
            "B": Qt.CursorShape.SizeVerCursor,
            "L": Qt.CursorShape.SizeHorCursor,
            "R": Qt.CursorShape.SizeHorCursor,
        }
        if edges in cursor_map:
            self.setCursor(QCursor(cursor_map[edges]))
        elif not self.config.locked:
            self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        else:
            self.unsetCursor()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and not self.config.locked:
            pos = event.position().toPoint()
            edges = self._hit_test_edges(pos)
            if edges:
                self._resizing = True
                self._resize_edges = edges
                self._resize_start_pos = event.globalPosition().toPoint()
                self._resize_start_geom = self.geometry()
            else:
                self._dragging = True
                self._drag_offset = (
                    event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                )
                self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        global_pos = event.globalPosition().toPoint()
        if self._resizing:
            delta = global_pos - self._resize_start_pos
            geom = QRect(self._resize_start_geom)
            min_w, min_h = self.minimumWidth(), self.minimumHeight()

            if "R" in self._resize_edges:
                geom.setWidth(max(min_w, self._resize_start_geom.width() + delta.x()))
            if "B" in self._resize_edges:
                geom.setHeight(max(min_h, self._resize_start_geom.height() + delta.y()))
            if "L" in self._resize_edges:
                new_left = self._resize_start_geom.left() + delta.x()
                if self._resize_start_geom.right() - new_left >= min_w:
                    geom.setLeft(new_left)
            if "T" in self._resize_edges:
                new_top = self._resize_start_geom.top() + delta.y()
                if self._resize_start_geom.bottom() - new_top >= min_h:
                    geom.setTop(new_top)

            self.setGeometry(geom)
            self._save_timer.start()
            event.accept()
            return

        if self._dragging:
            self.move(global_pos - self._drag_offset)
            self._save_timer.start()
            event.accept()
            return

        edges = self._hit_test_edges(event.position().toPoint())
        self._update_cursor_for_edges(edges)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self._resizing = False
            self._resize_edges = ""
            self._update_cursor_for_edges(self._hit_test_edges(event.position().toPoint()))
            self._save_timer.start()
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            step = 1 if delta > 0 else -1
            new_size = max(12, min(48, self.config.primary_font_size + step))
            self.apply_font_size(new_size)
            self.font_size_changed.emit(new_size)
            event.accept()
            return
        if mods & Qt.KeyboardModifier.AltModifier:
            step = 0.05 if delta > 0 else -0.05
            new_opacity = max(0.15, min(0.98, self.config.bg_opacity + step))
            self.apply_opacity(new_opacity)
            self.opacity_changed.emit(new_opacity)
            event.accept()
            return
        super().wheelEvent(event)

    # --- Context menu ---

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)

        act_panel = QAction("打开主控制面板", self)
        act_panel.triggered.connect(self.open_panel_requested.emit)
        menu.addAction(act_panel)

        act_url = QAction("手动输入 YouTube 链接 / ID...", self)
        act_url.triggered.connect(self._prompt_manual_url)
        menu.addAction(act_url)

        act_refresh = QAction("重新拉取当前视频字幕", self)
        act_refresh.triggered.connect(self.refresh_requested.emit)
        menu.addAction(act_refresh)

        menu.addSeparator()

        act_bilingual = QAction("显示双语字幕", self, checkable=True)
        act_bilingual.setChecked(self.config.show_bilingual)
        act_bilingual.triggered.connect(self._toggle_bilingual)
        menu.addAction(act_bilingual)

        act_top = QAction("窗口始终置顶", self, checkable=True)
        act_top.setChecked(self.config.always_on_top)
        act_top.triggered.connect(self._toggle_always_on_top)
        menu.addAction(act_top)

        act_lock = QAction("锁定位置和大小", self, checkable=True)
        act_lock.setChecked(self.config.locked)
        act_lock.triggered.connect(self._toggle_lock)
        menu.addAction(act_lock)

        menu.addSeparator()

        act_hide = QAction("隐藏悬浮字幕", self)
        act_hide.triggered.connect(self.hide_requested.emit)
        menu.addAction(act_hide)

        act_quit = QAction("退出程序", self)
        act_quit.triggered.connect(self.quit_requested.emit)
        menu.addAction(act_quit)

        menu.exec(event.globalPos())

    def _adjust_offset(self, delta_ms: int) -> None:
        self.config.offset_ms += delta_ms
        self.offset_changed.emit(self.config.offset_ms)
        self._save_timer.start()

    def _toggle_bilingual(self, checked: bool) -> None:
        self.apply_bilingual(checked)
        self.bilingual_toggled.emit(checked)

    def _toggle_lock(self) -> None:
        new_locked = not self.config.locked
        self.apply_locked(new_locked)
        self.lock_toggled.emit(new_locked)

    def _toggle_always_on_top(self, checked: bool) -> None:
        self.apply_always_on_top(checked)
        self.always_on_top_toggled.emit(checked)

    def _prompt_manual_url(self) -> None:
        text, ok = QInputDialog.getText(
            self,
            "手动指定 YouTube 视频",
            "粘贴 YouTube 链接或 11 位 Video ID（留空恢复自动匹配）：",
        )
        if ok:
            self.manual_url_submitted.emit(text.strip())

    def _persist_geometry(self) -> None:
        geom = self.geometry()
        self.config.window_x = geom.x()
        self.config.window_y = geom.y()
        self.config.window_width = geom.width()
        self.config.window_height = geom.height()
        self.config.save()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._persist_geometry()
        super().closeEvent(event)
