"""Main application entry point tying ADB polling, subtitle fetching, and UI together."""

from __future__ import annotations

import sys
import time
from typing import Optional

from PySide6.QtCore import QObject, QThread, QTimer, Signal
from PySide6.QtWidgets import QApplication

from .adb_monitor import AdbMonitor, PlaybackSnapshot
from .config import AppConfig
from .overlay_ui import SubtitleOverlayWindow
from .sync_engine import SyncEngine
from .youtube_subs import (
    SubtitleFetchResult,
    extract_video_id,
    fetch_subtitles,
    search_youtube_video,
)


class AdbPollThread(QThread):
    """Background worker that polls Android YouTube playback state via ADB."""

    snapshot_ready = Signal(object, str)  # (Optional[PlaybackSnapshot], status_message)

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self._running = True
        self.monitor = AdbMonitor(
            adb_path=config.adb_path,
            serial=config.adb_serial,
            packages=config.youtube_packages,
        )

    def update_adb_path(self, path: str) -> None:
        self.monitor.adb_path = path

    def stop(self) -> None:
        self._running = False

    def run(self) -> None:
        while self._running:
            snapshot, status = self.monitor.poll_youtube()
            if not self._running:
                break
            self.snapshot_ready.emit(snapshot, status)
            sleep_total = max(0.4, float(self.config.poll_interval_sec))
            end_at = time.monotonic() + sleep_total
            while self._running and time.monotonic() < end_at:
                time.sleep(0.1)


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
                    message="未找到匹配的 YouTube 视频（可右键手动粘贴链接）",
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


class Controller(QObject):
    """Coordinates ADB state, subtitle loading, and 100ms overlay updates."""

    def __init__(self, config: AppConfig, window: SubtitleOverlayWindow) -> None:
        super().__init__()
        self.config = config
        self.window = window
        self.sync_engine = SyncEngine()
        self.sync_engine.offset_ms = config.offset_ms

        self._latest_snapshot: Optional[PlaybackSnapshot] = None
        self._active_media_key: str = ""
        self._manual_video_id: Optional[str] = None
        self._loader: Optional[SubtitleLoadThread] = None

        # Wire UI signals
        self.window.manual_url_submitted.connect(self._on_manual_url)
        self.window.offset_changed.connect(self._on_offset_changed)
        self.window.bilingual_toggled.connect(self._on_bilingual_toggled)
        self.window.proxy_changed.connect(self._on_proxy_changed)
        self.window.adb_path_changed.connect(self._on_adb_path_changed)
        self.window.refresh_requested.connect(self._reload_current_subtitles)

        # ADB poller
        self.adb_thread = AdbPollThread(config)
        self.adb_thread.snapshot_ready.connect(self._on_snapshot)
        self.adb_thread.start()

        # 100ms UI sync timer
        self.tick_timer = QTimer(self)
        self.tick_timer.setInterval(100)
        self.tick_timer.timeout.connect(self._on_tick)
        self.tick_timer.start()

    def shutdown(self) -> None:
        self.tick_timer.stop()
        self.adb_thread.stop()
        self.adb_thread.wait(2000)

    def _on_snapshot(self, snapshot: Optional[PlaybackSnapshot], status: str) -> None:
        self._latest_snapshot = snapshot
        if snapshot is None:
            self.window.set_status_text(status)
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
        self.window.set_playback_time(pos_ms, snap.is_playing)
        if self.sync_engine.primary is not None:
            primary_text, secondary_text = self.sync_engine.get_subtitles_at(pos_ms)
            self.window.set_subtitles(primary_text, secondary_text)

    def _start_subtitle_load(
        self,
        title: str = "",
        artist: str = "",
        explicit_video_id: Optional[str] = None,
    ) -> None:
        self.sync_engine.clear()
        label = explicit_video_id or title or "未知视频"
        self.window.set_status_text(f"正在加载字幕: {label[:42]}...")
        self.window.set_subtitles("正在匹配并加载 YouTube 字幕...", "")

        loader = SubtitleLoadThread(
            config=self.config,
            title=title,
            artist=artist,
            explicit_video_id=explicit_video_id,
        )
        loader.finished_load.connect(self._on_subtitles_loaded)
        self._loader = loader
        loader.start()

    def _on_subtitles_loaded(self, result: SubtitleFetchResult) -> None:
        if result.primary is None:
            self.window.set_status_text(result.message)
            self.window.set_subtitles(result.message, "")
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
        self.window.set_status_text(f"{short_title} · {result.message}")

    def _on_manual_url(self, raw_text: str) -> None:
        if not raw_text:
            self._manual_video_id = None
            self._active_media_key = ""
            self.window.set_status_text("已恢复自动匹配模式")
            return

        vid = extract_video_id(raw_text)
        if not vid:
            self.window.set_status_text("无法识别该 YouTube 链接或 Video ID")
            return

        self._manual_video_id = vid
        self._start_subtitle_load(explicit_video_id=vid)

    def _on_offset_changed(self, offset_ms: int) -> None:
        self.sync_engine.offset_ms = offset_ms

    def _on_bilingual_toggled(self, enabled: bool) -> None:
        if enabled and self.sync_engine.video_id and self.sync_engine.secondary is None:
            self._reload_current_subtitles()

    def _on_proxy_changed(self, _proxy: str) -> None:
        self._reload_current_subtitles()

    def _on_adb_path_changed(self, path: str) -> None:
        self.adb_thread.update_adb_path(path)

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

    config = AppConfig.load()
    window = SubtitleOverlayWindow(config)
    controller = Controller(config, window)
    app.aboutToQuit.connect(controller.shutdown)

    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
