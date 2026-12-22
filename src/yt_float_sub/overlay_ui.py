"""Pure-text floating subtitle overlay with drag, wheel-resize, word-copy, custom colors/spacing, and right-click hide+pause."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from .config import AppConfig


def format_ms(ms: int) -> str:
    total_sec = max(0, ms // 1000)
    hours, rem = divmod(total_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def _clean_word_for_copy(token: str) -> str:
    return re.sub(r"^[^\w']+|[^\w']+$", "", token)


@dataclass
class _WordBox:
    rect: QRect
    display_text: str
    copy_text: str


class SubtitleOverlayWindow(QWidget):
    """Minimal pure-text floating subtitle window.

    Interactions:
    - Left-drag anywhere: move window (Qt native startSystemMove for WSLg/Wayland/Windows)
    - Mouse wheel: resize subtitle font size directly
    - Left-click a word: copy that word to clipboard
    - Double-click or click '复制整句': copy full subtitle (primary + secondary)
    - Right-click anywhere on overlay: hide overlay (and optionally pause phone YouTube)
    """

    font_size_changed = Signal(int)
    hide_and_pause_requested = Signal()

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config

        self._primary_text = "左键按住拖动 · 滚轮调大小 · 点词复制 · 右键隐藏并暂停"
        self._secondary_text = "等待手机播放 YouTube 视频..."
        self._word_boxes: List[_WordBox] = []
        self._hovered_word_idx: int = -1
        self._hovered: bool = False

        # Drag vs click state
        self._press_pos: Optional[QPoint] = None
        self._press_global: Optional[QPoint] = None
        self._drag_offset = QPoint()
        self._did_drag = False
        self._right_click_guard = False

        # Toast feedback ("已复制: xxx")
        self._toast_text = ""
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.setInterval(1500)
        self._toast_timer.timeout.connect(self._clear_toast)

        # Debounce geometry/config save
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self._persist_geometry)

        self._init_window_flags()
        self.setGeometry(
            self.config.window_x,
            self.config.window_y,
            max(480, self.config.window_width),
            max(110, self.config.window_height),
        )
        self.setMinimumSize(420, 90)
        self.setMouseTracking(True)

        # Subtle hover-only "复制整句" button at top-right
        self.btn_copy_all = QPushButton("复制整句", self)
        self.btn_copy_all.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.btn_copy_all.setStyleSheet(
            "QPushButton { background: rgba(15, 23, 42, 190); color: #E2E8F0; "
            "border: 1px solid rgba(148, 163, 184, 120); border-radius: 6px; "
            "padding: 3px 9px; font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background: rgba(59, 130, 246, 225); color: white; border-color: #60A5FA; }"
        )
        self.btn_copy_all.clicked.connect(self.copy_full_subtitle)
        self.btn_copy_all.adjustSize()
        self.btn_copy_all.hide()

    def _init_window_flags(self) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.config.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    # --- Public API ---

    def set_subtitles(self, primary: str, secondary: str) -> None:
        changed = primary != self._primary_text or secondary != self._secondary_text
        if not changed:
            return
        self._primary_text = primary
        self._secondary_text = secondary
        self._hovered_word_idx = -1
        self._auto_adjust_height()
        self.update()

    def apply_appearance(self) -> None:
        """Re-render overlay immediately after any style config change."""
        self._auto_adjust_height()
        self.update()
        self._save_timer.start()

    def apply_font_size(self, size: int) -> None:
        self.config.primary_font_size = max(14, min(56, size))
        self.config.secondary_font_size = max(12, min(46, self.config.primary_font_size - 4))
        self.apply_appearance()

    def apply_text_opacity(self, opacity: float) -> None:
        self.config.text_opacity = max(0.2, min(1.0, opacity))
        self.apply_appearance()

    def apply_bg_opacity(self, opacity: float) -> None:
        self.config.bg_opacity = max(0.0, min(0.95, opacity))
        self.apply_appearance()

    def apply_bilingual(self, enabled: bool) -> None:
        self.config.show_bilingual = enabled
        self.apply_appearance()

    def apply_locked(self, locked: bool) -> None:
        self.config.locked = locked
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
            w = min(980, max(560, int(avail.width() * 0.58)))
            h = max(120, self.height())
            x = avail.x() + (avail.width() - w) // 2
            y = avail.y() + avail.height() - h - 70
            self.setGeometry(x, y, w, h)
        else:
            self.setGeometry(200, 720, 940, 150)
        self._persist_geometry()

    def copy_full_subtitle(self) -> None:
        parts = [p for p in (self._primary_text.strip(), self._secondary_text.strip()) if p]
        if not parts:
            return
        if not self.config.show_bilingual:
            parts = [self._primary_text.strip()]
        full_text = "\n".join(parts)
        QApplication.clipboard().setText(full_text)
        self._show_toast("已复制整句字幕")

    def _show_toast(self, text: str) -> None:
        self._toast_text = text
        self._toast_timer.start()
        self.update()

    def _clear_toast(self) -> None:
        self._toast_text = ""
        self.update()

    # --- Layout & Painting ---

    def _primary_font(self) -> QFont:
        f = QFont(self.config.font_family or "Microsoft YaHei UI", self.config.primary_font_size)
        f.setBold(True)
        return f

    def _secondary_font(self) -> QFont:
        return QFont(self.config.font_family or "Microsoft YaHei UI", self.config.secondary_font_size)

    def _layout_primary_words(self, width: int, top_y: int) -> Tuple[List[_WordBox], int]:
        text = self._primary_text.strip()
        if not text:
            return [], top_y

        fm = QFontMetrics(self._primary_font())
        space_w = fm.horizontalAdvance(" ")
        line_h = fm.height() + max(0, self.config.line_spacing)
        max_line_w = max(200, width - 40)

        tokens = text.split()
        lines: List[List[Tuple[str, int]]] = []
        current_line: List[Tuple[str, int]] = []
        current_w = 0

        for tok in tokens:
            tw = fm.horizontalAdvance(tok)
            added = tw if not current_line else space_w + tw
            if current_line and current_w + added > max_line_w:
                lines.append(current_line)
                current_line = [(tok, tw)]
                current_w = tw
            else:
                current_line.append((tok, tw))
                current_w += added
        if current_line:
            lines.append(current_line)

        boxes: List[_WordBox] = []
        y = top_y
        for line in lines:
            total_w = sum(w for _, w in line) + space_w * max(0, len(line) - 1)
            x = (width - total_w) // 2
            for tok, tw in line:
                rect = QRect(x, y, tw, fm.height())
                copy_word = _clean_word_for_copy(tok) or tok
                boxes.append(_WordBox(rect=rect, display_text=tok, copy_text=copy_word))
                x += tw + space_w
            y += line_h

        return boxes, y

    def _wrap_secondary_lines(self, width: int) -> List[str]:
        if not self.config.show_bilingual:
            return []
        text = self._secondary_text.strip()
        if not text:
            return []

        fm = QFontMetrics(self._secondary_font())
        max_w = max(200, width - 48)
        lines: List[str] = []
        cur = ""
        for ch in text:
            cand = cur + ch
            if cur and fm.horizontalAdvance(cand) > max_w:
                lines.append(cur)
                cur = ch
            else:
                cur = cand
        if cur:
            lines.append(cur)
        return lines

    def _auto_adjust_height(self) -> None:
        _, y_after_primary = self._layout_primary_words(self.width(), top_y=28)
        sec_lines = self._wrap_secondary_lines(self.width())
        sec_fm = QFontMetrics(self._secondary_font())
        sec_line_h = sec_fm.height() + max(0, self.config.line_spacing)
        sec_h = len(sec_lines) * sec_line_h
        gap = max(0, self.config.bilingual_gap) if sec_lines else 0
        needed = y_after_primary + gap + sec_h + 36
        target_h = max(104, min(460, needed))
        if abs(target_h - self.height()) > 8:
            self.resize(self.width(), target_h)

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._position_copy_button()
        super().resizeEvent(event)

    def _position_copy_button(self) -> None:
        self.btn_copy_all.adjustSize()
        self.btn_copy_all.move(self.width() - self.btn_copy_all.width() - 10, 4)

    def _draw_outlined_text(
        self,
        painter: QPainter,
        rect: QRect,
        text: str,
        text_color: QColor,
        shadow_alpha: int,
        align: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignCenter,
    ) -> None:
        if self.config.text_shadow_enabled:
            shadow_color = QColor(0, 0, 0, shadow_alpha)
            painter.setPen(shadow_color)
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1), (0, 2), (1, 2)):
                painter.drawText(rect.translated(dx, dy), align, text)
        painter.setPen(text_color)
        painter.drawText(rect, align, text)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        bg_path = QPainterPath()
        bg_path.addRoundedRect(self.rect().adjusted(2, 2, -2, -2), 12, 12)

        # Keep at least alpha=1 hit-test layer so right-click & drag never pass through transparent gaps
        configured_bg_alpha = int(max(0.0, min(0.95, self.config.bg_opacity)) * 255)
        if self._hovered:
            paint_bg_alpha = max(55, configured_bg_alpha)
            painter.fillPath(bg_path, QColor(15, 19, 28, paint_bg_alpha))
            painter.setPen(QPen(QColor(148, 163, 184, 75), 1.0))
            painter.drawPath(bg_path)
        else:
            painter.fillPath(bg_path, QColor(15, 19, 28, max(1, configured_bg_alpha)))

        alpha = int(max(0.2, min(1.0, self.config.text_opacity)) * 255)
        shadow_alpha = int(alpha * 0.85)

        # 1. Draw clickable primary words
        p_font = self._primary_font()
        painter.setFont(p_font)
        self._word_boxes, y = self._layout_primary_words(self.width(), top_y=28)

        normal_color = QColor(self.config.primary_color or "#FFFFFF")
        normal_color.setAlpha(alpha)
        hover_color = QColor(125, 211, 252, alpha)

        for idx, box in enumerate(self._word_boxes):
            is_word_hovered = idx == self._hovered_word_idx
            if is_word_hovered:
                hl = QPainterPath()
                hl.addRoundedRect(box.rect.adjusted(-4, -1, 4, 2), 5, 5)
                painter.fillPath(hl, QColor(59, 130, 246, min(150, alpha)))

            self._draw_outlined_text(
                painter,
                box.rect,
                box.display_text,
                hover_color if is_word_hovered else normal_color,
                shadow_alpha,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            )

        # 2. Draw secondary (translated) subtitle
        sec_lines = self._wrap_secondary_lines(self.width())
        if sec_lines:
            s_font = self._secondary_font()
            painter.setFont(s_font)
            sec_fm = QFontMetrics(s_font)
            sec_h = sec_fm.height() + max(0, self.config.line_spacing)
            sec_color = QColor(self.config.secondary_color or "#FFE082")
            sec_color.setAlpha(alpha)
            y += max(0, self.config.bilingual_gap)
            for line in sec_lines:
                line_rect = QRect(16, y, self.width() - 32, sec_fm.height())
                self._draw_outlined_text(
                    painter, line_rect, line, sec_color, shadow_alpha
                )
                y += sec_h

        # 3. Draw copy feedback toast
        if self._toast_text:
            t_font = QFont(self.config.font_family or "Microsoft YaHei UI", 11)
            t_font.setBold(True)
            painter.setFont(t_font)
            tfm = QFontMetrics(t_font)
            tw = tfm.horizontalAdvance(self._toast_text) + 22
            th = tfm.height() + 10
            tx = (self.width() - tw) // 2
            ty = max(4, self.height() - th - 4)
            toast_rect = QRect(tx, ty, tw, th)
            tp = QPainterPath()
            tp.addRoundedRect(toast_rect, 10, 10)
            painter.fillPath(tp, QColor(34, 197, 94, 220))
            painter.setPen(QColor(255, 255, 255, 255))
            painter.drawText(toast_rect, Qt.AlignmentFlag.AlignCenter, self._toast_text)

    # --- Mouse & Wheel Interactions ---

    def _hit_test_word(self, pos: QPoint) -> int:
        for idx, box in enumerate(self._word_boxes):
            if box.rect.adjusted(-2, -2, 2, 2).contains(pos):
                return idx
        return -1

    def _trigger_hide_and_pause(self) -> None:
        if self._right_click_guard:
            return
        self._right_click_guard = True
        QTimer.singleShot(250, self._reset_right_click_guard)
        self.hide_and_pause_requested.emit()

    def _reset_right_click_guard(self) -> None:
        self._right_click_guard = False

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hovered = True
        self._position_copy_button()
        self.btn_copy_all.show()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hovered = False
        self._hovered_word_idx = -1
        self.btn_copy_all.hide()
        self.unsetCursor()
        self.update()
        super().leaveEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        event.accept()
        self._trigger_hide_and_pause()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
            self._press_global = event.globalPosition().toPoint()
            self._drag_offset = self._press_global - self.frameGeometry().topLeft()
            self._did_drag = False
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position().toPoint()
        if (
            self._press_pos is not None
            and (event.buttons() & Qt.MouseButton.LeftButton)
            and not self.config.locked
        ):
            dist = (pos - self._press_pos).manhattanLength()
            if dist >= 5:
                self._did_drag = True
                win_handle = self.windowHandle()
                if win_handle is not None and win_handle.startSystemMove():
                    self._press_pos = None
                    self._save_timer.start()
                    event.accept()
                    return
                self.move(event.globalPosition().toPoint() - self._drag_offset)
                self._save_timer.start()
                event.accept()
                return

        hit = self._hit_test_word(pos)
        if hit != self._hovered_word_idx:
            self._hovered_word_idx = hit
            self.update()

        if hit >= 0:
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        elif not self.config.locked:
            self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))
        else:
            self.unsetCursor()

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            event.accept()
            self._trigger_hide_and_pause()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            if not self._did_drag and self._press_pos is not None:
                hit = self._hit_test_word(event.position().toPoint())
                if hit >= 0:
                    word = self._word_boxes[hit].copy_text
                    QApplication.clipboard().setText(word)
                    self._show_toast(f"已复制词汇: {word}")
            elif self._did_drag:
                self._save_timer.start()
            self._press_pos = None
            self._press_global = None
            self._did_drag = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.copy_full_subtitle()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta == 0:
            return
        step = 2 if delta > 0 else -2
        new_size = max(14, min(56, self.config.primary_font_size + step))
        self.apply_font_size(new_size)
        self.font_size_changed.emit(new_size)
        event.accept()

    def moveEvent(self, event) -> None:  # noqa: N802
        self._save_timer.start()
        super().moveEvent(event)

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
