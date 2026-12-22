"""YouTube video matching and subtitle fetching."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import List, Optional, Tuple
from urllib.parse import quote

import requests

from .sync_engine import SubtitleCue, SubtitleTrack


YOUTUBE_ID_PATTERNS = (
    re.compile(r"(?:v=|/v/|/embed/|/shorts/|youtu\.be/)([A-Za-z0-9_-]{11})"),
    re.compile(r"^([A-Za-z0-9_-]{11})$"),
)


@dataclass
class SubtitleFetchResult:
    video_id: str
    video_title: str
    primary: Optional[SubtitleTrack]
    secondary: Optional[SubtitleTrack]
    message: str = ""


def extract_video_id(text: str) -> Optional[str]:
    """Extract an 11-character YouTube video ID from a URL or raw ID."""
    cleaned = text.strip()
    if not cleaned:
        return None
    for pat in YOUTUBE_ID_PATTERNS:
        m = pat.search(cleaned)
        if m:
            return m.group(1)
    return None


def _normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def search_youtube_video(
    title: str,
    artist: str = "",
    proxy: str = "",
) -> Tuple[Optional[str], str]:
    """Search YouTube via yt-dlp (metadata only) and pick the best matching video_id."""
    if not title.strip():
        return None, ""

    try:
        import yt_dlp
    except ImportError as exc:
        raise RuntimeError("未安装 yt-dlp，请运行 pip install -r requirements.txt") from exc

    query = f"{title} {artist}".strip() if artist else title.strip()
    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
        "socket_timeout": 10,
    }
    if proxy.strip():
        ydl_opts["proxy"] = proxy.strip()

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(f"ytsearch5:{query}", download=False)

    entries = (info or {}).get("entries") or []
    if not entries:
        return None, ""

    norm_title = _normalize(title)
    norm_artist = _normalize(artist)

    best_id: Optional[str] = None
    best_title = ""
    best_score = -1.0

    for entry in entries:
        if not entry or not entry.get("id"):
            continue
        cand_title = entry.get("title") or ""
        cand_channel = entry.get("channel") or entry.get("uploader") or ""

        title_sim = SequenceMatcher(None, norm_title, _normalize(cand_title)).ratio()
        score = title_sim * 0.8
        if norm_artist and cand_channel:
            artist_sim = SequenceMatcher(
                None, norm_artist, _normalize(cand_channel)
            ).ratio()
            score += artist_sim * 0.2

        if score > best_score:
            best_score = score
            best_id = entry["id"]
            best_title = cand_title

    return best_id, best_title


def _raw_entries_to_track(raw_entries: List, language: str) -> SubtitleTrack:
    cues: List[SubtitleCue] = []
    for item in raw_entries:
        # Compatible with both dict (youtube-transcript-api 0.6.x)
        # and FetchedTranscriptSnippet object (1.x)
        if isinstance(item, dict):
            text = item.get("text", "")
            start = float(item.get("start", 0.0))
            duration = float(item.get("duration", 2.0))
        else:
            text = getattr(item, "text", "")
            start = float(getattr(item, "start", 0.0))
            duration = float(getattr(item, "duration", 2.0))

        clean_text = re.sub(r"\s+", " ", str(text)).strip()
        if not clean_text:
            continue
        start_ms = max(0, int(start * 1000))
        end_ms = max(start_ms + 300, int((start + max(duration, 0.5)) * 1000))
        cues.append(SubtitleCue(start_ms=start_ms, end_ms=end_ms, text=clean_text))

    return SubtitleTrack(cues=cues, language=language)


def _list_transcripts(video_id: str, proxy: str = ""):
    """Compat wrapper for youtube-transcript-api 0.6.x and 1.x."""
    from youtube_transcript_api import YouTubeTranscriptApi

    proxies = {"http": proxy, "https": proxy} if proxy.strip() else None

    # v1.x uses instance methods + GenericProxyConfig
    if hasattr(YouTubeTranscriptApi, "list") and not hasattr(
        YouTubeTranscriptApi, "list_transcripts"
    ):
        proxy_config = None
        if proxy.strip():
            try:
                from youtube_transcript_api.proxies import GenericProxyConfig

                proxy_config = GenericProxyConfig(
                    http_url=proxy.strip(), https_url=proxy.strip()
                )
            except Exception:
                proxy_config = None
        api = YouTubeTranscriptApi(proxy_config=proxy_config)
        return api.list(video_id)

    # v0.6.x uses classmethod list_transcripts
    return YouTubeTranscriptApi.list_transcripts(video_id, proxies=proxies)


def _pick_primary_transcript(transcript_list, primary_lang: str):
    all_transcripts = list(transcript_list)
    if not all_transcripts:
        return None

    if primary_lang and primary_lang.lower() != "auto":
        # Try exact or prefix match (e.g. "en" matches "en", "en-US")
        for is_gen in (False, True):
            for t in all_transcripts:
                if t.is_generated == is_gen and (
                    t.language_code.lower() == primary_lang.lower()
                    or t.language_code.lower().startswith(primary_lang.lower() + "-")
                ):
                    return t

    # Auto mode: prefer manually created transcripts first, then English, then first available
    manual = [t for t in all_transcripts if not t.is_generated]
    pool = manual if manual else all_transcripts
    for t in pool:
        if t.language_code.lower().startswith("en"):
            return t
    return pool[0]


def _pick_secondary_transcript(transcript_list, primary_transcript, secondary_lang: str):
    if not secondary_lang or secondary_lang.lower() == "none":
        return None

    # Skip secondary if primary is already in the same language
    if primary_transcript and primary_transcript.language_code.lower().startswith(
        secondary_lang.lower().split("-")[0]
    ):
        return None

    all_transcripts = list(transcript_list)
    # 1. Look for native secondary subtitle first
    for is_gen in (False, True):
        for t in all_transcripts:
            if t.is_generated == is_gen and (
                t.language_code.lower() == secondary_lang.lower()
                or t.language_code.lower().startswith(secondary_lang.lower())
            ):
                return t

    # 2. Fallback to YouTube's built-in subtitle translation (with language aliases)
    if primary_transcript and getattr(primary_transcript, "is_translatable", False):
        candidates = [secondary_lang]
        low = secondary_lang.lower()
        if low in ("zh-hans", "zh-cn", "zh"):
            candidates = ["zh-Hans", "zh-CN", "zh", "zh-Hant", "zh-TW"]
        elif low in ("zh-hant", "zh-tw"):
            candidates = ["zh-Hant", "zh-TW", "zh-Hans", "zh"]

        avail = {
            getattr(lang, "language_code", "").lower(): getattr(lang, "language_code", "")
            for lang in getattr(primary_transcript, "translation_languages", [])
        }
        for cand in candidates:
            target = avail.get(cand.lower(), cand)
            if avail and cand.lower() not in avail:
                continue
            try:
                return primary_transcript.translate(target)
            except Exception:
                continue

    return None


def fetch_subtitles(
    video_id: str,
    video_title: str = "",
    primary_lang: str = "auto",
    secondary_lang: str = "zh-Hans",
    show_bilingual: bool = True,
    proxy: str = "",
) -> SubtitleFetchResult:
    """Fetch primary (and optional translated secondary) subtitles for a YouTube video."""
    # Ensure requests/yt-dlp see proxy if user left proxy blank but has env vars
    effective_proxy = (
        proxy.strip()
        or os.environ.get("HTTPS_PROXY", "")
        or os.environ.get("HTTP_PROXY", "")
    )

    try:
        transcript_list = _list_transcripts(video_id, proxy=effective_proxy)
    except Exception as exc:
        return SubtitleFetchResult(
            video_id=video_id,
            video_title=video_title,
            primary=None,
            secondary=None,
            message=f"获取字幕失败（请检查网络/代理或视频是否有字幕）: {exc}",
        )

    primary_t = _pick_primary_transcript(transcript_list, primary_lang)
    if primary_t is None:
        return SubtitleFetchResult(
            video_id=video_id,
            video_title=video_title,
            primary=None,
            secondary=None,
            message="该视频暂无可用字幕",
        )

    try:
        primary_track = _raw_entries_to_track(
            primary_t.fetch(), language=primary_t.language_code
        )
    except Exception as exc:
        return SubtitleFetchResult(
            video_id=video_id,
            video_title=video_title,
            primary=None,
            secondary=None,
            message=f"主字幕下载失败: {exc}",
        )

    secondary_track: Optional[SubtitleTrack] = None
    if show_bilingual and secondary_lang:
        sec_t = _pick_secondary_transcript(transcript_list, primary_t, secondary_lang)
        if sec_t is not None:
            try:
                secondary_track = _raw_entries_to_track(
                    sec_t.fetch(), language=sec_t.language_code
                )
            except Exception:
                secondary_track = None

    lang_info = primary_track.language
    if secondary_track:
        lang_info += f" + {secondary_track.language}"
    elif show_bilingual and secondary_lang and secondary_lang.lower() != "none":
        lang_info += f" + 实时翻译({secondary_lang})"

    return SubtitleFetchResult(
        video_id=video_id,
        video_title=video_title or video_id,
        primary=primary_track,
        secondary=secondary_track,
        message=f"字幕已就绪 ({lang_info})",
    )


def translate_line_fallback(
    text: str, target_lang: str = "zh-Hans", proxy: str = ""
) -> str:
    """Lightweight single-line translation fallback when YouTube translation is blocked."""
    cleaned = text.strip()
    if not cleaned or not target_lang or target_lang.lower() == "none":
        return ""

    tl = target_lang
    if tl.lower() == "zh-hans":
        tl = "zh-CN"
    elif tl.lower() == "zh-hant":
        tl = "zh-TW"

    url = (
        "https://translate.googleapis.com/translate_a/single"
        f"?client=gtx&sl=auto&tl={quote(tl)}&dt=t&q={quote(cleaned)}"
    )
    effective_proxy = (
        proxy.strip()
        or os.environ.get("HTTPS_PROXY", "")
        or os.environ.get("HTTP_PROXY", "")
    )
    proxies = {"http": effective_proxy, "https": effective_proxy} if effective_proxy else None
    try:
        resp = requests.get(url, timeout=4.0, proxies=proxies)
        if resp.status_code != 200:
            return ""
        data = resp.json()
        if isinstance(data, list) and data and isinstance(data[0], list):
            return "".join(part[0] for part in data[0] if part and part[0]).strip()
    except Exception:
        return ""
    return ""
