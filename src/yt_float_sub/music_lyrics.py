"""Synced LRC lyrics fetcher for NetEase Cloud Music and Spotify (via NetEase API + LRCLIB)."""

from __future__ import annotations

import os
import re
from difflib import SequenceMatcher
from typing import List, Optional, Tuple

import requests

from .sync_engine import SubtitleCue, SubtitleTrack
from .youtube_subs import SubtitleFetchResult


LRC_TAG_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:\.(\d{1,3}))?\]")


def _normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def parse_lrc(lrc_text: str, language: str = "lrc") -> Optional[SubtitleTrack]:
    """Parse standard LRC text into a sorted SubtitleTrack."""
    if not lrc_text or not lrc_text.strip():
        return None

    raw_items: List[Tuple[int, str]] = []
    for line in lrc_text.splitlines():
        tags = list(LRC_TAG_RE.finditer(line))
        if not tags:
            continue
        lyric_text = LRC_TAG_RE.sub("", line).strip()
        if not lyric_text:
            continue
        for m in tags:
            minutes = int(m.group(1))
            seconds = int(m.group(2))
            frac = m.group(3) or "0"
            if len(frac) == 1:
                ms = int(frac) * 100
            elif len(frac) == 2:
                ms = int(frac) * 10
            else:
                ms = int(frac[:3])
            start_ms = (minutes * 60 + seconds) * 1000 + ms
            raw_items.append((start_ms, lyric_text))

    if not raw_items:
        return None

    raw_items.sort(key=lambda item: item[0])
    cues: List[SubtitleCue] = []
    for idx, (start_ms, text) in enumerate(raw_items):
        if idx + 1 < len(raw_items):
            next_start = raw_items[idx + 1][0]
            end_ms = max(start_ms + 400, next_start - 50)
        else:
            end_ms = start_ms + 8000
        cues.append(SubtitleCue(start_ms=start_ms, end_ms=end_ms, text=text))

    return SubtitleTrack(cues=cues, language=language)


def _get_proxies(proxy: str) -> Optional[dict]:
    effective = (
        proxy.strip()
        or os.environ.get("HTTPS_PROXY", "")
        or os.environ.get("HTTP_PROXY", "")
    )
    return {"http": effective, "https": effective} if effective else None


def fetch_netease_lyrics(
    title: str, artist: str = "", proxy: str = ""
) -> Tuple[Optional[SubtitleTrack], Optional[SubtitleTrack], str]:
    """Search NetEase Cloud Music and fetch synced primary + translated LRC."""
    if not title.strip():
        return None, None, ""

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Referer": "https://music.163.com/",
    }
    proxies = _get_proxies(proxy)
    query = f"{title} {artist}".strip() if artist else title.strip()

    try:
        resp = requests.post(
            "https://music.163.com/api/search/get/web",
            data={"s": query, "type": 1, "limit": 6},
            headers=headers,
            proxies=proxies,
            timeout=6.0,
        )
        if resp.status_code != 200:
            return None, None, ""
        songs = ((resp.json() or {}).get("result") or {}).get("songs") or []
    except Exception:
        return None, None, ""

    if not songs:
        return None, None, ""

    norm_title = _normalize(title)
    norm_artist = _normalize(artist)
    best_song = None
    best_score = -1.0

    for song in songs:
        s_name = song.get("name") or ""
        artists = " ".join(a.get("name", "") for a in (song.get("artists") or []))
        score = SequenceMatcher(None, norm_title, _normalize(s_name)).ratio() * 0.75
        if norm_artist and artists:
            score += SequenceMatcher(None, norm_artist, _normalize(artists)).ratio() * 0.25
        if score > best_score:
            best_score = score
            best_song = song

    if not best_song or not best_song.get("id"):
        return None, None, ""

    song_id = best_song["id"]
    song_name = best_song.get("name") or title
    try:
        lyr_resp = requests.get(
            "https://music.163.com/api/song/lyric",
            params={"os": "pc", "id": song_id, "lv": -1, "tv": -1},
            headers=headers,
            proxies=proxies,
            timeout=6.0,
        )
        if lyr_resp.status_code != 200:
            return None, None, song_name
        data = lyr_resp.json() or {}
    except Exception:
        return None, None, song_name

    primary_lrc = ((data.get("lrc") or {}).get("lyric")) or ""
    trans_lrc = ((data.get("tlyric") or {}).get("lyric")) or ""

    primary_track = parse_lrc(primary_lrc, language="网易云歌词")
    secondary_track = parse_lrc(trans_lrc, language="中文翻译") if trans_lrc else None
    return primary_track, secondary_track, song_name


