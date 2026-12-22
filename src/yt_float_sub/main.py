"""Main application entry point tying ADB polling, control panel, tray, and overlay together."""

from __future__ import annotations

import sys
import time
from typing import Optional

from PySide6.QtCore import QObject, QThread, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .adb_monitor import AdbMonitor, DeviceStatus, PlaybackSnapshot
from .config import AppConfig
from .control_panel import ControlPanelWindow, create_app_icon
from .overlay_ui import SubtitleOverlayWindow
from .sync_engine import SyncEngine
from .youtube_subs import (
    SubtitleFetchResult,
    extract_video_id,
    fetch_subtitles,
    search_youtube_video,
    translate_line_fallback,
)


class AdbPollThread(QThread):
    """Background worker that polls Android YouTube playback state via ADB."""

    snapshot_ready = Signal(object, object)  # (Optional[PlaybackSnapshot], DeviceStatus)

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self._running = True
        self._poll_now = False
        self.monitor = AdbMonitor(
            adb_path=config.adb_path,
            serial=config.adb_serial,
            packages=config.youtube_packages,
        )

    def update_adb_path(self, path: str) -> None:
        self.monitor.adb_path = path
        self._poll_now = True

    def trigger_immediate_poll(self) -> None:
        self._poll_now = True

    def stop(self) -> None:
        self._running = False

    def run(self) -> None:
        while self._running:
            self._poll_now = False
            snapshot, status = self.monitor.poll_youtube()
            if not self._running:
                break
            self.snapshot_ready.emit(snapshot, status)
            sleep_total = max(0.4, float(self.config.poll_interval_sec))
            end_at = time.monotonic() + sleep_total
            while self._running and not self._poll_now and time.monotonic() < end_at:
                time.sleep(0.1)


class WirelessConnectThread(QThread):
    """Background worker to execute `adb connect <ip:port>` without blocking UI."""

    finished_connect = Signal(bool, str)

    def __init__(self, adb_path: str, address: str) -> None:
        super().__init__()
        self.adb_path = adb_path
        self.address = address

    def run(self) -> None:
        monitor = AdbMonitor(adb_path=self.adb_path)
        ok, msg = monitor.connect_wireless(self.address)
        self.finished_connect.emit(ok, msg)


