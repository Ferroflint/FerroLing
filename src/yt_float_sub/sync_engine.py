"""Subtitle data structures and binary-search synchronization engine."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class SubtitleCue:
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True)
class ArticleParagraph:
    """Merged continuous paragraph (English + optional Chinese) for podcast article reading."""

    primary: str
    secondary: str


def build_article_paragraphs(
    cues: List[SubtitleCue],
    translations: Dict[int, str],
    max_cues_per_paragraph: int = 6,
    pause_gap_ms: int = 2500,
) -> List[ArticleParagraph]:
    """Merge fragmented short subtitle cues into readable bilingual paragraphs without timestamps."""
    if not cues:
        return []

    paragraphs: List[ArticleParagraph] = []
    en_buf: List[str] = []
    zh_buf: List[str] = []

    def _flush() -> None:
        if not en_buf:
            return
        en_text = " ".join(s.strip() for s in en_buf if s.strip()).strip()
        zh_text = "".join(
            (s.strip() + (" " if s.strip() and s.strip()[-1].isascii() else ""))
            for s in zh_buf
            if s.strip()
        ).strip()
        if en_text:
            paragraphs.append(ArticleParagraph(primary=en_text, secondary=zh_text))
        en_buf.clear()
        zh_buf.clear()

    sentence_end = (".", "?", "!", "。", "？", "！")

    for idx, cue in enumerate(cues):
        text = cue.text.strip()
        if not text:
            continue

        if en_buf and idx > 0:
            prev_cue = cues[idx - 1]
            if cue.start_ms - prev_cue.end_ms >= pause_gap_ms:
                _flush()

        en_buf.append(text)
        tr = translations.get(idx, "").strip()
        if tr:
            zh_buf.append(tr)

        ends_sentence = text.endswith(sentence_end)
        if len(en_buf) >= max_cues_per_paragraph or (ends_sentence and len(en_buf) >= 3):
            _flush()

    _flush()
    return paragraphs


class SubtitleTrack:
    """Sorted list of subtitle cues supporting fast timestamp lookup."""

    def __init__(self, cues: List[SubtitleCue], language: str = "") -> None:
        self.language = language
        self.cues = sorted(cues, key=lambda c: c.start_ms)
        self._starts = [c.start_ms for c in self.cues]

    def __len__(self) -> int:
        return len(self.cues)

    def cue_index_at(self, position_ms: int) -> int:
        """Return the index of the active cue at `position_ms`, or -1 if none."""
        if not self.cues:
            return -1
        idx = bisect_right(self._starts, position_ms) - 1
        if idx < 0:
            return -1
        cue = self.cues[idx]
        if cue.start_ms <= position_ms <= cue.end_ms:
            return idx
        if idx > 0:
            prev = self.cues[idx - 1]
            if prev.start_ms <= position_ms <= prev.end_ms:
                return idx - 1
        return -1

    def cue_at(self, position_ms: int) -> Optional[SubtitleCue]:
        """Return the active cue at `position_ms`, or None if between cues."""
        idx = self.cue_index_at(position_ms)
        return self.cues[idx] if idx >= 0 else None


class SyncEngine:
    """Holds primary & optional secondary subtitle tracks and resolves active lines."""

    def __init__(self) -> None:
        self.video_id: str = ""
        self.video_title: str = ""
        self.primary: Optional[SubtitleTrack] = None
        self.secondary: Optional[SubtitleTrack] = None
        self.offset_ms: int = 0

    def load_tracks(
        self,
        video_id: str,
        video_title: str,
        primary: Optional[SubtitleTrack],
        secondary: Optional[SubtitleTrack] = None,
    ) -> None:
        self.video_id = video_id
        self.video_title = video_title
        self.primary = primary
        self.secondary = secondary

    def clear(self) -> None:
        self.video_id = ""
        self.video_title = ""
        self.primary = None
        self.secondary = None

    def get_active_index_at(self, position_ms: int) -> int:
        if not self.primary:
            return -1
        adjusted = max(0, position_ms + self.offset_ms)
        return self.primary.cue_index_at(adjusted)

    def get_subtitles_at(self, position_ms: int) -> Tuple[str, str]:
        """Return (primary_text, secondary_text) for the given playback position."""
        adjusted = max(0, position_ms + self.offset_ms)
        p_cue = self.primary.cue_at(adjusted) if self.primary else None
        s_cue = self.secondary.cue_at(adjusted) if self.secondary else None
        return (
            p_cue.text if p_cue else "",
            s_cue.text if s_cue else "",
        )
