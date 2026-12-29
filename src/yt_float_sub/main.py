"""Main application entry point tying ADB polling, 3-view panel, tray, translation, and overlay together."""

from __future__ import annotations

import sys
import time
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, QThread, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .adb_monitor import AdbMonitor, DeviceStatus, PlaybackSnapshot
from .config import AppConfig
from .control_panel import ControlPanelWindow, create_app_icon
from .ferroling_client import FerroLingClient
from .music_lyrics import fetch_music_lyrics
from .overlay_ui import SubtitleOverlayWindow
from .sync_engine import SubtitleCue, SyncEngine
from .youtube_subs import (
    SubtitleFetchResult,
    extract_video_id,
    fetch_subtitles,
    search_youtube_video,
    translate_batch,
)


class AdbPollThread(QThread):
    """Background worker that polls all Android media sessions via ADB."""

    sessions_ready = Signal(object, object)  # (List[PlaybackSnapshot], DeviceStatus)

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

    def remember_wireless_serial(self, address: str) -> None:
        self.monitor.remember_wireless_serial(address)
        self._poll_now = True

    def trigger_immediate_poll(self) -> None:
        self._poll_now = True

    def stop(self) -> None:
        self._running = False

    def run(self) -> None:
        while self._running:
            self._poll_now = False
            sessions, status = self.monitor.poll_sessions()
            if not self._running:
                break
            self.sessions_ready.emit(sessions, status)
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


class MediaKeyThread(QThread):
    """Background worker to send Android media play/pause keyevents via ADB."""

    finished_key = Signal(bool, str)

    def __init__(
        self, adb_path: str, serial: str, action: str, target_package: str = ""
    ) -> None:
        super().__init__()
        self.adb_path = adb_path
        self.serial = serial
        self.action = action  # "pause" | "play"
        self.target_package = target_package

    def run(self) -> None:
        monitor = AdbMonitor(adb_path=self.adb_path, serial=self.serial)
        if self.target_package and self.action == "play":
            monitor.send_media_pause(serial_override=self.serial)
            monitor.bring_app_to_front(self.target_package, serial_override=self.serial)
            time.sleep(0.45)
        if self.action == "pause":
            ok, msg = monitor.send_media_pause(serial_override=self.serial)
        else:
            ok, msg = monitor.send_media_play(serial_override=self.serial)
        self.finished_key.emit(ok, msg)


class SeekYoutubeThread(QThread):
    """Background worker to jump YouTube Android app to a clicked cue timestamp."""

    finished_seek = Signal(bool, str)

    def __init__(
        self, adb_path: str, serial: str, video_id: str, seconds: int, package: str
    ) -> None:
        super().__init__()
        self.adb_path = adb_path
        self.serial = serial
        self.video_id = video_id
        self.seconds = seconds
        self.package = package

    def run(self) -> None:
        monitor = AdbMonitor(adb_path=self.adb_path, serial=self.serial)
        ok, msg = monitor.seek_youtube(
            video_id=self.video_id,
            seconds=self.seconds,
            package=self.package,
            serial_override=self.serial,
        )
        self.finished_seek.emit(ok, msg)


