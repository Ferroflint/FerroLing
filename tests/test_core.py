"""Unit tests for ADB MediaSession parsing, video ID extraction, config, reconnection, and subtitle sync."""

import json
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from yt_float_sub.adb_monitor import (
    AdbMonitor,
    DeviceStatus,
    PlaybackSnapshot,
    STATE_PAUSED,
    STATE_PLAYING,
    parse_adb_devices_output,
    parse_media_session_dump,
)
from yt_float_sub.config import AppConfig
from yt_float_sub.ferroling_client import FerroLingClient, parse_ferroling_sessions_payload
from yt_float_sub.music_lyrics import parse_lrc
from yt_float_sub.sync_engine import (
    SubtitleCue,
    SubtitleTrack,
    SyncEngine,
    build_article_paragraphs,
)
from yt_float_sub.youtube_subs import extract_video_id


SAMPLE_DUMPSYS_PLAYING = """
MEDIA SESSION SERVICE (dumpsys media_session)

Sessions Stack - have 2 sessions:
    com.spotify.music/SpotifySession (userId=0)
      ownerPid=10234, ownerUid=10250, userId=0
      package=com.spotify.music
      active=false
      state=PlaybackState {state=2, position=45000, buffered position=0, speed=1.0, updated=123456}
      metadata: size=4, description=Some Song, Some Artist, Album
    com.google.android.youtube/YouTubeSession (userId=0)
      ownerPid=21980, ownerUid=10199, userId=0
      package=com.google.android.youtube
      active=true
      state=PlaybackState {state=PLAYING(3), position=65200, buffered position=120000, speed=1.25, updated=999999}
      metadata: size=5, description=How Transformers Work, 3Blue1Brown, null
"""

SAMPLE_DUMPSYS_PAUSED = """
Sessions Stack - have 1 sessions:
    com.google.android.youtube/YouTubeSession (userId=0)
      package=com.google.android.youtube
      active=true
      state=PlaybackState {state=2, position=12000, buffered position=50000, speed=1.0, updated=888888}
      metadata: size=5, description=Python Asyncio Deep Dive, Corey Schafer, null
"""


