"""Subtitle data structures and binary-search synchronization engine."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from typing import List, Optional, Tuple


@dataclass(frozen=True)
class SubtitleCue:
    start_ms: int
    end_ms: int
    text: str


class SubtitleTrack:
    """Sorted list of subtitle cues supporting fast timestamp lookup."""

    def __init__(self, cues: List[SubtitleCue], language: str = "") -> None:
        self.language = language
        self.cues = sorted(cues, key=lambda c: c.start_ms)
        self._starts = [c.start_ms for c in self.cues]

    def __len__(self) -> int:
        return len(self.cues)

    def cue_at(self, position_ms: int) -> Optional[SubtitleCue]:
        """Return the active cue at `position_ms`, or None if between cues."""
        if not self.cues:
            return None
        idx = bisect_right(self._starts, position_ms) - 1
        if idx < 0:
            return None
        cue = self.cues[idx]
        if cue.start_ms <= position_ms <= cue.end_ms:
            return cue
        # Some auto-generated tracks have tiny gaps or overlapping entries;
        # check the immediately preceding cue if current already ended.
        if idx > 0:
            prev = self.cues[idx - 1]
            if prev.start_ms <= position_ms <= prev.end_ms:
                return prev
        return None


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

    def get_subtitles_at(self, position_ms: int) -> Tuple[str, str]:
        """Return (primary_text, secondary_text) for the given playback position."""
        adjusted = max(0, position_ms + self.offset_ms)
        p_cue = self.primary.cue_at(adjusted) if self.primary else None
        s_cue = self.secondary.cue_at(adjusted) if self.secondary else None
        return (
            p_cue.text if p_cue else "",
            s_cue.text if s_cue else "",
        )
