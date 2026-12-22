"""Unit tests for ADB MediaSession parsing, video ID extraction, config, and subtitle sync."""

import tempfile
import unittest
from pathlib import Path

from yt_float_sub.adb_monitor import (
    STATE_PAUSED,
    STATE_PLAYING,
    parse_adb_devices_output,
    parse_media_session_dump,
)
from yt_float_sub.config import AppConfig
from yt_float_sub.ferroling_client import parse_ferroling_sessions_payload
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


if __name__ == "__main__":
    unittest.main()