class TestAdbParser(unittest.TestCase):
    def test_parse_playing_session_and_interpolation(self) -> None:
        snap = parse_media_session_dump(SAMPLE_DUMPSYS_PLAYING, now_monotonic=100.0)
        self.assertIsNotNone(snap)
        assert snap is not None
        self.assertEqual(snap.package, "com.google.android.youtube")
        self.assertEqual(snap.title, "How Transformers Work")
        self.assertEqual(snap.artist, "3Blue1Brown")
        self.assertTrue(snap.is_playing)
        self.assertEqual(snap.state_code, STATE_PLAYING)
        self.assertEqual(snap.position_ms, 65200)
        self.assertAlmostEqual(snap.speed, 1.25)

        # 2 seconds later at 1.25x speed => +2500 ms
        self.assertEqual(snap.estimated_position_ms(now_monotonic=102.0), 67700)

    def test_parse_paused_session_does_not_advance(self) -> None:
        snap = parse_media_session_dump(SAMPLE_DUMPSYS_PAUSED, now_monotonic=50.0)
        self.assertIsNotNone(snap)
        assert snap is not None
        self.assertFalse(snap.is_playing)
        self.assertEqual(snap.state_code, STATE_PAUSED)
        self.assertEqual(snap.title, "Python Asyncio Deep Dive")
        self.assertEqual(snap.artist, "Corey Schafer")
        self.assertEqual(snap.estimated_position_ms(now_monotonic=60.0), 12000)

    def test_parse_adb_devices_l(self) -> None:
        raw = """List of devices attached
R3CT501ABCD            device usb:1-2 product:dm3q model:SM_S918B device:dm3q transport_id:1
192.168.1.88:5555      unauthorized transport_id:2
"""
        devices = parse_adb_devices_output(raw)
        self.assertEqual(len(devices), 2)
        self.assertEqual(devices[0], ("R3CT501ABCD", "device", "SM S918B"))
        self.assertEqual(devices[1], ("192.168.1.88:5555", "unauthorized", ""))

    def test_parse_real_android_with_tag_prefix(self) -> None:
        real_dump = """
  Sessions Stack - have 1 sessions:
    YouTube playerlib com.google.android.youtube/YouTube playerlib/5 (userId=0)
      ownerPid=831, ownerUid=10467, userId=0
      package=com.google.android.youtube
      active=true
      state=PlaybackState {state=PAUSED(2), position=2964190, buffered position=0, speed=1.0, updated=121480036, actions=8615}
      metadata: size=7, description=Change Your Brain: Neuroscientist Dr. Andrew Huberman | Rich Roll Podcast, Rich Roll, Rich Roll
"""
        snap = parse_media_session_dump(real_dump, now_monotonic=10.0)
        self.assertIsNotNone(snap)
        assert snap is not None
        self.assertEqual(snap.package, "com.google.android.youtube")
        self.assertEqual(
            snap.title,
            "Change Your Brain: Neuroscientist Dr. Andrew Huberman | Rich Roll Podcast",
        )
        self.assertEqual(snap.artist, "Rich Roll")
        self.assertEqual(snap.position_ms, 2964190)
        self.assertFalse(snap.is_playing)

    def test_parse_playing_advances_position_using_uptime(self) -> None:
        dump = """
YT_FLOAT_SUB_UPTIME_MS=122015880
  Sessions Stack - have 1 sessions:
    YouTube playerlib com.google.android.youtube/YouTube playerlib/5 (userId=0)
      package=com.google.android.youtube
      active=true
      state=PlaybackState {state=PLAYING(3), position=10000, speed=1.5, updated=122005880}
      metadata: size=5, description=Demo Video, Demo Channel, null
"""
        snap = parse_media_session_dump(dump, now_monotonic=10.0)
        self.assertIsNotNone(snap)
        assert snap is not None
        # (122015880 - 122005880) * 1.5 = 15000ms => 10000 + 15000 = 25000ms
        self.assertEqual(snap.position_ms, 25000)


class TestVideoIdExtraction(unittest.TestCase):
    def test_extract_various_formats(self) -> None:
        self.assertEqual(
            extract_video_id("https://www.youtube.com/watch?v=aircAruvnKk&t=10s"),
            "aircAruvnKk",
        )
        self.assertEqual(
            extract_video_id("https://youtu.be/aircAruvnKk?si=abc"),
            "aircAruvnKk",
        )
        self.assertEqual(
            extract_video_id("https://youtube.com/shorts/dQw4w9WgXcQ"),
            "dQw4w9WgXcQ",
        )
        self.assertEqual(extract_video_id("dQw4w9WgXcQ"), "dQw4w9WgXcQ")
        self.assertIsNone(extract_video_id("not a link"))


class TestSyncEngine(unittest.TestCase):
    def test_bilingual_lookup_and_offset(self) -> None:
        primary = SubtitleTrack(
            [
                SubtitleCue(1000, 3000, "Hello world"),
                SubtitleCue(3500, 6000, "Second line"),
            ],
            language="en",
        )
        secondary = SubtitleTrack(
            [
                SubtitleCue(1000, 3000, "你好世界"),
                SubtitleCue(3500, 6000, "第二行"),
            ],
            language="zh-Hans",
        )
        engine = SyncEngine()
        engine.load_tracks("vid123", "Demo", primary, secondary)

        self.assertEqual(engine.get_subtitles_at(500), ("", ""))
        self.assertEqual(engine.get_subtitles_at(1500), ("Hello world", "你好世界"))
        self.assertEqual(engine.get_subtitles_at(3200), ("", ""))
        self.assertEqual(engine.get_subtitles_at(4000), ("Second line", "第二行"))

        # Apply +500ms offset: 3200 + 500 = 3700 => Second line
        engine.offset_ms = 500
        self.assertEqual(engine.get_subtitles_at(3200), ("Second line", "第二行"))


