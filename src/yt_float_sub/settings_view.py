"""Dedicated Settings view with rich subtitle appearance, behavior, language, and ADB/network controls."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .config import AppConfig
from .file_dialog import pick_open_file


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

FONT_FAMILY_OPTIONS = [
    "Microsoft YaHei UI",
    "Segoe UI",
    "Noto Sans CJK SC",
    "PingFang SC",
    "Arial",
]

CONNECTION_MODE_OPTIONS = [
    ("自动（优先飞灵小灵 Wi-Fi，备用 ADB）", "auto"),
    ("仅飞灵小灵 Wi-Fi（免 USB 调试）", "ferroling"),
    ("仅 ADB 模式（USB / 无线调试）", "adb"),
]

COLOR_PRESETS = [
    ("经典白黄", "#FFFFFF", "#FFE082"),
    ("极简纯白", "#FFFFFF", "#CBD5E1"),
    ("护眼青绿", "#E2F8F5", "#6EE7B7"),
    ("影院高对比", "#F8FAFC", "#38BDF8"),
]


class SettingsView(QWidget):
    """Standalone settings page separated from the focused subtitle home view."""

    appearance_changed = Signal()
    always_on_top_toggled = Signal(bool)
    lock_toggled = Signal(bool)
    bilingual_toggled = Signal(bool)
    reset_overlay_position_requested = Signal()
    wireless_connect_requested = Signal(str)
    network_lang_applied = Signal(str, str, str, str, str, str)  # primary_lang, secondary_lang, proxy, adb_path, conn_mode, ferroling_host

    def __init__(self, config: AppConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self._build_ui()
        self.sync_from_config(config)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        content = QWidget()
        content.setObjectName("scrollContent")
        scroll.setWidget(content)

        root = QVBoxLayout(content)
        root.setContentsMargins(6, 4, 12, 16)
        root.setSpacing(14)

        root.addWidget(self._build_appearance_card())
        root.addWidget(self._build_behavior_card())
        root.addWidget(self._build_network_lang_card())
        root.addStretch()

    def _build_appearance_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        head = QHBoxLayout()
        title = QLabel("字幕颜色与排版（实时预览）")
        title.setObjectName("cardTitle")
        head.addWidget(title)
        head.addStretch()

        # Quick color presets
        for name, p_col, s_col in COLOR_PRESETS:
            btn = QPushButton(name)
            btn.setStyleSheet("padding: 4px 10px; font-size: 11px;")
            btn.clicked.connect(
                lambda _=False, pc=p_col, sc=s_col: self._apply_preset(pc, sc)
            )
            head.addWidget(btn)
        layout.addLayout(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(11)

        # Row 0: Colors
        grid.addWidget(QLabel("主字幕颜色"), 0, 0)
        color_row = QHBoxLayout()
        color_row.setSpacing(10)
        self.btn_primary_color = QPushButton("#FFFFFF")
        self.btn_primary_color.clicked.connect(self._pick_primary_color)
        color_row.addWidget(self.btn_primary_color)

        color_row.addWidget(QLabel("翻译颜色"))
        self.btn_secondary_color = QPushButton("#FFE082")
        self.btn_secondary_color.clicked.connect(self._pick_secondary_color)
        color_row.addWidget(self.btn_secondary_color)
        color_row.addStretch()
        grid.addLayout(color_row, 0, 1, 1, 2)

        # Row 1: Font family
        grid.addWidget(QLabel("字幕字体"), 1, 0)
        self.font_family_combo = QComboBox()
        self.font_family_combo.setEditable(True)
        for fam in FONT_FAMILY_OPTIONS:
            self.font_family_combo.addItem(fam)
        self.font_family_combo.currentTextChanged.connect(self._on_font_family_changed)
        grid.addWidget(self.font_family_combo, 1, 1, 1, 2)

        # Row 2: Primary font size
        grid.addWidget(QLabel("主字幕字号"), 2, 0)
        self.p_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.p_size_slider.setRange(14, 56)
        self.p_size_slider.valueChanged.connect(self._on_primary_size_changed)
        grid.addWidget(self.p_size_slider, 2, 1)
        self.p_size_lbl = QLabel("24px")
        self.p_size_lbl.setMinimumWidth(46)
        self.p_size_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(self.p_size_lbl, 2, 2)

        # Row 3: Secondary font size
        grid.addWidget(QLabel("翻译字号"), 3, 0)
        self.s_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.s_size_slider.setRange(12, 48)
        self.s_size_slider.valueChanged.connect(self._on_secondary_size_changed)
        grid.addWidget(self.s_size_slider, 3, 1)
        self.s_size_lbl = QLabel("20px")
        self.s_size_lbl.setMinimumWidth(46)
        self.s_size_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(self.s_size_lbl, 3, 2)

        # Row 4: Line spacing
        grid.addWidget(QLabel("行间距"), 4, 0)
        self.line_spacing_slider = QSlider(Qt.Orientation.Horizontal)
        self.line_spacing_slider.setRange(0, 24)
        self.line_spacing_slider.valueChanged.connect(self._on_line_spacing_changed)
        grid.addWidget(self.line_spacing_slider, 4, 1)
        self.line_spacing_lbl = QLabel("6px")
        self.line_spacing_lbl.setMinimumWidth(46)
        self.line_spacing_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(self.line_spacing_lbl, 4, 2)

        # Row 5: Bilingual gap
        grid.addWidget(QLabel("中英间距"), 5, 0)
        self.bilingual_gap_slider = QSlider(Qt.Orientation.Horizontal)
        self.bilingual_gap_slider.setRange(0, 36)
        self.bilingual_gap_slider.valueChanged.connect(self._on_bilingual_gap_changed)
        grid.addWidget(self.bilingual_gap_slider, 5, 1)
        self.bilingual_gap_lbl = QLabel("8px")
        self.bilingual_gap_lbl.setMinimumWidth(46)
        self.bilingual_gap_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(self.bilingual_gap_lbl, 5, 2)

        # Row 6: Text opacity
        grid.addWidget(QLabel("文字透明度"), 6, 0)
        self.text_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.text_opacity_slider.setRange(20, 100)
        self.text_opacity_slider.valueChanged.connect(self._on_text_opacity_changed)
        grid.addWidget(self.text_opacity_slider, 6, 1)
        self.text_opacity_lbl = QLabel("95%")
        self.text_opacity_lbl.setMinimumWidth(46)
        self.text_opacity_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(self.text_opacity_lbl, 6, 2)

        # Row 7: Background opacity
        grid.addWidget(QLabel("背景透明度"), 7, 0)
        self.bg_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.bg_opacity_slider.setRange(0, 90)
        self.bg_opacity_slider.valueChanged.connect(self._on_bg_opacity_changed)
        grid.addWidget(self.bg_opacity_slider, 7, 1)
        self.bg_opacity_lbl = QLabel("0%")
        self.bg_opacity_lbl.setMinimumWidth(46)
        self.bg_opacity_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        grid.addWidget(self.bg_opacity_lbl, 7, 2)

        layout.addLayout(grid)

        shadow_row = QHBoxLayout()
        self.chk_shadow = QCheckBox("启用文字深色描边与投影（浅色背景下更清晰）")
        self.chk_shadow.toggled.connect(self._on_shadow_toggled)
        shadow_row.addWidget(self.chk_shadow)
        shadow_row.addStretch()
        layout.addLayout(shadow_row)
        row = QHBoxLayout()
        self.chk_chameleon = QCheckBox("变色龙模式")
        self.chk_chameleon.setToolTip("透明字心，浅浮雕轮廓。只有开启自动找空白才会采样屏幕。")
        self.chameleon_style = QComboBox()
        self.chameleon_style.addItems(["常规字体", "等宽字体", "等宽 · //", "等宽 · [log]"])
        self.chk_chameleon.toggled.connect(self._update_chameleon)
        self.chameleon_style.currentIndexChanged.connect(self._update_chameleon)
        row.addWidget(self.chk_chameleon)
        row.addWidget(self.chameleon_style)
        row.addStretch()
        layout.addLayout(row)
        return card

    def _build_behavior_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title = QLabel("悬浮窗交互行为")
        title.setObjectName("cardTitle")
        layout.addWidget(title)

        row1 = QHBoxLayout()
        row1.setSpacing(20)
        self.chk_top = QCheckBox("悬浮窗始终置顶")
        self.chk_top.toggled.connect(self.always_on_top_toggled.emit)
        row1.addWidget(self.chk_top)

        self.chk_lock = QCheckBox("锁定悬浮窗位置")
        self.chk_lock.toggled.connect(self.lock_toggled.emit)
        row1.addWidget(self.chk_lock)

        self.chk_bilingual = QCheckBox("显示双语字幕")
        self.chk_bilingual.toggled.connect(self.bilingual_toggled.emit)
        row1.addWidget(self.chk_bilingual)
        row1.addStretch()
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        self.chk_rc_pause = QCheckBox("右键悬浮字幕时切换手机 YouTube 播放 / 暂停")
        self.chk_rc_pause.toggled.connect(self._on_rc_pause_toggled)
        row2.addWidget(self.chk_rc_pause)
        row2.addStretch()

        btn_reset = QPushButton("重置悬浮窗位置")
        btn_reset.clicked.connect(self.reset_overlay_position_requested.emit)
        row2.addWidget(btn_reset)
        layout.addLayout(row2)
        return card

    def _build_network_lang_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(11)

        title = QLabel("语言、设备与网络")
        title.setObjectName("cardTitle")
        layout.addWidget(title)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)

        grid.addWidget(QLabel("连接方式"), 0, 0)
        self.conn_mode_combo = QComboBox()
        for label, code in CONNECTION_MODE_OPTIONS:
            self.conn_mode_combo.addItem(label, code)
        grid.addWidget(self.conn_mode_combo, 0, 1)

        grid.addWidget(QLabel("飞灵小灵 IP"), 1, 0)
        self.ferroling_host_input = QLineEdit()
        self.ferroling_host_input.setPlaceholderText("留空自动发现，或手动填手机 IP（如 192.168.100.227）")
        grid.addWidget(self.ferroling_host_input, 1, 1)

        grid.addWidget(QLabel("主字幕语言"), 2, 0)
        self.primary_lang_combo = QComboBox()
        for label, code in PRIMARY_LANG_OPTIONS:
            self.primary_lang_combo.addItem(label, code)
        grid.addWidget(self.primary_lang_combo, 2, 1)

        grid.addWidget(QLabel("副字幕语言"), 3, 0)
        self.secondary_lang_combo = QComboBox()
        for label, code in SECONDARY_LANG_OPTIONS:
            self.secondary_lang_combo.addItem(label, code)
        grid.addWidget(self.secondary_lang_combo, 3, 1)

        grid.addWidget(QLabel("HTTP 代理"), 4, 0)
        self.proxy_input = QLineEdit()
        self.proxy_input.setPlaceholderText("留空直连，或填 http://127.0.0.1:7890")
        grid.addWidget(self.proxy_input, 4, 1)

        grid.addWidget(QLabel("ADB 路径"), 5, 0)
        adb_row = QHBoxLayout()
        adb_row.setSpacing(6)
        self.adb_input = QLineEdit()
        adb_row.addWidget(self.adb_input, stretch=1)
        btn_browse = QPushButton("浏览...")
        btn_browse.clicked.connect(self._browse_adb)
        adb_row.addWidget(btn_browse)
        btn_wireless = QPushButton("无线 ADB 连接")
        btn_wireless.setObjectName("accentBtn")
        btn_wireless.clicked.connect(self._prompt_wireless)
        adb_row.addWidget(btn_wireless)
        grid.addLayout(adb_row, 5, 1)

        layout.addLayout(grid)

        bottom = QHBoxLayout()
        bottom.addStretch()
        btn_save = QPushButton("保存并应用语言与网络设置")
        btn_save.setObjectName("primaryBtn")
        btn_save.clicked.connect(self._apply_network_lang)
        bottom.addWidget(btn_save)
        layout.addLayout(bottom)
        return card

    # --- Sync from config ---

    def sync_from_config(self, config: AppConfig) -> None:
        self.config = config
        self._style_color_btn(self.btn_primary_color, config.primary_color)
        self._style_color_btn(self.btn_secondary_color, config.secondary_color)

        self.font_family_combo.blockSignals(True)
        self.font_family_combo.setCurrentText(config.font_family)
        self.font_family_combo.blockSignals(False)

        self._set_slider(self.p_size_slider, self.p_size_lbl, config.primary_font_size, "px")
        self._set_slider(self.s_size_slider, self.s_size_lbl, config.secondary_font_size, "px")
        self._set_slider(self.line_spacing_slider, self.line_spacing_lbl, config.line_spacing, "px")
        self._set_slider(self.bilingual_gap_slider, self.bilingual_gap_lbl, config.bilingual_gap, "px")
        self._set_slider(
            self.text_opacity_slider,
            self.text_opacity_lbl,
            int(round(config.text_opacity * 100)),
            "%",
        )
        self._set_slider(
            self.bg_opacity_slider,
            self.bg_opacity_lbl,
            int(round(config.bg_opacity * 100)),
            "%",
        )

        for chk, val in (
            (self.chk_chameleon, config.chameleon),
            (self.chk_shadow, config.text_shadow_enabled),
            (self.chk_top, config.always_on_top),
            (self.chk_lock, config.locked),
            (self.chk_bilingual, config.show_bilingual),
            (self.chk_rc_pause, config.right_click_pauses_phone),
        ):
            chk.blockSignals(True)
            chk.setChecked(val)
            chk.blockSignals(False)

        self.chameleon_style.blockSignals(True)
        self.chameleon_style.setCurrentIndex(config.chameleon_style)
        self.chameleon_style.blockSignals(False)
        self._select_combo_data(self.conn_mode_combo, config.connection_mode)
        self.ferroling_host_input.setText(config.ferroling_host)
        self._select_combo_data(self.primary_lang_combo, config.primary_lang)
        self._select_combo_data(self.secondary_lang_combo, config.secondary_lang)
        self.proxy_input.setText(config.proxy)
        self.adb_input.setText(config.adb_path)

    @staticmethod
    def _set_slider(slider: QSlider, label: QLabel, val: int, suffix: str) -> None:
        slider.blockSignals(True)
        slider.setValue(val)
        label.setText(f"{val}{suffix}")
        slider.blockSignals(False)

    @staticmethod
    def _style_color_btn(btn: QPushButton, hex_color: str) -> None:
        c = QColor(hex_color)
        text_col = "#0F172A" if c.lightness() > 140 else "#FFFFFF"
        btn.setText(hex_color.upper())
        btn.setStyleSheet(
            f"QPushButton {{ background-color: {hex_color}; color: {text_col}; "
            f"border: 1px solid #475569; border-radius: 7px; padding: 5px 14px; font-weight: 700; }}"
        )

    @staticmethod
    def _select_combo_data(combo: QComboBox, value: str) -> None:
        for idx in range(combo.count()):
            if str(combo.itemData(idx)).lower() == value.lower():
                combo.setCurrentIndex(idx)
                return

    # --- Handlers ---

    def _apply_preset(self, primary_hex: str, secondary_hex: str) -> None:
        self.config.primary_color = primary_hex
        self.config.secondary_color = secondary_hex
        self._style_color_btn(self.btn_primary_color, primary_hex)
        self._style_color_btn(self.btn_secondary_color, secondary_hex)
        self.appearance_changed.emit()

    def _pick_primary_color(self) -> None:
        col = QColorDialog.getColor(QColor(self.config.primary_color), self, "选择主字幕颜色")
        if col.isValid():
            self.config.primary_color = col.name().upper()
            self._style_color_btn(self.btn_primary_color, self.config.primary_color)
            self.appearance_changed.emit()

    def _pick_secondary_color(self) -> None:
        col = QColorDialog.getColor(QColor(self.config.secondary_color), self, "选择翻译字幕颜色")
        if col.isValid():
            self.config.secondary_color = col.name().upper()
            self._style_color_btn(self.btn_secondary_color, self.config.secondary_color)
            self.appearance_changed.emit()

    def _on_font_family_changed(self, fam: str) -> None:
        if fam.strip():
            self.config.font_family = fam.strip()
            self.appearance_changed.emit()

    def _on_primary_size_changed(self, val: int) -> None:
        self.p_size_lbl.setText(f"{val}px")
        self.config.primary_font_size = val
        self.appearance_changed.emit()

    def _on_secondary_size_changed(self, val: int) -> None:
        self.s_size_lbl.setText(f"{val}px")
        self.config.secondary_font_size = val
        self.appearance_changed.emit()

    def _on_line_spacing_changed(self, val: int) -> None:
        self.line_spacing_lbl.setText(f"{val}px")
        self.config.line_spacing = val
        self.appearance_changed.emit()

    def _on_bilingual_gap_changed(self, val: int) -> None:
        self.bilingual_gap_lbl.setText(f"{val}px")
        self.config.bilingual_gap = val
        self.appearance_changed.emit()

    def _on_text_opacity_changed(self, val: int) -> None:
        self.text_opacity_lbl.setText(f"{val}%")
        self.config.text_opacity = val / 100.0
        self.appearance_changed.emit()

    def _on_bg_opacity_changed(self, val: int) -> None:
        self.bg_opacity_lbl.setText(f"{val}%")
        self.config.bg_opacity = val / 100.0
        self.appearance_changed.emit()

    def _update_chameleon(self):
        self.config.chameleon = self.chk_chameleon.isChecked()
        self.config.chameleon_style = self.chameleon_style.currentIndex()
        self.appearance_changed.emit()

    def _on_shadow_toggled(self, checked: bool) -> None:
        self.config.text_shadow_enabled = checked
        self.appearance_changed.emit()

    def _on_rc_pause_toggled(self, checked: bool) -> None:
        self.config.right_click_pauses_phone = checked
        self.config.save()

    def _browse_adb(self) -> None:
        path = pick_open_file(self, "选择 adb 可执行文件")
        if path:
            self.adb_input.setText(path)

    def _prompt_wireless(self) -> None:
        address, ok = QInputDialog.getText(
            self,
            "无线 ADB 连接",
            "输入手机局域网 IP（例如 192.168.1.100 或 192.168.1.100:5555）：",
        )
        if ok and address.strip():
            self.wireless_connect_requested.emit(address.strip())

    def _apply_network_lang(self) -> None:
        p_lang = str(self.primary_lang_combo.currentData())
        s_lang = str(self.secondary_lang_combo.currentData())
        proxy = self.proxy_input.text().strip()
        adb_path = self.adb_input.text().strip() or "adb"
        conn_mode = str(self.conn_mode_combo.currentData())
        ferroling_host = self.ferroling_host_input.text().strip()
        self.network_lang_applied.emit(
            p_lang, s_lang, proxy, adb_path, conn_mode, ferroling_host
        )
