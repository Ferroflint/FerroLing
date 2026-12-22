"""ADB MediaSession monitor for Android YouTube official app."""

from __future__ import annotations

import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Tuple


# Android PlaybackState constants
STATE_NONE = 0
STATE_STOPPED = 1
STATE_PAUSED = 2
STATE_PLAYING = 3
STATE_FAST_FORWARDING = 4
STATE_REWINDING = 5
STATE_BUFFERING = 6

DEFAULT_YOUTUBE_PACKAGES = (
    "com.google.android.youtube",
    "app.revanced.android.youtube",
    "app.rvx.android.youtube",
)


@dataclass
class PlaybackSnapshot:
    package: str
    title: str
    artist: str
    is_playing: bool
    state_code: int
    position_ms: int
    speed: float
    fetched_monotonic: float = field(default_factory=time.monotonic)

    def estimated_position_ms(self, now_monotonic: Optional[float] = None) -> int:
        """Interpolate current playback position smoothly between ADB polls."""
        if not self.is_playing:
            return max(0, self.position_ms)
        now = time.monotonic() if now_monotonic is None else now_monotonic
        elapsed_sec = max(0.0, now - self.fetched_monotonic)
        rate = self.speed if self.speed > 0 else 1.0
        return max(0, int(self.position_ms + elapsed_sec * rate * 1000))

    @property
    def media_key(self) -> str:
        return f"{self.title.strip()}||{self.artist.strip()}"


def _subprocess_kwargs() -> dict:
    kwargs: dict = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return kwargs


def _parse_state_code(raw_state: str) -> int:
    raw = raw_state.strip().upper()
    if raw.isdigit():
        return int(raw)
    m = re.search(r"\((\d+)\)", raw)
    if m:
        return int(m.group(1))
    name_map = {
        "NONE": STATE_NONE,
        "STOPPED": STATE_STOPPED,
        "PAUSED": STATE_PAUSED,
        "PLAYING": STATE_PLAYING,
        "FAST_FORWARDING": STATE_FAST_FORWARDING,
        "REWINDING": STATE_REWINDING,
        "BUFFERING": STATE_BUFFERING,
    }
    for key, code in name_map.items():
        if key in raw:
            return code
    return STATE_NONE


def parse_media_session_dump(
    dump_text: str,
    packages: Iterable[str] = DEFAULT_YOUTUBE_PACKAGES,
    now_monotonic: Optional[float] = None,
) -> Optional[PlaybackSnapshot]:
    """Parse `adb shell dumpsys media_session` output and extract YouTube playback state."""
    pkg_set = {p.strip() for p in packages if p.strip()}
    if not dump_text or not pkg_set:
        return None

    fetched_at = time.monotonic() if now_monotonic is None else now_monotonic

    # Split into session blocks. Each session typically starts with:
    # "    com.google.android.youtube/... (userId=0)" or "  MediaSessionRecord..."
    lines = dump_text.splitlines()
    blocks: List[Tuple[str, List[str]]] = []
    current_pkg: Optional[str] = None
    current_lines: List[str] = []

    header_re = re.compile(r"^\s{2,6}([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)+)/[^\s]+")
    pkg_line_re = re.compile(r"\bpackage=([a-zA-Z0-9_.]+)")

    for line in lines:
        header_match = header_re.match(line)
        if header_match:
            if current_pkg is not None:
                blocks.append((current_pkg, current_lines))
            current_pkg = header_match.group(1)
            current_lines = [line]
            continue

        if current_pkg is not None:
            # Stop block if a new top-level section begins (no indentation)
            if line and not line[0].isspace():
                blocks.append((current_pkg, current_lines))
                current_pkg = None
                current_lines = []
            else:
                current_lines.append(line)
                pkg_m = pkg_line_re.search(line)
                if pkg_m and pkg_m.group(1) in pkg_set:
                    current_pkg = pkg_m.group(1)

    if current_pkg is not None:
        blocks.append((current_pkg, current_lines))

    candidates: List[Tuple[int, PlaybackSnapshot]] = []

    for pkg, block_lines in blocks:
        if pkg not in pkg_set:
            continue
        block_text = "\n".join(block_lines)

        active = bool(re.search(r"\bactive=true\b", block_text))
        pb_match = re.search(
            r"PlaybackState\s*\{([^}]*)\}", block_text, flags=re.IGNORECASE | re.DOTALL
        )
        if not pb_match:
            continue

        pb_body = pb_match.group(1)
        state_m = re.search(r"\bstate=([^,\}]+)", pb_body)
        pos_m = re.search(r"\bposition=(-?\d+)", pb_body)
        speed_m = re.search(r"\bspeed=([0-9.]+)", pb_body)

        if not state_m or not pos_m:
            continue

        state_code = _parse_state_code(state_m.group(1))
        position_ms = max(0, int(pos_m.group(1)))
        speed = float(speed_m.group(1)) if speed_m else 1.0

        # Extract metadata title & artist
        title = ""
        artist = ""

        # Common format: metadata: size=5, description=Video Title, Channel Name, null
        desc_m = re.search(r"metadata:[^\n]*description=([^\n]+)", block_text)
        if desc_m:
            raw_desc = desc_m.group(1).strip()
            parts = [p.strip() for p in raw_desc.rsplit(",", 2)]
            if len(parts) >= 2:
                # Last field is usually album ("null" for YouTube)
                if len(parts) == 3:
                    title, artist = parts[0], parts[1]
                else:
                    title, artist = parts[0], parts[1]
            elif parts:
                title = parts[0]

        if artist.lower() == "null":
            artist = ""
        if title.lower() == "null":
            title = ""

        is_playing = state_code == STATE_PLAYING
        snapshot = PlaybackSnapshot(
            package=pkg,
            title=title,
            artist=artist,
            is_playing=is_playing,
            state_code=state_code,
            position_ms=position_ms,
            speed=speed,
            fetched_monotonic=fetched_at,
        )

        # Rank candidates: active + playing + has title wins
        score = 0
        if active:
            score += 4
        if is_playing:
            score += 3
        elif state_code == STATE_PAUSED:
            score += 2
        if title:
            score += 2
        candidates.append((score, snapshot))

    if not candidates:
        return None

    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