class TestAppConfig(unittest.TestCase):
    def test_save_and_load_appearance_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.json"
            cfg = AppConfig(
                primary_color="#E2F8F5",
                secondary_color="#6EE7B7",
                line_spacing=12,
                bilingual_gap=14,
                text_opacity=0.8,
                right_click_pauses_phone=True,
            )
            cfg.save(cfg_path)
            loaded = AppConfig.load(cfg_path)
            self.assertEqual(loaded.primary_color, "#E2F8F5")
            self.assertEqual(loaded.secondary_color, "#6EE7B7")
            self.assertEqual(loaded.line_spacing, 12)
            self.assertEqual(loaded.bilingual_gap, 14)
            self.assertAlmostEqual(loaded.text_opacity, 0.8)
            self.assertTrue(loaded.right_click_pauses_phone)


class TestMusicLyrics(unittest.TestCase):
    def test_parse_lrc_multi_timestamps(self) -> None:
        sample = """[ti:Demo]
[00:10.50]First line
[00:15.20][00:30.00]Chorus line
"""
        track = parse_lrc(sample)
        self.assertIsNotNone(track)
        assert track is not None
        self.assertEqual(len(track), 3)
        self.assertEqual(track.cue_at(11000).text, "First line")
        self.assertEqual(track.cue_at(16000).text, "Chorus line")
        self.assertEqual(track.cue_at(31000).text, "Chorus line")

    def test_build_article_paragraphs(self) -> None:
        cues = [
            SubtitleCue(0, 1000, "Hello everyone,"),
            SubtitleCue(1100, 2000, "welcome to the podcast."),
            SubtitleCue(2100, 3000, "Today we talk about sleep."),
            SubtitleCue(8000, 9000, "Let's dive in."),
        ]
        trans = {0: "大家好，", 1: "欢迎来到播客。", 2: "今天聊睡眠。", 3: "我们开始吧。"}
        paras = build_article_paragraphs(cues, trans, max_cues_per_paragraph=6, pause_gap_ms=2500)
        self.assertEqual(len(paras), 2)
        self.assertIn("welcome to the podcast.", paras[0].primary)
        self.assertIn("今天聊睡眠。", paras[0].secondary)
        self.assertEqual(paras[1].primary, "Let's dive in.")
        self.assertEqual(paras[1].secondary, "我们开始吧。")

    def test_parse_ferroling_sessions_payload(self) -> None:
        payload = {
            "type": "sessions",
            "device": "PLZ110",
            "uptime_ms": 50000,
            "sessions": [
                {
                    "package": "com.netease.cloudmusic",
                    "title": "Yeh Yeh",
                    "artist": "Diana Krall",
                    "is_playing": True,
                    "state_code": 3,
                    "position_ms": 10000,
                    "speed": 1.0,
                    "updated_ms": 48000,
                }
            ],
        }
        dev, sessions = parse_ferroling_sessions_payload(payload, now_monotonic=1.0)
        self.assertEqual(dev, "PLZ110")
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0].source_type, "netease")
        # 10000 + (50000 - 48000) = 12000
        self.assertEqual(sessions[0].position_ms, 12000)