def fetch_lrclib_lyrics(
    title: str, artist: str = "", proxy: str = ""
) -> Tuple[Optional[SubtitleTrack], str]:
    """Search LRCLIB for synced lyrics (great coverage for Spotify international tracks)."""
    if not title.strip():
        return None, ""

    headers = {"User-Agent": "yt-float-sub/0.2 (https://github.com)"}
    proxies = _get_proxies(proxy)
    params = {"track_name": title.strip()}
    if artist.strip():
        params["artist_name"] = artist.strip()

    try:
        resp = requests.get(
            "https://lrclib.net/api/search",
            params=params,
            headers=headers,
            proxies=proxies,
            timeout=6.0,
        )
        if resp.status_code != 200:
            return None, ""
        items = resp.json() or []
    except Exception:
        return None, ""

    norm_title = _normalize(title)
    norm_artist = _normalize(artist)
    best_item = None
    best_score = -1.0

    for item in items:
        synced = item.get("syncedLyrics") or ""
        if not synced.strip():
            continue
        t_name = item.get("trackName") or ""
        a_name = item.get("artistName") or ""
        score = SequenceMatcher(None, norm_title, _normalize(t_name)).ratio() * 0.75
        if norm_artist and a_name:
            score += SequenceMatcher(None, norm_artist, _normalize(a_name)).ratio() * 0.25
        if score > best_score:
            best_score = score
            best_item = item

    if not best_item:
        return None, ""

    track = parse_lrc(best_item.get("syncedLyrics") or "", language="LRCLIB")
    return track, best_item.get("trackName") or title


def fetch_music_lyrics(
    title: str,
    artist: str = "",
    source_type: str = "netease",
    show_bilingual: bool = True,
    proxy: str = "",
) -> SubtitleFetchResult:
    """Fetch synced lyrics for NetEase Cloud Music or Spotify with smart cross-fallback."""
    primary: Optional[SubtitleTrack] = None
    secondary: Optional[SubtitleTrack] = None
    resolved_title = title
    source_tag = ""

    if source_type == "netease":
        primary, secondary, name = fetch_netease_lyrics(title, artist, proxy=proxy)
        if primary:
            resolved_title = name or title
            source_tag = "网易云"
        else:
            primary, name = fetch_lrclib_lyrics(title, artist, proxy=proxy)
            if primary:
                resolved_title = name or title
                source_tag = "LRCLIB"
    else:
        # Spotify: try LRCLIB first, then NetEase (also check NetEase for official translation)
        ne_p, ne_s, ne_name = fetch_netease_lyrics(title, artist, proxy=proxy)
        if ne_p and ne_s and show_bilingual:
            primary, secondary = ne_p, ne_s
            resolved_title = ne_name or title
            source_tag = "网易云双语"
        else:
            primary, name = fetch_lrclib_lyrics(title, artist, proxy=proxy)
            if primary:
                resolved_title = name or title
                source_tag = "LRCLIB"
            elif ne_p:
                primary, secondary = ne_p, ne_s
                resolved_title = ne_name or title
                source_tag = "网易云"

    if not show_bilingual:
        secondary = None

    if primary is None:
        return SubtitleFetchResult(
            video_id=f"music:{title}",
            video_title=title,
            primary=None,
            secondary=None,
            message=f"未找到《{title}》的同步歌词",
        )

    msg = f"歌词已就绪 ({source_tag})"
    if secondary:
        msg = f"双语歌词已就绪 ({source_tag})"
    return SubtitleFetchResult(
        video_id=f"music:{source_type}:{title}:{artist}",
        video_title=resolved_title,
        primary=primary,
        secondary=secondary,
        message=msg,
    )
