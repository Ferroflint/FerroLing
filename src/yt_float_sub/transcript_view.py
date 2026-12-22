"""Dedicated Full Bilingual Transcript view with search, batch translation, and TXT export."""

from __future__ import annotations

from html import escape as html_escape
from pathlib import Path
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
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .file_dialog import pick_save_file
from .overlay_ui import format_ms
from .sync_engine import SubtitleCue, build_article_paragraphs


ROLE_TIME = Qt.ItemDataRole.UserRole + 1
ROLE_PRIMARY = Qt.ItemDataRole.UserRole + 2
ROLE_SECONDARY = Qt.ItemDataRole.UserRole + 3
ROLE_ACTIVE = Qt.ItemDataRole.UserRole + 4


class TranscriptListModel(QAbstractListModel):
    """Stores full video cues with instant keyword filtering and per-index translations."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._cues: List[SubtitleCue] = []
        self._translations: Dict[int, str] = {}
        self._visible_indices: List[int] = []
        self._filter_text: str = ""
        self._active_cue_idx: int = -1

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self._visible_indices)

    def total_cue_count(self) -> int:
        return len(self._cues)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._visible_indices)):
            return None
        cue_idx = self._visible_indices[index.row()]
        cue = self._cues[cue_idx]
        if role == ROLE_TIME:
            return format_ms(cue.start_ms)
        if role == ROLE_PRIMARY:
            return cue.text
        if role == ROLE_SECONDARY:
            return self._translations.get(cue_idx, "")
        if role == ROLE_ACTIVE:
            return cue_idx == self._active_cue_idx
        if role == Qt.ItemDataRole.DisplayRole:
            tr = self._translations.get(cue_idx, "")
            return f"{cue.text}\n{tr}" if tr else cue.text
        return None

    def _rebuild_filter(self) -> None:
        q = self._filter_text.strip().lower()
        if not q:
            self._visible_indices = list(range(len(self._cues)))
        else:
            self._visible_indices = [
                i
                for i, cue in enumerate(self._cues)
                if q in cue.text.lower() or q in self._translations.get(i, "").lower()
            ]

    def set_filter(self, text: str) -> None:
        if text == self._filter_text:
            return
        self.beginResetModel()
        self._filter_text = text
        self._rebuild_filter()
        self.endResetModel()

    def set_cues(
        self, cues: List[SubtitleCue], initial_translations: Optional[Dict[int, str]] = None
    ) -> None:
        self.beginResetModel()
        self._cues = list(cues)
        self._translations = dict(initial_translations or {})
        self._active_cue_idx = -1
        self._rebuild_filter()
        self.endResetModel()

    def update_translations(self, updates: Dict[int, str]) -> None:
        if not updates:
            return
        for idx, text in updates.items():
            if 0 <= idx < len(self._cues):
                self._translations[idx] = text
        if self._filter_text.strip():
            self.beginResetModel()
            self._rebuild_filter()
            self.endResetModel()
        elif self._visible_indices:
            self.dataChanged.emit(self.index(0), self.index(len(self._visible_indices) - 1))

    def set_active_cue_index(self, new_cue_idx: int) -> Optional[int]:
        """Update active cue index and return its visible row if changed and visible."""
        if new_cue_idx == self._active_cue_idx:
            return None
        old = self._active_cue_idx
        self._active_cue_idx = new_cue_idx

        if not self._filter_text.strip():
            if 0 <= old < len(self._cues):
                self.dataChanged.emit(self.index(old), self.index(old))
            if 0 <= new_cue_idx < len(self._cues):
                self.dataChanged.emit(self.index(new_cue_idx), self.index(new_cue_idx))
                return new_cue_idx
            return None

        # Filtered mode: locate rows if present
        target_row: Optional[int] = None
        for row, cid in enumerate(self._visible_indices):
            if cid == old:
                self.dataChanged.emit(self.index(row), self.index(row))
            elif cid == new_cue_idx:
                self.dataChanged.emit(self.index(row), self.index(row))
                target_row = row
        return target_row

    def translated_count(self) -> int:
        return sum(1 for v in self._translations.values() if v.strip())

    def export_full_text(self, article_mode: bool = False) -> str:
        if article_mode:
            paragraphs = build_article_paragraphs(self._cues, self._translations)
            blocks: List[str] = []
            for p in paragraphs:
                if p.secondary:
                    blocks.append(f"{p.primary}\n{p.secondary}")
                else:
                    blocks.append(p.primary)
            return "\n\n".join(blocks)

        blocks = []
        for idx, cue in enumerate(self._cues):
            ts = format_ms(cue.start_ms)
            tr = self._translations.get(idx, "").strip()
            if tr:
                blocks.append(f"[{ts}]\n{cue.text}\n{tr}")
            else:
                blocks.append(f"[{ts}]\n{cue.text}")
        return "\n\n".join(blocks)

    def render_article_html(self, filter_text: str = "") -> str:
        paragraphs = build_article_paragraphs(self._cues, self._translations)
        q = filter_text.strip().lower()
        if q:
            paragraphs = [
                p
                for p in paragraphs
                if q in p.primary.lower() or q in p.secondary.lower()
            ]
        if not paragraphs:
            return (
                "<div style='color:#64748B; padding:24px; text-align:center;'>"
                "暂无匹配内容</div>"
            )
        chunks: List[str] = []
        for p in paragraphs:
            en_html = html_escape(p.primary)
            zh_html = html_escape(p.secondary)
            block = (
                "<div style='margin-bottom:20px; padding:14px 16px; "
                "background-color:#171D28; border-radius:10px;'>"
                f"<div style='color:#F1F5F9; font-size:15px; line-height:1.75;'>{en_html}</div>"
            )
            if zh_html:
                block += (
                    f"<div style='color:#FFE082; font-size:14px; line-height:1.75; "
                    f"margin-top:8px;'>{zh_html}</div>"
                )
            block += "</div>"
            chunks.append(block)
        return "".join(chunks)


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
        avail_w = max(240, option.rect.width() - 96)
        en_text = index.data(ROLE_PRIMARY) or ""
        zh_text = index.data(ROLE_SECONDARY) or ""

        en_h = self._text_rect_height(self.en_font, en_text, avail_w)
        zh_h = self._text_rect_height(self.zh_font, zh_text, avail_w)
        total_h = 18 + en_h + (6 + zh_h if zh_h else 0) + 12
        return QSize(option.rect.width(), max(54, total_h))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = option.rect.adjusted(4, 3, -4, -3)
        is_active = bool(index.data(ROLE_ACTIVE))
        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)

        path = QPainterPath()
        path.addRoundedRect(rect, 10, 10)

        if is_active:
            painter.fillPath(path, QColor(37, 99, 235, 62))
            painter.setPen(QPen(QColor(59, 130, 246, 185), 1.2))
            painter.drawPath(path)
            bar = QRect(rect.left() + 2, rect.top() + 8, 4, rect.height() - 16)
            painter.fillRect(bar, QColor("#3B82F6"))
        elif is_selected:
            painter.fillPath(path, QColor(30, 41, 59, 175))
        else:
            painter.fillPath(path, QColor(23, 29, 40, 195))

        ts = index.data(ROLE_TIME) or ""
        en_text = index.data(ROLE_PRIMARY) or ""
        zh_text = index.data(ROLE_SECONDARY) or ""

        painter.setFont(self.time_font)
        painter.setPen(QColor("#93C5FD") if is_active else QColor("#64748B"))
        ts_rect = QRect(rect.left() + 14, rect.top() + 10, 58, 22)
        painter.drawText(ts_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, ts)

        text_left = rect.left() + 76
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


class TranscriptView(QWidget):
    """Full bilingual transcript reader with keyword search, batch translate, copy & export."""

    translate_full_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.model = TranscriptListModel(self)
        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        card = QFrame()
        card.setObjectName("card")
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        # Header & actions
        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel("全文字幕（一段英文 · 一段中文）")
        title.setObjectName("cardTitle")
        head.addWidget(title)

        self.stats_lbl = QLabel("等待加载字幕...")
        self.stats_lbl.setObjectName("muted")
        head.addWidget(self.stats_lbl)
        head.addStretch()

        self.chk_article_mode = QCheckBox("文章模式（去时间轴）")
        self.chk_article_mode.setToolTip("去掉时间戳，将碎片字幕自动拼接成连续双语段落，适合阅读播客")
        self.chk_article_mode.toggled.connect(self._on_article_mode_toggled)
        head.addWidget(self.chk_article_mode)

        self.chk_auto_scroll = QCheckBox("自动跟随")
        self.chk_auto_scroll.setChecked(True)
        head.addWidget(self.chk_auto_scroll)

        self.btn_translate_full = QPushButton("加载全文翻译")
        self.btn_translate_full.setObjectName("primaryBtn")
        self.btn_translate_full.clicked.connect(self.translate_full_requested.emit)
        head.addWidget(self.btn_translate_full)

        btn_copy = QPushButton("复制全文")
        btn_copy.clicked.connect(self._copy_full)
        head.addWidget(btn_copy)

        btn_export = QPushButton("导出 TXT")
        btn_export.clicked.connect(self._export_txt)
        head.addWidget(btn_export)
        layout.addLayout(head)

        # Search row
        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索英文或中文关键词...")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._on_search_changed)
        search_row.addWidget(self.search_input, stretch=1)

        self.hint_lbl = QLabel("点击任意一句即可一键复制该段中英字幕")
        self.hint_lbl.setObjectName("muted")
        search_row.addWidget(self.hint_lbl)
        layout.addLayout(search_row)

        # Stacked views: 0 = timeline QListView, 1 = continuous bilingual article QTextBrowser
        self.view_stack = QStackedWidget()

        self.list_view = QListView()
        self.list_view.setObjectName("transcriptView")
        self.list_view.setModel(self.model)
        self.list_view.setItemDelegate(TranscriptItemDelegate(self.list_view))
        self.list_view.setResizeMode(QListView.ResizeMode.Adjust)
        self.list_view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list_view.setSpacing(2)
        self.list_view.clicked.connect(self._on_item_clicked)
        self.view_stack.addWidget(self.list_view)

        self.article_browser = QTextBrowser()
        self.article_browser.setOpenLinks(False)
        self.article_browser.setStyleSheet(
            "QTextBrowser { background-color: #111620; border: 1px solid #232C3D; "
            "border-radius: 10px; padding: 12px; color: #E2E8F0; "
            "selection-background-color: #3B82F6; }"
        )
        self.view_stack.addWidget(self.article_browser)

        layout.addWidget(self.view_stack, stretch=1)
        return

    # --- Public API ---

    def load_cues(
        self, cues: List[SubtitleCue], initial_translations: Optional[Dict[int, str]] = None
    ) -> None:
        self.model.set_cues(cues, initial_translations)
        self._refresh_stats()
        if self.chk_article_mode.isChecked():
            self._refresh_article_view()

    def update_translations(self, updates: Dict[int, str]) -> None:
        self.model.update_translations(updates)
        self._refresh_stats()
        if self.chk_article_mode.isChecked():
            self._refresh_article_view()

    def _on_article_mode_toggled(self, checked: bool) -> None:
        self.view_stack.setCurrentIndex(1 if checked else 0)
        self.chk_auto_scroll.setEnabled(not checked)
        if checked:
            self.hint_lbl.setText("文章模式：已合并为连续双语段落，可直接划选复制")
            self._refresh_article_view()
        else:
            self.hint_lbl.setText("时间轴模式：点击任意一句即可一键复制该段中英字幕")

    def _refresh_article_view(self) -> None:
        sb = self.article_browser.verticalScrollBar()
        pos = sb.value() if sb is not None else 0
        self.article_browser.setHtml(
            self.model.render_article_html(self.search_input.text())
        )
        if sb is not None:
            sb.setValue(pos)

    def highlight_cue_index(self, cue_idx: int) -> None:
        visible_row = self.model.set_active_cue_index(cue_idx)
        if visible_row is not None and self.chk_auto_scroll.isChecked():
            self.list_view.scrollTo(
                self.model.index(visible_row),
                QAbstractItemView.ScrollHint.PositionAtCenter,
            )

    def set_full_translate_running(self, running: bool, progress_text: str = "") -> None:
        if running:
            self.btn_translate_full.setText(progress_text or "停止翻译")
        else:
            self.btn_translate_full.setText("加载全文翻译")

    def _refresh_stats(self) -> None:
        total = self.model.total_cue_count()
        shown = self.model.rowCount()
        done = self.model.translated_count()
        if total == 0:
            self.stats_lbl.setText("暂无字幕")
        elif shown != total:
            self.stats_lbl.setText(f"匹配 {shown}/{total} 句 · 已译 {done} 句")
        else:
            self.stats_lbl.setText(f"共 {total} 句 · 已译 {done} 句")

    def _on_search_changed(self, text: str) -> None:
        self.model.set_filter(text)
        self._refresh_stats()
        if self.chk_article_mode.isChecked():
            self._refresh_article_view()

    def _on_item_clicked(self, index: QModelIndex) -> None:
        en = index.data(ROLE_PRIMARY) or ""
        zh = index.data(ROLE_SECONDARY) or ""
        text = f"{en}\n{zh}" if zh else en
        if text.strip():
            QApplication.clipboard().setText(text)
            ts = index.data(ROLE_TIME) or ""
            self.hint_lbl.setText(f"已复制 [{ts}] 字幕到剪贴板")

    def _copy_full(self) -> None:
        full = self.model.export_full_text(article_mode=self.chk_article_mode.isChecked())
        if not full:
            return
        QApplication.clipboard().setText(full)
        self.hint_lbl.setText("已复制全文字幕到剪贴板")

    def _export_txt(self) -> None:
        full = self.model.export_full_text(article_mode=self.chk_article_mode.isChecked())
        if not full:
            return
        path = pick_save_file(self, "导出双语字幕", "subtitles.txt")
        if path:
            Path(path).write_text(full, encoding="utf-8")
            self.hint_lbl.setText(f"已导出至 {Path(path).name}")