class SubtitleLoadThread(QThread):
    """Background worker that resolves video_id and downloads YouTube subtitles."""

    finished_load = Signal(object)  # SubtitleFetchResult

    def __init__(
        self,
        config: AppConfig,
        title: str = "",
        artist: str = "",
        explicit_video_id: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.config = config
        self.title = title
        self.artist = artist
        self.explicit_video_id = explicit_video_id

    def run(self) -> None:
        video_id = self.explicit_video_id
        resolved_title = self.title

        if not video_id:
            try:
                video_id, found_title = search_youtube_video(
                    title=self.title,
                    artist=self.artist,
                    proxy=self.config.proxy,
                )
                if found_title:
                    resolved_title = found_title
            except Exception as exc:
                self.finished_load.emit(
                    SubtitleFetchResult(
                        video_id="",
                        video_title=self.title,
                        primary=None,
                        secondary=None,
                        message=f"搜索匹配视频失败: {exc}",
                    )
                )
                return

        if not video_id:
            self.finished_load.emit(
                SubtitleFetchResult(
                    video_id="",
                    video_title=self.title,
                    primary=None,
                    secondary=None,
                    message="未找到匹配的 YouTube 视频（请在控制台粘贴链接）",
                )
            )
            return

        result = fetch_subtitles(
            video_id=video_id,
            video_title=resolved_title or video_id,
            primary_lang=self.config.primary_lang,
            secondary_lang=self.config.secondary_lang,
            show_bilingual=self.config.show_bilingual,
            proxy=self.config.proxy,
        )
        self.finished_load.emit(result)


class LineTranslateThread(QThread):
    """Lightweight async translator for single subtitle lines when YouTube translation is unavailable."""

    translated_ready = Signal(str, str)  # (original_text, translated_text)

    def __init__(self, text: str, target_lang: str, proxy: str = "") -> None:
        super().__init__()
        self.text = text
        self.target_lang = target_lang
        self.proxy = proxy

    def run(self) -> None:
        translated = translate_line_fallback(
            self.text, target_lang=self.target_lang, proxy=self.proxy
        )
        if translated:
            self.translated_ready.emit(self.text, translated)


class Controller(QObject):
    """Coordinates ADB state, subtitle loading, control panel, tray, and overlay."""

    def __init__(
        self,
        app: QApplication,
        config: AppConfig,
        panel: ControlPanelWindow,
        overlay: SubtitleOverlayWindow,
    ) -> None:
        super().__init__()
        self.app = app
        self.config = config
        self.panel = panel
        self.overlay = overlay
        self.sync_engine = SyncEngine()
        self.sync_engine.offset_ms = config.offset_ms

        self._latest_snapshot: Optional[PlaybackSnapshot] = None
        self._active_media_key: str = ""
        self._manual_video_id: Optional[str] = None
        self._active_workers: set[QThread] = set()
        self._tray: Optional[QSystemTrayIcon] = None
        self._translation_cache: dict[str, str] = {}
        self._translating_text: str = ""
        self._last_primary_text: str = ""

        self._setup_tray()
        self._connect_signals()

        self.adb_thread = AdbPollThread(config)
        self.adb_thread.snapshot_ready.connect(self._on_snapshot)
        self.adb_thread.start()

        self.tick_timer = QTimer(self)
        self.tick_timer.setInterval(100)
        self.tick_timer.timeout.connect(self._on_tick)
        self.tick_timer.start()

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(create_app_icon(), self)
        tray.setToolTip("YT Float Sub · 安卓 YouTube 悬浮字幕")

        menu = QMenu()
        act_panel = QAction("打开主控制面板", menu)
        act_panel.triggered.connect(self.show_panel)
        menu.addAction(act_panel)

        act_toggle = QAction("显示 / 隐藏悬浮字幕", menu)
        act_toggle.triggered.connect(self.toggle_overlay)
        menu.addAction(act_toggle)

        menu.addSeparator()

        act_quit = QAction("退出程序", menu)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_quit)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray
        self.panel.set_minimize_to_tray(True)

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.show_panel()

    def _connect_signals(self) -> None:
        # Panel -> Controller
        self.panel.refresh_connection_requested.connect(self._on_refresh_connection)
        self.panel.wireless_connect_requested.connect(self._on_wireless_connect)
        self.panel.toggle_overlay_requested.connect(self.toggle_overlay)
        self.panel.reset_overlay_position_requested.connect(self._on_reset_overlay_pos)
        self.panel.manual_url_submitted.connect(self._on_manual_url)
        self.panel.offset_changed.connect(self._on_offset_changed)
        self.panel.font_size_changed.connect(self._on_font_size_changed_from_panel)
        self.panel.opacity_changed.connect(self._on_opacity_changed_from_panel)
        self.panel.bilingual_toggled.connect(self._on_bilingual_toggled)
        self.panel.always_on_top_toggled.connect(self._on_always_on_top_toggled)
        self.panel.lock_toggled.connect(self._on_lock_toggled)
        self.panel.settings_applied.connect(self._on_settings_applied)

        # Overlay -> Controller
        self.overlay.manual_url_submitted.connect(self._on_manual_url)
        self.overlay.offset_changed.connect(self._on_offset_changed)
        self.overlay.bilingual_toggled.connect(self._on_bilingual_toggled)
        self.overlay.font_size_changed.connect(self._on_font_size_changed_from_overlay)
        self.overlay.opacity_changed.connect(self._on_opacity_changed_from_overlay)
        self.overlay.lock_toggled.connect(self._on_lock_toggled)
        self.overlay.always_on_top_toggled.connect(self._on_always_on_top_toggled)
        self.overlay.open_panel_requested.connect(self.show_panel)
        self.overlay.hide_requested.connect(self.hide_overlay)
        self.overlay.quit_requested.connect(self.quit_app)
        self.overlay.refresh_requested.connect(self._reload_current_subtitles)

    def show_panel(self) -> None:
        self.panel.show()
        self.panel.raise_()
        self.panel.activateWindow()

    def toggle_overlay(self) -> None:
        if self.overlay.isVisible():
            self.hide_overlay()
        else:
            self.overlay.show()
            self.overlay.raise_()
            self.panel.update_overlay_visible(True)

    def hide_overlay(self) -> None:
        self.overlay.hide()
        self.panel.update_overlay_visible(False)

    def quit_app(self) -> None:
        self.panel.set_minimize_to_tray(False)
        self.shutdown()
        self.overlay.close()
        self.panel.close()
        self.app.quit()

    def _track_worker(self, worker: QThread) -> None:
        self._active_workers.add(worker)

        def _cleanup() -> None:
            self._active_workers.discard(worker)
            worker.deleteLater()

        worker.finished.connect(_cleanup)

    def shutdown(self) -> None:
        self.tick_timer.stop()
        self.adb_thread.stop()
        self.adb_thread.wait(2000)
        for worker in list(self._active_workers):
            worker.wait(1000)
        if self._tray is not None:
            self._tray.hide()

    # --- ADB & playback callbacks ---

    def _on_refresh_connection(self) -> None:
        self.adb_thread.trigger_immediate_poll()

    def _on_wireless_connect(self, address: str) -> None:
        worker = WirelessConnectThread(self.config.adb_path, address)
        worker.finished_connect.connect(self._on_wireless_finished)
        self._track_worker(worker)
        worker.start()

    def _on_wireless_finished(self, ok: bool, message: str) -> None:
        self.panel.show_wireless_result(ok, message)
        if ok:
            self.adb_thread.trigger_immediate_poll()

    def _on_snapshot(
        self, snapshot: Optional[PlaybackSnapshot], status: DeviceStatus
    ) -> None:
        self._latest_snapshot = snapshot
        self.panel.update_device_status(status, snapshot)
        self.overlay.set_connection_indicator(status.level, status.summary)

        if not status.connected:
            self.overlay.set_status_text(status.summary)
            return

        if snapshot is None:
            self.overlay.set_status_text(f"{status.summary} · 等待手机打开 YouTube")
            return

        if not self._manual_video_id and snapshot.title:
            if snapshot.media_key != self._active_media_key:
                self._active_media_key = snapshot.media_key
                self._start_subtitle_load(
                    title=snapshot.title,
                    artist=snapshot.artist,
                )

    def _on_tick(self) -> None:
        snap = self._latest_snapshot
        if snap is None:
            return
        pos_ms = snap.estimated_position_ms()
        self.overlay.set_playback_time(pos_ms, snap.is_playing)
        self.panel.update_playback_time(pos_ms, snap.is_playing)
        if self.sync_engine.primary is not None:
            primary_text, secondary_text = self.sync_engine.get_subtitles_at(pos_ms)
            self._last_primary_text = primary_text
            if (
                not secondary_text
                and primary_text
                and self.config.show_bilingual
                and self.config.secondary_lang
                and self.config.secondary_lang.lower() != "none"
                and self.sync_engine.secondary is None
            ):
                cached = self._translation_cache.get(primary_text)
                if cached is not None:
                    secondary_text = cached
                elif primary_text != self._translating_text:
                    self._translating_text = primary_text
                    worker = LineTranslateThread(
                        primary_text,
                        target_lang=self.config.secondary_lang,
                        proxy=self.config.proxy,
                    )
                    worker.translated_ready.connect(self._on_line_translated)
                    self._track_worker(worker)
                    worker.start()
            self.overlay.set_subtitles(primary_text, secondary_text)

    def _on_line_translated(self, original: str, translated: str) -> None:
        if len(self._translation_cache) > 500:
            self._translation_cache.clear()
        self._translation_cache[original] = translated
        if original == self._last_primary_text and self.config.show_bilingual:
            self.overlay.set_subtitles(original, translated)

    # --- Subtitle loading ---

    def _start_subtitle_load(
        self,
        title: str = "",
        artist: str = "",
        explicit_video_id: Optional[str] = None,
    ) -> None:
        self.sync_engine.clear()
        label = explicit_video_id or title or "未知视频"
        msg = f"正在匹配并加载字幕: {label[:40]}..."
        self.overlay.set_status_text(msg)
        self.overlay.set_subtitles("正在匹配并加载 YouTube 字幕...", "")
        self.panel.update_subtitle_status(msg)

        loader = SubtitleLoadThread(
            config=self.config,
            title=title,
            artist=artist,
            explicit_video_id=explicit_video_id,
        )
        loader.finished_load.connect(self._on_subtitles_loaded)
        self._track_worker(loader)
        loader.start()

    def _on_subtitles_loaded(self, result: SubtitleFetchResult) -> None:
        if result.primary is None:
            self.overlay.set_status_text(result.message)
            self.overlay.set_subtitles(result.message, "")
            self.panel.update_subtitle_status(result.message)
            return

        self.sync_engine.load_tracks(
            video_id=result.video_id,
            video_title=result.video_title,
            primary=result.primary,
            secondary=result.secondary,
        )
        short_title = (
            result.video_title[:40] + "…"
            if len(result.video_title) > 40
            else result.video_title
        )
        self.overlay.set_status_text(f"{short_title} · {result.message}")
        self.panel.update_subtitle_status(result.message, video_title=result.video_title)

    # --- Settings synchronization ---

    def _on_manual_url(self, raw_text: str) -> None:
        if not raw_text:
            self._manual_video_id = None
            self._active_media_key = ""
            self.overlay.set_status_text("已恢复自动匹配模式")
            self.panel.update_subtitle_status("已恢复自动匹配模式")
            self.adb_thread.trigger_immediate_poll()
            return

        vid = extract_video_id(raw_text)
        if not vid:
            msg = "无法识别该 YouTube 链接或 Video ID"
            self.overlay.set_status_text(msg)
            self.panel.update_subtitle_status(msg)
            return

        self._manual_video_id = vid
        self._start_subtitle_load(explicit_video_id=vid)

    def _on_offset_changed(self, offset_ms: int) -> None:
        self.config.offset_ms = offset_ms
        self.sync_engine.offset_ms = offset_ms
        self.panel.update_offset_display(offset_ms)
        self.config.save()

    def _on_font_size_changed_from_panel(self, size: int) -> None:
        self.overlay.apply_font_size(size)

    def _on_font_size_changed_from_overlay(self, _size: int) -> None:
        self.panel.sync_from_config(self.config)

    def _on_opacity_changed_from_panel(self, opacity: float) -> None:
        self.overlay.apply_opacity(opacity)

    def _on_opacity_changed_from_overlay(self, _opacity: float) -> None:
        self.panel.sync_from_config(self.config)

    def _on_bilingual_toggled(self, enabled: bool) -> None:
        self.overlay.apply_bilingual(enabled)
        self.panel.sync_from_config(self.config)
        if enabled and self.sync_engine.video_id and self.sync_engine.secondary is None:
            self._reload_current_subtitles()

    def _on_always_on_top_toggled(self, enabled: bool) -> None:
        self.overlay.apply_always_on_top(enabled)
        self.panel.sync_from_config(self.config)

    def _on_lock_toggled(self, locked: bool) -> None:
        self.overlay.apply_locked(locked)
        self.panel.sync_from_config(self.config)

    def _on_reset_overlay_pos(self) -> None:
        self.overlay.reset_position()
        if not self.overlay.isVisible():
            self.toggle_overlay()

    def _on_settings_applied(
        self, primary_lang: str, secondary_lang: str, proxy: str, adb_path: str
    ) -> None:
        lang_or_proxy_changed = (
            primary_lang != self.config.primary_lang
            or secondary_lang != self.config.secondary_lang
            or proxy != self.config.proxy
        )
        adb_changed = adb_path != self.config.adb_path

        self.config.primary_lang = primary_lang
        self.config.secondary_lang = secondary_lang
        self.config.proxy = proxy
        self.config.adb_path = adb_path
        self.config.save()

        if adb_changed:
            self.adb_thread.update_adb_path(adb_path)
        if lang_or_proxy_changed:
            self._reload_current_subtitles()
        self.panel.update_subtitle_status("设置已保存并生效")

    def _reload_current_subtitles(self) -> None:
        if self._manual_video_id:
            self._start_subtitle_load(explicit_video_id=self._manual_video_id)
        elif self._latest_snapshot and self._latest_snapshot.title:
            self._start_subtitle_load(
                title=self._latest_snapshot.title,
                artist=self._latest_snapshot.artist,
            )


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("yt-float-sub")
    app.setWindowIcon(create_app_icon())
    app.setQuitOnLastWindowClosed(False)

    config = AppConfig.load()
    panel = ControlPanelWindow(config)
    overlay = SubtitleOverlayWindow(config)
    controller = Controller(app, config, panel, overlay)
    app.aboutToQuit.connect(controller.shutdown)

    panel.show()
    overlay.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