class SubtitleLoadThread(QThread):
    """Background worker that resolves video/song and downloads synced subtitles or LRC lyrics."""

    finished_load = Signal(int, object)  # (request_id, SubtitleFetchResult)

    def __init__(
        self,
        config: AppConfig,
        request_id: int = 0,
        title: str = "",
        artist: str = "",
        source_type: str = "youtube",
        explicit_video_id: Optional[str] = None,
    ) -> None:
        super().__init__()
        self.config = config
        self.request_id = request_id
        self.title = title
        self.artist = artist
        self.source_type = source_type
        self.explicit_video_id = explicit_video_id

    def run(self) -> None:
        if not self.explicit_video_id and self.source_type in ("netease", "spotify"):
            result = fetch_music_lyrics(
                title=self.title,
                artist=self.artist,
                source_type=self.source_type,
                show_bilingual=self.config.show_bilingual,
                proxy=self.config.proxy,
            )
            self.finished_load.emit(self.request_id, result)
            return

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
                    self.request_id,
                    SubtitleFetchResult(
                        video_id="",
                        video_title=self.title,
                        primary=None,
                        secondary=None,
                        message=f"搜索匹配视频失败: {exc}",
                    ),
                )
                return

        if not video_id:
            self.finished_load.emit(
                self.request_id,
                SubtitleFetchResult(
                    video_id="",
                    video_title=self.title,
                    primary=None,
                    secondary=None,
                    message="未找到匹配的 YouTube 视频（可点击底部「手动链接」输入）",
                ),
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
        self.finished_load.emit(self.request_id, result)


class BatchTranslateThread(QThread):
    """Translates a list of (cue_index, text) items in chunks and emits progressive updates."""

    chunk_translated = Signal(str, object)  # (video_id, Dict[int, str])
    progress_updated = Signal(int, int)  # (done_count, total_count)

    def __init__(
        self,
        video_id: str,
        items: List[Tuple[int, str]],
        target_lang: str,
        proxy: str = "",
        batch_size: int = 20,
    ) -> None:
        super().__init__()
        self.video_id = video_id
        self.items = items
        self.target_lang = target_lang
        self.proxy = proxy
        self.batch_size = max(1, batch_size)
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        total = len(self.items)
        done = 0
        for start in range(0, total, self.batch_size):
            if self._cancelled:
                break
            chunk = self.items[start : start + self.batch_size]
            texts = [t for _, t in chunk]
            translated = translate_batch(
                texts, target_lang=self.target_lang, proxy=self.proxy
            )
            updates: Dict[int, str] = {}
            for (idx, _), tr in zip(chunk, translated):
                if tr:
                    updates[idx] = tr
            done += len(chunk)
            if updates and not self._cancelled:
                self.chunk_translated.emit(self.video_id, updates)
            self.progress_updated.emit(done, total)
            if start + self.batch_size < total and not self._cancelled:
                time.sleep(0.15)


class Controller(QObject):
    """Coordinates FerroLing Wi-Fi / ADB state, subtitle loading, batch translation, panel, tray, and overlay."""

    ferroling_sessions_signal = Signal(object, object)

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
        self._latest_sessions: List[PlaybackSnapshot] = []
        self._selected_package: str = ""  # "" = auto follow
        self._latest_status: Optional[DeviceStatus] = None
        self._pending_reconnect_recovery: bool = False
        self._active_media_key: str = ""
        self._loading_media_key: str = ""
        self._subtitle_load_seq: int = 0
        self._manual_video_id: Optional[str] = None
        self._active_workers: set[QThread] = set()
        self._full_translate_worker: Optional[BatchTranslateThread] = None
        self._tray: Optional[QSystemTrayIcon] = None

        self._index_translations: Dict[int, str] = {}
        self._pending_indices: set[int] = set()
        self._last_active_idx: int = -1

        self._setup_tray()
        self._connect_signals()

        self.ferroling_sessions_signal.connect(self._on_ferroling_sessions)
        self.ferroling_client = FerroLingClient(
            packages=config.youtube_packages,
            manual_host=config.ferroling_host,
            on_update=lambda sessions, status: self.ferroling_sessions_signal.emit(
                sessions, status
            ),
        )
        if config.connection_mode in ("auto", "ferroling"):
            self.ferroling_client.start()

        self.adb_thread = AdbPollThread(config)
        self.adb_thread.sessions_ready.connect(self._on_adb_sessions)
        self.adb_thread.start()

        self.tick_timer = QTimer(self)
        self.tick_timer.setInterval(100)
        self.tick_timer.timeout.connect(self._on_tick)
        self.tick_timer.start()

    def _track_worker(self, worker: QThread) -> None:
        self._active_workers.add(worker)

        def _cleanup() -> None:
            self._active_workers.discard(worker)
            worker.deleteLater()

        worker.finished.connect(_cleanup)

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(create_app_icon(), self)
        tray.setToolTip("YT Float Sub · 安卓 YouTube 悬浮字幕")

        menu = QMenu()
        act_panel = QAction("打开主界面", menu)
        act_panel.triggered.connect(self.show_panel)
        menu.addAction(act_panel)

        act_toggle = QAction("显示 / 隐藏悬浮字幕", menu)
        act_toggle.triggered.connect(self.toggle_overlay)
        menu.addAction(act_toggle)

        act_resume = QAction("显示字幕并继续播放手机", menu)
        act_resume.triggered.connect(self.show_overlay_and_resume)
        menu.addAction(act_resume)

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
        # Main Panel -> Controller
        self.panel.refresh_connection_requested.connect(self._on_refresh_connection)
        self.panel.toggle_overlay_requested.connect(self.toggle_overlay)
        self.panel.toggle_phone_play_pause_requested.connect(self._on_toggle_phone_play_pause)
        self.panel.manual_url_submitted.connect(self._on_manual_url)
        self.panel.offset_changed.connect(self._on_offset_changed)
        self.panel.seek_cue_requested.connect(self._on_seek_cue)
        self.panel.player_selected.connect(self._on_player_selected)

        # Transcript View -> Controller
        self.panel.transcript_view.translate_full_requested.connect(self._on_toggle_full_translate)

        # Settings View -> Controller
        sv = self.panel.settings_view
        sv.appearance_changed.connect(self._on_appearance_changed)
        sv.always_on_top_toggled.connect(self._on_always_on_top_toggled)
        sv.lock_toggled.connect(self._on_lock_toggled)
        sv.bilingual_toggled.connect(self._on_bilingual_toggled)
        sv.reset_overlay_position_requested.connect(self._on_reset_overlay_pos)
        sv.wireless_connect_requested.connect(self._on_wireless_connect)
        sv.network_lang_applied.connect(self._on_settings_applied)

        # Overlay -> Controller
        self.overlay.font_size_changed.connect(self._on_font_size_changed_from_overlay)
        self.overlay.right_click_play_pause_requested.connect(
            self._on_overlay_right_click_play_pause
        )
        self.overlay.middle_click_bilingual_toggled.connect(
            self._on_overlay_middle_click_bilingual
        )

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

    def show_overlay_and_resume(self) -> None:
        if not self.overlay.isVisible():
            self.overlay.show()
            self.overlay.raise_()
            self.panel.update_overlay_visible(True)
        self._send_phone_media_action("play")

    def quit_app(self) -> None:
        self.panel.set_minimize_to_tray(False)
        self.shutdown()
        self.overlay.close()
        self.panel.close()
        self.app.quit()

    def shutdown(self) -> None:
        self.tick_timer.stop()
        self._stop_full_translate()
        self.config.save()
        self.ferroling_client.stop()
        self.adb_thread.stop()
        self.adb_thread.wait(2000)
        for worker in list(self._active_workers):
            if isinstance(worker, BatchTranslateThread):
                worker.cancel()
            worker.wait(1000)
        if self._tray is not None:
            self._tray.hide()

    # --- ADB & playback callbacks ---

    def _using_ferroling(self) -> bool:
        return (
            self.config.connection_mode in ("auto", "ferroling")
            and self.ferroling_client.is_connected
        )

    def _send_phone_media_action(self, action: str) -> None:
        pkg = self._selected_package or (
            self._latest_snapshot.package if self._latest_snapshot else ""
        )
        if self._using_ferroling():
            self.ferroling_client.send_command(action, package=pkg)
            return
        # Under ADB, if switching to paused YouTube while another app is playing, jump directly to its timestamp
        top_pkg = self._latest_sessions[0].package if self._latest_sessions else ""
        need_front_pkg = pkg if (pkg and pkg != top_pkg) else ""
        if (
            action == "play"
            and need_front_pkg
            and self._latest_snapshot is not None
            and self._latest_snapshot.source_type == "youtube"
            and self.sync_engine.video_id
            and not self.sync_engine.video_id.startswith("music:")
        ):
            self._on_seek_cue(self._latest_snapshot.estimated_position_ms())
            return

        serial = self._latest_status.serial if self._latest_status else self.config.adb_serial
        worker = MediaKeyThread(
            self.config.adb_path, serial, action, target_package=need_front_pkg
        )
        worker.finished_key.connect(lambda _ok, _msg: self.adb_thread.trigger_immediate_poll())
        self._track_worker(worker)
        worker.start()

    def _on_overlay_right_click_play_pause(self) -> None:
        if not self.config.right_click_pauses_phone:
            return
        if self._latest_snapshot is not None and self._latest_snapshot.is_playing:
            self._send_phone_media_action("pause")
        else:
            self._send_phone_media_action("play")

    def _on_toggle_phone_play_pause(self) -> None:
        if self._latest_snapshot is not None and self._latest_snapshot.is_playing:
            self._send_phone_media_action("pause")
        else:
            self._send_phone_media_action("play")

    def _on_seek_cue(self, start_ms: int) -> None:
        # Native millisecond seekTo works for ALL players (YouTube / NetEase / Spotify) via FerroLing!
        if self._using_ferroling():
            pkg = self._latest_snapshot.package if self._latest_snapshot else ""
            self.ferroling_client.send_command("seek", package=pkg, position_ms=start_ms)
            return

        vid = self.sync_engine.video_id
        if not vid or vid.startswith("music:"):
            self.panel.update_subtitle_status("ADB 模式下仅 YouTube 支持跳转；连接「飞灵小灵」后支持全平台点击跳转")
            return
        serial = self._latest_status.serial if self._latest_status else self.config.adb_serial
        pkg = (
            self._latest_snapshot.package
            if self._latest_snapshot and self._latest_snapshot.source_type == "youtube"
            else "com.google.android.youtube"
        )
        worker = SeekYoutubeThread(
            adb_path=self.config.adb_path,
            serial=serial,
            video_id=vid,
            seconds=max(0, start_ms // 1000),
            package=pkg,
        )
        worker.finished_seek.connect(self._on_seek_finished)
        self._track_worker(worker)
        worker.start()

    def _on_seek_finished(self, ok: bool, msg: str) -> None:
        if ok:
            self.adb_thread.trigger_immediate_poll()
        else:
            self.panel.update_subtitle_status(f"跳转失败: {msg}")

    def _on_refresh_connection(self) -> None:
        if self.config.connection_mode in ("auto", "ferroling"):
            self.ferroling_client.reconnect(clear_discovered=True)
        self.adb_thread.trigger_immediate_poll()
        if self.sync_engine.primary is None and not self._loading_media_key:
            self._reload_current_subtitles()

    def _on_wireless_connect(self, address: str) -> None:
        worker = WirelessConnectThread(self.config.adb_path, address)
        worker.finished_connect.connect(
            lambda ok, message, addr=address: self._on_wireless_finished(ok, message, addr)
        )
        self._track_worker(worker)
        worker.start()

    def _on_wireless_finished(self, ok: bool, message: str, address: str = "") -> None:
        self.panel.show_wireless_result(ok, message)
        if ok:
            if address:
                self.adb_thread.remember_wireless_serial(address)
            self.adb_thread.trigger_immediate_poll()

    def _on_overlay_middle_click_bilingual(self) -> None:
        new_val = not self.config.show_bilingual
        self._on_bilingual_toggled(new_val)
        self.panel.sync_from_config(self.config)

    def _on_player_selected(self, package: str) -> None:
        self._selected_package = package
        self._manual_video_id = None
        if self._latest_status is not None:
            self._apply_sessions(self._latest_sessions, self._latest_status)

    def _pick_active_session(
        self, sessions: List[PlaybackSnapshot]
    ) -> Optional[PlaybackSnapshot]:
        if not sessions:
            return None
        if self._selected_package:
            for s in sessions:
                if s.package == self._selected_package:
                    return s
        return sessions[0]

    def _on_ferroling_sessions(
        self, sessions: List[PlaybackSnapshot], status: DeviceStatus
    ) -> None:
        if self.config.connection_mode == "adb":
            return
        if status.connected or self.config.connection_mode == "ferroling":
            self._latest_sessions = list(sessions)
            self._latest_status = status
            self._apply_sessions(self._latest_sessions, status)
        else:
            # In "auto" mode, clear stale FerroLing snapshot immediately and wake ADB fallback
            if self._latest_status is not None and self._latest_status.serial.startswith("ferroling:"):
                self._latest_sessions = []
                self._latest_status = status
                self._apply_sessions([], status)
            self.adb_thread.trigger_immediate_poll()

    def _on_adb_sessions(
        self, sessions: List[PlaybackSnapshot], status: DeviceStatus
    ) -> None:
        if self.config.connection_mode == "ferroling":
            return
        if self._using_ferroling():
            return
        self._latest_sessions = list(sessions)
        self._latest_status = status
        self._apply_sessions(self._latest_sessions, status)

    def _apply_sessions(
        self, sessions: List[PlaybackSnapshot], status: DeviceStatus
    ) -> None:
        snapshot = self._pick_active_session(sessions)
        self._latest_snapshot = snapshot
        self.panel.update_device_status(status, snapshot, all_sessions=sessions)

        if not status.connected:
            self._pending_reconnect_recovery = True
            return

        if snapshot is None:
            return

        reconnected = self._pending_reconnect_recovery
        self._pending_reconnect_recovery = False

        if self._manual_video_id:
            if (
                reconnected
                and self.sync_engine.primary is None
                and not self._loading_media_key
            ):
                self._start_subtitle_load(explicit_video_id=self._manual_video_id)
        elif snapshot.title:
            media_changed = snapshot.media_key != self._active_media_key
            needs_retry = (
                reconnected
                and self.sync_engine.primary is None
                and self._loading_media_key != snapshot.media_key
            )
            if media_changed or needs_retry:
                self._active_media_key = snapshot.media_key
                self._start_subtitle_load(
                    title=snapshot.title,
                    artist=snapshot.artist,
                    source_type=snapshot.source_type,
                    media_key=snapshot.media_key,
                )

        if reconnected and self.sync_engine.primary is not None:
            self._on_tick()

    def _push_active_subtitles_to_views(self, idx: int) -> None:
        if self.sync_engine.primary is None or idx < 0:
            self.overlay.set_subtitles("", "")
            return
        cues = self.sync_engine.primary.cues
        if idx >= len(cues):
            return

        primary_text = cues[idx].text
        secondary_text = self._index_translations.get(idx, "")
        prev_text = cues[idx - 1].text if idx > 0 else ""
        next_text = cues[idx + 1].text if idx + 1 < len(cues) else ""

        self.overlay.set_subtitles(primary_text, secondary_text)
        self.panel.update_focus_subtitles(prev_text, primary_text, secondary_text, next_text)

    def _on_tick(self) -> None:
        snap = self._latest_snapshot
        if snap is None:
            return
        pos_ms = snap.estimated_position_ms()
        self.panel.update_playback_time(pos_ms, snap.is_playing)

        if self.sync_engine.primary is None:
            return

        idx = self.sync_engine.get_active_index_at(pos_ms)
        self._last_active_idx = idx
        if idx >= 0:
            self.panel.highlight_transcript_index(idx)
            if (
                idx not in self._index_translations
                and self.config.show_bilingual
                and self.config.secondary_lang
                and self.config.secondary_lang.lower() != "none"
            ):
                self._ensure_window_translated(idx)
            self._push_active_subtitles_to_views(idx)
        else:
            self.overlay.set_subtitles("", "")

    # --- Subtitle loading & translation ---

    def _start_subtitle_load(
        self,
        title: str = "",
        artist: str = "",
        source_type: str = "youtube",
        explicit_video_id: Optional[str] = None,
        media_key: str = "",
    ) -> None:
        self._subtitle_load_seq += 1
        req_id = self._subtitle_load_seq
        self._loading_media_key = media_key or explicit_video_id or title

        self._stop_full_translate()
        self.sync_engine.clear()
        self._index_translations.clear()
        self._pending_indices.clear()
        self.panel.load_transcript_cues([])

        label = explicit_video_id or title or "未知媒体"
        kind = "歌词" if source_type in ("netease", "spotify") else "字幕"
        msg = f"正在匹配并加载{kind}: {label[:40]}..."
        self.overlay.set_subtitles(f"正在加载{kind}...", "")
        self.panel.update_focus_subtitles("", f"正在加载{kind}...", "", "")
        self.panel.update_subtitle_status(msg)

        loader = SubtitleLoadThread(
            config=self.config,
            request_id=req_id,
            title=title,
            artist=artist,
            source_type=source_type,
            explicit_video_id=explicit_video_id,
        )
        loader.finished_load.connect(self._on_subtitles_loaded)
        self._track_worker(loader)
        loader.start()

    def _on_subtitles_loaded(self, request_id: int, result: SubtitleFetchResult) -> None:
        if request_id != self._subtitle_load_seq:
            return
        self._loading_media_key = ""

        if result.primary is None:
            self.overlay.set_subtitles(result.message, "")
            self.panel.update_focus_subtitles("", result.message, "", "")
            self.panel.update_subtitle_status(result.message)
            return

        self.sync_engine.load_tracks(
            video_id=result.video_id,
            video_title=result.video_title,
            primary=result.primary,
            secondary=result.secondary,
        )

        initial_map: Dict[int, str] = {}
        if result.secondary is not None:
            for idx, cue in enumerate(result.primary.cues):
                mid = (cue.start_ms + cue.end_ms) // 2
                sec_cue = result.secondary.cue_at(mid)
                if sec_cue and sec_cue.text:
                    initial_map[idx] = sec_cue.text

        self._index_translations = dict(initial_map)
        self._pending_indices.clear()

        self.panel.load_transcript_cues(result.primary.cues, initial_map)
        self.panel.update_subtitle_status(result.message, video_title=result.video_title)

        if (
            self.config.show_bilingual
            and self.config.secondary_lang
            and self.config.secondary_lang.lower() != "none"
            and not initial_map
        ):
            start_idx = 0
            if self._latest_snapshot is not None:
                cur_idx = self.sync_engine.get_active_index_at(
                    self._latest_snapshot.estimated_position_ms()
                )
                if cur_idx >= 0:
                    start_idx = cur_idx
            self._ensure_window_translated(start_idx)

        if self._latest_snapshot is not None:
            self._on_tick()

    def _ensure_window_translated(self, center_idx: int, lookahead: int = 20) -> None:
        if self.sync_engine.primary is None or not self.sync_engine.video_id:
            return
        cues = self.sync_engine.primary.cues
        start = max(0, center_idx - 2)
        end = min(len(cues), center_idx + lookahead)

        items: List[Tuple[int, str]] = []
        for idx in range(start, end):
            if idx not in self._index_translations and idx not in self._pending_indices:
                self._pending_indices.add(idx)
                items.append((idx, cues[idx].text))

        if not items:
            return

        worker = BatchTranslateThread(
            video_id=self.sync_engine.video_id,
            items=items,
            target_lang=self.config.secondary_lang,
            proxy=self.config.proxy,
            batch_size=20,
        )
        worker.chunk_translated.connect(self._on_chunk_translated)
        self._track_worker(worker)
        worker.start()

    def _on_toggle_full_translate(self) -> None:
        if self._full_translate_worker is not None and self._full_translate_worker.isRunning():
            self._stop_full_translate()
            return

        if self.sync_engine.primary is None or not self.sync_engine.video_id:
            self.panel.update_subtitle_status("请先等待视频字幕加载完成")
            return

        target_lang = self.config.secondary_lang
        if not target_lang or target_lang.lower() == "none":
            target_lang = "zh-Hans"

        cues: List[SubtitleCue] = self.sync_engine.primary.cues
        pivot = max(0, self._last_active_idx)
        ordered_indices = list(range(pivot, len(cues))) + list(range(0, pivot))
        items = [
            (idx, cues[idx].text)
            for idx in ordered_indices
            if idx not in self._index_translations
        ]
        if not items:
            self.panel.update_subtitle_status("全文字幕已全部翻译完成")
            return

        worker = BatchTranslateThread(
            video_id=self.sync_engine.video_id,
            items=items,
            target_lang=target_lang,
            proxy=self.config.proxy,
            batch_size=25,
        )
        worker.chunk_translated.connect(self._on_chunk_translated)
        worker.progress_updated.connect(self._on_full_translate_progress)
        worker.finished.connect(self._on_full_translate_finished)
        self._full_translate_worker = worker
        self._track_worker(worker)
        self.panel.set_full_translate_running(True, f"停止翻译 (0/{len(items)})")
        worker.start()

    def _stop_full_translate(self) -> None:
        if self._full_translate_worker is not None:
            self._full_translate_worker.cancel()
            self._full_translate_worker = None
        self.panel.set_full_translate_running(False)

    def _on_full_translate_progress(self, done: int, total: int) -> None:
        if self._full_translate_worker is not None:
            self.panel.set_full_translate_running(True, f"停止翻译 ({done}/{total})")

    def _on_full_translate_finished(self) -> None:
        self._full_translate_worker = None
        self.panel.set_full_translate_running(False)

    def _on_chunk_translated(self, video_id: str, updates: Dict[int, str]) -> None:
        if video_id != self.sync_engine.video_id:
            return
        for idx, text in updates.items():
            self._index_translations[idx] = text
            self._pending_indices.discard(idx)
        self.panel.update_transcript_translations(updates)

        if self._last_active_idx in updates:
            self._push_active_subtitles_to_views(self._last_active_idx)

    # --- Settings synchronization ---

    def _on_appearance_changed(self) -> None:
        self.overlay.apply_appearance()
        self.panel.apply_focus_styles()
        self.config.save()

    def _on_manual_url(self, raw_text: str) -> None:
        if not raw_text:
            self._manual_video_id = None
            self._active_media_key = ""
            self.panel.update_subtitle_status("已恢复自动匹配模式")
            self.adb_thread.trigger_immediate_poll()
            return

        vid = extract_video_id(raw_text)
        if not vid:
            self.panel.update_subtitle_status("无法识别该 YouTube 链接或 Video ID")
            return

        self._manual_video_id = vid
        self._start_subtitle_load(explicit_video_id=vid)

    def _on_offset_changed(self, offset_ms: int) -> None:
        self.config.offset_ms = offset_ms
        self.sync_engine.offset_ms = offset_ms
        self.panel.update_offset_display(offset_ms)
        self.config.save()

    def _on_font_size_changed_from_overlay(self, _size: int) -> None:
        self.panel.sync_from_config(self.config)
        self.config.save()

    def _on_bilingual_toggled(self, enabled: bool) -> None:
        self.overlay.apply_bilingual(enabled)
        self.panel.apply_focus_styles()
        self.config.save()
        if enabled and self._last_active_idx >= 0:
            self._ensure_window_translated(self._last_active_idx)

    def _on_always_on_top_toggled(self, enabled: bool) -> None:
        self.overlay.apply_always_on_top(enabled)
        self.config.save()

    def _on_lock_toggled(self, locked: bool) -> None:
        self.overlay.apply_locked(locked)
        self.config.save()

    def _on_reset_overlay_pos(self) -> None:
        self.overlay.reset_position()
        if not self.overlay.isVisible():
            self.toggle_overlay()

    def _on_settings_applied(
        self,
        primary_lang: str,
        secondary_lang: str,
        proxy: str,
        adb_path: str,
        conn_mode: str,
        ferroling_host: str,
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
        self.config.connection_mode = conn_mode
        self.config.ferroling_host = ferroling_host
        self.config.save()

        self.ferroling_client.set_manual_host(ferroling_host)
        if conn_mode in ("auto", "ferroling"):
            self.ferroling_client.start()
        else:
            self.ferroling_client.stop()

        if adb_changed:
            self.adb_thread.update_adb_path(adb_path)
        if lang_or_proxy_changed:
            self._reload_current_subtitles()
        self.panel.update_subtitle_status("连接、语言与网络设置已保存并生效")

    def _reload_current_subtitles(self) -> None:
        if self._manual_video_id:
            self._start_subtitle_load(explicit_video_id=self._manual_video_id)
        elif self._latest_snapshot and self._latest_snapshot.title:
            self._start_subtitle_load(
                title=self._latest_snapshot.title,
                artist=self._latest_snapshot.artist,
                source_type=self._latest_snapshot.source_type,
                media_key=self._latest_snapshot.media_key,
            )


SINGLE_INSTANCE_KEY = "yt-float-sub-single-instance-v1"


def _notify_existing_instance() -> bool:
    """If another instance is already running, ask it to show its panel and return True."""
    sock = QLocalSocket()
    sock.connectToServer(SINGLE_INSTANCE_KEY)
    if sock.waitForConnected(250):
        sock.write(b"SHOW\n")
        sock.flush()
        sock.waitForBytesWritten(250)
        sock.disconnectFromServer()
        return True
    return False


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("yt-float-sub")
    app.setWindowIcon(create_app_icon())
    app.setQuitOnLastWindowClosed(False)

    # Enforce single instance: focus existing window instead of spawning duplicate overlays
    if _notify_existing_instance():
        return 0

    QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    instance_server = QLocalServer(app)
    instance_server.listen(SINGLE_INSTANCE_KEY)

    config = AppConfig.load()
    panel = ControlPanelWindow(config)
    overlay = SubtitleOverlayWindow(config)
    controller = Controller(app, config, panel, overlay)
    app.aboutToQuit.connect(controller.shutdown)
    app.aboutToQuit.connect(instance_server.close)

    def _on_new_instance_connection() -> None:
        conn = instance_server.nextPendingConnection()
        if conn is not None:
            conn.readyRead.connect(lambda: (conn.readAll(), conn.close()))
            controller.show_panel()

    instance_server.newConnection.connect(_on_new_instance_connection)

    panel.show()
    overlay.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