class AdbMonitor:
    """Runs ADB commands to inspect connected devices and YouTube playback state."""

    def __init__(
        self,
        adb_path: str = "adb",
        serial: str = "",
        packages: Iterable[str] = DEFAULT_YOUTUBE_PACKAGES,
        timeout_sec: float = 4.0,
    ) -> None:
        self.adb_path = adb_path or "adb"
        self.serial = serial.strip()
        self.packages = tuple(packages)
        self.timeout_sec = timeout_sec

    def _base_cmd(self) -> List[str]:
        cmd = [self.adb_path]
        if self.serial:
            cmd.extend(["-s", self.serial])
        return cmd

    def check_connection(self) -> Tuple[bool, str]:
        """Return (is_ok, status_message)."""
        try:
            proc = subprocess.run(
                [self.adb_path, "devices"],
                timeout=self.timeout_sec,
                **_subprocess_kwargs(),
            )
        except FileNotFoundError:
            return False, f"找不到 ADB（{self.adb_path}），请先安装 platform-tools 并配置到 PATH"
        except subprocess.TimeoutExpired:
            return False, "ADB 响应超时"
        except Exception as exc:
            return False, f"ADB 执行失败: {exc}"

        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip()
            return False, f"ADB 错误: {err or proc.returncode}"

        devices: List[Tuple[str, str]] = []
        for line in proc.stdout.splitlines()[1:]:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) >= 2:
                devices.append((parts[0], parts[1]))

        if not devices:
            return False, "未检测到安卓设备（请连接 USB 或无线 ADB 并开启 USB 调试）"

        if self.serial:
            matched = [d for d in devices if d[0] == self.serial]
            if not matched:
                return False, f"未找到指定设备 {self.serial}"
            state = matched[0][1]
            if state != "device":
                return False, f"设备 {self.serial} 状态异常: {state}"
            return True, f"已连接设备 {self.serial}"

        ready = [d for d in devices if d[1] == "device"]
        if ready:
            return True, f"已连接设备 {ready[0][0]}"

        unauth = [d for d in devices if d[1] == "unauthorized"]
        if unauth:
            return False, "请在手机弹窗上点击「允许 USB 调试」"

        return False, f"设备状态异常: {devices[0][1]}"

    def poll_youtube(self) -> Tuple[Optional[PlaybackSnapshot], str]:
        """Poll current YouTube playback snapshot via `dumpsys media_session`."""
        ok, msg = self.check_connection()
        if not ok:
            return None, msg

        try:
            proc = subprocess.run(
                [*self._base_cmd(), "shell", "dumpsys", "media_session"],
                timeout=self.timeout_sec,
                **_subprocess_kwargs(),
            )
        except FileNotFoundError:
            return None, f"找不到 ADB（{self.adb_path}）"
        except subprocess.TimeoutExpired:
            return None, "读取手机播放状态超时"
        except Exception as exc:
            return None, f"读取失败: {exc}"

        if proc.returncode != 0:
            err = (proc.stderr or "").strip()
            return None, f"ADB 命令失败: {err or proc.returncode}"

        snapshot = parse_media_session_dump(proc.stdout, packages=self.packages)
        if snapshot is None:
            return None, f"{msg} · 等待手机打开 YouTube 播放视频"

        return snapshot, msg