class TestReconnectionAndRecovery(unittest.TestCase):
    def test_ferroling_half_open_heartbeat_timeout_auto_reconnects(self) -> None:
        """Simulate Wi-Fi drop (server stops sending heartbeats without FIN) then recovers."""
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        port = srv.getsockname()[1]
        srv.listen(4)
        srv.settimeout(5.0)

        accepted_sockets = []
        stop_srv = threading.Event()
        second_connected = threading.Event()

        def _server() -> None:
            try:
                # Connection 1: send one snapshot, then go completely silent (half-open zombie!)
                c1, _ = srv.accept()
                accepted_sockets.append(c1)
                msg1 = json.dumps(
                    {
                        "type": "sessions",
                        "device": "Phone1",
                        "uptime_ms": 10000,
                        "sessions": [
                            {
                                "package": "com.google.android.youtube",
                                "title": "First Title",
                                "artist": "Author",
                                "is_playing": True,
                                "state_code": 3,
                                "position_ms": 5000,
                                "speed": 1.0,
                                "updated_ms": 10000,
                            }
                        ],
                    }
                ) + "\n"
                c1.sendall(msg1.encode("utf-8"))

                # Keep c1 open without sending FIN until client detects heartbeat timeout and reconnects!
                c2, _ = srv.accept()
                accepted_sockets.append(c2)
                second_connected.set()
                msg2 = json.dumps(
                    {
                        "type": "sessions",
                        "device": "Phone1",
                        "uptime_ms": 20000,
                        "sessions": [
                            {
                                "package": "com.google.android.youtube",
                                "title": "Recovered Title",
                                "artist": "Author",
                                "is_playing": True,
                                "state_code": 3,
                                "position_ms": 15000,
                                "speed": 1.0,
                                "updated_ms": 20000,
                            }
                        ],
                    }
                ) + "\n"
                c2.sendall(msg2.encode("utf-8"))
                stop_srv.wait(3.0)
            except Exception:
                pass
            finally:
                for s in accepted_sockets:
                    try:
                        s.close()
                    except Exception:
                        pass
                srv.close()

        t = threading.Thread(target=_server, daemon=True)
        t.start()

        events = []
        recovered_event = threading.Event()

        def _on_update(sessions, status) -> None:
            events.append((status.connected, [s.title for s in sessions]))
            if status.connected and any(s.title == "Recovered Title" for s in sessions):
                recovered_event.set()

        client = FerroLingClient(
            manual_host=f"127.0.0.1:{port}",
            port=port,
            on_update=_on_update,
            heartbeat_timeout_sec=0.45,
            recv_timeout_sec=0.1,
            connect_timeout_sec=1.0,
            reconnect_backoff_sec=0.1,
        )
        # Start only TCP loop to avoid binding shared UDP port in unit test
        client._running = True
        tcp_t = threading.Thread(target=client._tcp_client_loop, daemon=True)
        tcp_t.start()

        try:
            self.assertTrue(
                recovered_event.wait(timeout=3.5),
                f"Client did not detect half-open timeout and reconnect; events={events}",
            )
            self.assertTrue(second_connected.is_set())
            # Must have seen initial connect -> disconnect -> recovered connect
            states = [e[0] for e in events]
            self.assertIn(True, states)
            self.assertIn(False, states)
            self.assertEqual(events[-1], (True, ["Recovered Title"]))
        finally:
            client.stop()
            stop_srv.set()
            tcp_t.join(timeout=2.0)
            t.join(timeout=2.0)

    def test_ferroling_clears_stale_discovered_host_after_failures(self) -> None:
        """If auto-discovered IP becomes unreachable (IP changed), client clears it and re-scans LAN."""
        # Pick an unused localhost port so connect immediately fails
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        probe.bind(("127.0.0.1", 0))
        dead_port = probe.getsockname()[1]
        probe.close()

        rescanned = threading.Event()
        client = FerroLingClient(
            manual_host="",
            port=dead_port,
            heartbeat_timeout_sec=0.4,
            recv_timeout_sec=0.1,
            connect_timeout_sec=0.25,
            reconnect_backoff_sec=0.05,
        )
        client._discovered_host = "127.0.0.1"
        client._discovered_port = dead_port

        def _fake_scan(port: int = 0) -> None:
            rescanned.set()
            client._running = False
            return None

        with mock.patch("yt_float_sub.ferroling_client.scan_lan_for_ferroling", side_effect=_fake_scan):
            client._running = True
            tcp_t = threading.Thread(target=client._tcp_client_loop, daemon=True)
            tcp_t.start()
            try:
                self.assertTrue(
                    rescanned.wait(timeout=3.0),
                    "Client never cleared stale _discovered_host to trigger LAN rescan",
                )
            finally:
                client.stop()
                tcp_t.join(timeout=2.0)

    def test_adb_wireless_auto_reconnects_when_offline(self) -> None:
        """Wireless ADB device in offline state should trigger disconnect + connect and recover."""
        monitor = AdbMonitor(adb_path="adb")
        calls = []

        def _fake_run(cmd, **kwargs):
            calls.append(cmd)
            if cmd[:3] == ["adb", "devices", "-l"]:
                # First call sees offline wireless device; second call sees ready device
                if sum(1 for c in calls if c[:3] == ["adb", "devices", "-l"]) == 1:
                    out = "List of devices attached\n192.168.1.50:5555 offline transport_id:1\n"
                else:
                    out = "List of devices attached\n192.168.1.50:5555 device model:Pixel_8 transport_id:2\n"
                return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr="")
            if cmd[:2] == ["adb", "disconnect"]:
                return subprocess.CompletedProcess(cmd, 0, stdout="disconnected 192.168.1.50:5555\n", stderr="")
            if cmd[:2] == ["adb", "connect"]:
                return subprocess.CompletedProcess(cmd, 0, stdout="connected to 192.168.1.50:5555\n", stderr="")
            raise AssertionError(f"Unexpected cmd: {cmd}")

        with mock.patch("yt_float_sub.adb_monitor.subprocess.run", side_effect=_fake_run):
            status = monitor.check_connection()

        self.assertTrue(status.connected)
        self.assertTrue(status.is_wireless)
        self.assertEqual(status.serial, "192.168.1.50:5555")
        self.assertIn(["adb", "disconnect", "192.168.1.50:5555"], calls)
        self.assertIn(["adb", "connect", "192.168.1.50:5555"], calls)

    def test_controller_retries_failed_subtitles_after_disconnect_and_empty_heartbeat(self) -> None:
        """After disconnect + empty session heartbeat + same video returning, failed subtitle load must retry."""
        from yt_float_sub.main import Controller

        ctrl = Controller.__new__(Controller)
        ctrl.sync_engine = SyncEngine()
        ctrl._latest_snapshot = None
        ctrl._latest_sessions = []
        ctrl._selected_package = ""
        ctrl._latest_status = None
        ctrl._pending_reconnect_recovery = False
        ctrl._active_media_key = ""
        ctrl._loading_media_key = ""
        ctrl._subtitle_load_seq = 0
        ctrl._manual_video_id = None
        ctrl.panel = mock.MagicMock()

        load_calls = []
        tick_calls = []
        ctrl._start_subtitle_load = lambda **kw: load_calls.append(kw)
        ctrl._on_tick = lambda: tick_calls.append(True)

        snap = PlaybackSnapshot(
            package="com.google.android.youtube",
            title="Same Video",
            artist="Channel",
            is_playing=True,
            state_code=STATE_PLAYING,
            position_ms=10000,
            speed=1.0,
        )
        connected_status = DeviceStatus(connected=True, level="connected", summary="OK", serial="ferroling:1.2.3.4")
        disconnected_status = DeviceStatus(connected=False, level="warning", summary="Disconnected")

        # 1. Initial load triggered (simulate it failed so sync_engine.primary stays None)
        ctrl._apply_sessions([snap], connected_status)
        self.assertEqual(len(load_calls), 1)
        self.assertIsNone(ctrl.sync_engine.primary)

        # 2. Phone disconnects
        ctrl._apply_sessions([], disconnected_status)
        self.assertTrue(ctrl._pending_reconnect_recovery)

        # 3. Phone reconnects with an empty sessions heartbeat first (player waking up)
        ctrl._apply_sessions([], connected_status)
        self.assertTrue(ctrl._pending_reconnect_recovery)
        self.assertEqual(len(load_calls), 1)

        # 4. Same video reappears -> must retry subtitle load even though media_key is unchanged!
        ctrl._apply_sessions([snap], connected_status)
        self.assertEqual(len(load_calls), 2)
        self.assertFalse(ctrl._pending_reconnect_recovery)

        # 5. If subtitles ARE already loaded when reconnecting, don't reload — just refresh tick immediately!
        ctrl.sync_engine.load_tracks(
            "vid1",
            "Same Video",
            SubtitleTrack([SubtitleCue(0, 20000, "Hello")], language="en"),
        )
        ctrl._apply_sessions([], disconnected_status)
        ctrl._apply_sessions([snap], connected_status)
        self.assertEqual(len(load_calls), 2)
        self.assertEqual(len(tick_calls), 1)


if __name__ == "__main__":
    unittest.main()
