"""ADB MediaSession monitor and device connection manager for Android YouTube."""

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
    "com.netease.cloudmusic",
    "com.netease.cloudmusic.lite",
    "com.spotify.music",
    "com.spotify.lite",
)


@dataclass
class DeviceStatus:
    """Structured ADB device connection state for friendly UI display."""

    connected: bool
    level: str  # "connected" | "warning" | "error"
    summary: str
    detail: str = ""
    serial: str = ""
    model: str = ""
    is_wireless: bool = False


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
        return f"{self.package}||{self.title.strip()}||{self.artist.strip()}"

    @property
    def source_type(self) -> str:
        pkg = self.package.lower()
        if "netease" in pkg:
            return "netease"
        if "spotify" in pkg:
            return "spotify"
        return "youtube"

    @property
    def source_display_name(self) -> str:
        return {
            "youtube": "YouTube",
            "netease": "网易云音乐",
            "spotify": "Spotify",
        }.get(self.source_type, "媒体")


def _subprocess_kwargs() -> dict:
    kwargs: dict = {
        "stdin": subprocess.DEVNULL,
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


def parse_adb_devices_output(output: str) -> List[Tuple[str, str, str]]:
    """Parse `adb devices -l` into list of (serial, state, model)."""
    result: List[Tuple[str, str, str]] = []
    for line in output.splitlines()[1:]:
        line = line.strip()
        if not line or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        model = ""
        m = re.search(r"\bmodel:([^\s]+)", line)
        if m:
            model = m.group(1).replace("_", " ")
        result.append((serial, state, model))
    return result


def parse_all_media_sessions(
    dump_text: str,
    packages: Iterable[str] = DEFAULT_YOUTUBE_PACKAGES,
    now_monotonic: Optional[float] = None,
    phone_uptime_ms: Optional[int] = None,
) -> List[PlaybackSnapshot]:
    """Parse `adb shell dumpsys media_session` and return all matched sessions ranked by priority."""
    pkg_set = {p.strip() for p in packages if p.strip()}
    if not dump_text or not pkg_set:
        return []

    fetched_at = time.monotonic() if now_monotonic is None else now_monotonic

    # Extract optional prepended uptime marker from combined adb shell call
    if phone_uptime_ms is None:
        up_m = re.search(r"YT_FLOAT_SUB_UPTIME_MS=(\d+)", dump_text)
        if up_m:
            phone_uptime_ms = int(up_m.group(1))

    lines = dump_text.splitlines()
    blocks: List[Tuple[str, List[str]]] = []
    current_pkg: Optional[str] = None
    current_lines: List[str] = []

    header_re = re.compile(
        r"^\s{2,8}(?:.*?\s)?([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)+)/[^\n]*\(userId=\d+\)"
    )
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
        updated_m = re.search(r"\bupdated=(\d+)", pb_body)

        if not state_m or not pos_m:
            continue

        state_code = _parse_state_code(state_m.group(1))
        position_ms = max(0, int(pos_m.group(1)))
        speed = float(speed_m.group(1)) if speed_m else 1.0
        is_playing = state_code == STATE_PLAYING

        # Android PlaybackState.position is a snapshot at `updated` (elapsedRealtime ms).
        # Advance it to current device uptime while playing.
        if is_playing and phone_uptime_ms is not None and updated_m:
            updated_ms = int(updated_m.group(1))
            delta_ms = phone_uptime_ms - updated_ms
            if 0 < delta_ms < 12 * 3600 * 1000:
                rate = speed if speed > 0 else 1.0
                position_ms = max(0, int(position_ms + delta_ms * rate))

        title = ""
        artist = ""

        desc_m = re.search(r"metadata:[^\n]*description=([^\n]+)", block_text)
        if desc_m:
            raw_desc = desc_m.group(1).strip()
            parts = [p.strip() for p in raw_desc.rsplit(",", 2)]
            if len(parts) >= 2:
                title, artist = parts[0], parts[1]
            elif parts:
                title = parts[0]

        if artist.lower() == "null":
            artist = ""
        if title.lower() == "null":
            title = ""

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

        score = 0
        if is_playing:
            score += 10
        elif state_code == STATE_PAUSED:
            score += 3
        if active:
            score += 4
        if title:
            score += 2
        candidates.append((score, snapshot))

    if not candidates:
        return []

    candidates.sort(key=lambda item: item[0], reverse=True)
    # Deduplicate by package (keep highest-ranked session per app)
    seen_pkgs: set[str] = set()
    unique_sessions: List[PlaybackSnapshot] = []
    for _, snap in candidates:
        if snap.package not in seen_pkgs:
            seen_pkgs.add(snap.package)
            unique_sessions.append(snap)
    return unique_sessions


def parse_media_session_dump(
    dump_text: str,
    packages: Iterable[str] = DEFAULT_YOUTUBE_PACKAGES,
    now_monotonic: Optional[float] = None,
    phone_uptime_ms: Optional[int] = None,
) -> Optional[PlaybackSnapshot]:
    """Return the highest-priority matched playback session."""
    sessions = parse_all_media_sessions(
        dump_text,
        packages=packages,
        now_monotonic=now_monotonic,
        phone_uptime_ms=phone_uptime_ms,
    )
    return sessions[0] if sessions else None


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
        self._last_wireless_serial: str = self.serial if ":" in self.serial else ""
        self._last_wireless_reconnect_ts: float = 0.0

    def remember_wireless_serial(self, address: str) -> None:
        target = address.strip()
        if not target:
            return
        if ":" not in target:
            target = f"{target}:5555"
        self._last_wireless_serial = target

    def _base_cmd(self, serial_override: str = "") -> List[str]:
        cmd = [self.adb_path]
        target = serial_override or self.serial
        if target:
            cmd.extend(["-s", target])
        return cmd

    def _try_auto_reconnect_wireless(
        self, target: str, is_offline: bool = False
    ) -> bool:
        now = time.monotonic()
        if now - self._last_wireless_reconnect_ts < 6.0:
            return False
        self._last_wireless_reconnect_ts = now
        if is_offline:
            try:
                subprocess.run(
                    [self.adb_path, "disconnect", target],
                    timeout=3.0,
                    **_subprocess_kwargs(),
                )
            except Exception:
                pass
        ok, _ = self.connect_wireless(target)
        return ok

    def check_connection(self, allow_auto_reconnect: bool = True) -> DeviceStatus:
        """Inspect connected Android devices and return structured status."""
        try:
            proc = subprocess.run(
                [self.adb_path, "devices", "-l"],
                timeout=self.timeout_sec,
                **_subprocess_kwargs(),
            )
        except FileNotFoundError:
            return DeviceStatus(
                connected=False,
                level="error",
                summary="未找到 ADB 程序",
                detail=f"找不到 {self.adb_path}，请在设置中指定 adb.exe 路径或将 platform-tools 加入 PATH。",
            )
        except subprocess.TimeoutExpired:
            return DeviceStatus(
                connected=False,
                level="error",
                summary="ADB 响应超时",
                detail="请检查 ADB 服务是否卡死或数据线连接。",
            )
        except Exception as exc:
            return DeviceStatus(
                connected=False,
                level="error",
                summary="ADB 执行失败",
                detail=str(exc),
            )

        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout).strip()
            return DeviceStatus(
                connected=False,
                level="error",
                summary="ADB 返回异常",
                detail=err or f"退出码 {proc.returncode}",
            )

        devices = parse_adb_devices_output(proc.stdout)
        target_devices = devices
        if self.serial:
            target_devices = [d for d in devices if d[0] == self.serial]

        ready = [d for d in target_devices if d[1] == "device"]
        if ready:
            serial, _, model = ready[0]
            is_wireless = ":" in serial
            if is_wireless:
                self._last_wireless_serial = serial
            mode_label = "无线" if is_wireless else "USB"
            display_name = model or serial
            return DeviceStatus(
                connected=True,
                level="connected",
                summary=f"已连接 · {display_name} ({mode_label})",
                detail=f"设备序列号: {serial}",
                serial=serial,
                model=display_name,
                is_wireless=is_wireless,
            )

        offline = [d for d in target_devices if d[1] == "offline"]
        if allow_auto_reconnect:
            wireless_target = ""
            is_offline_target = False
            offline_wireless = [d[0] for d in offline if ":" in d[0]]
            if offline_wireless:
                wireless_target = offline_wireless[0]
                is_offline_target = True
            elif self.serial and ":" in self.serial:
                wireless_target = self.serial
            elif self._last_wireless_serial:
                wireless_target = self._last_wireless_serial

            if wireless_target and self._try_auto_reconnect_wireless(
                wireless_target, is_offline=is_offline_target
            ):
                return self.check_connection(allow_auto_reconnect=False)

        if not devices:
            return DeviceStatus(
                connected=False,
                level="error",
                summary="未检测到安卓手机",
                detail="请用 USB 连接手机并开启「USB 调试」，或点击「无线连接」输入手机 IP。",
            )

        if self.serial and not target_devices:
            return DeviceStatus(
                connected=False,
                level="error",
                summary=f"未找到设备 {self.serial}",
                detail="请检查设备连接或清空指定序列号。",
            )

        unauth = [d for d in target_devices if d[1] == "unauthorized"]
        if unauth:
            return DeviceStatus(
                connected=False,
                level="warning",
                summary="等待手机授权",
                detail="请在手机弹窗上勾选「始终允许」并点击「允许 USB 调试」。",
                serial=unauth[0][0],
            )

        if offline:
            return DeviceStatus(
                connected=False,
                level="warning",
                summary="设备离线",
                detail="请重新插拔数据线或重新执行无线 ADB 连接。",
                serial=offline[0][0],
            )

        return DeviceStatus(
            connected=False,
            level="warning",
            summary=f"设备状态异常 ({target_devices[0][1]})",
            detail=f"序列号: {target_devices[0][0]}",
            serial=target_devices[0][0],
        )

    def connect_wireless(self, address: str) -> Tuple[bool, str]:
        """Run `adb connect <ip:port>`."""
        target = address.strip()
        if not target:
            return False, "请输入手机 IP 地址（例如 192.168.1.100 或 192.168.1.100:5555）"
        if ":" not in target:
            target = f"{target}:5555"
        try:
            proc = subprocess.run(
                [self.adb_path, "connect", target],
                timeout=6.0,
                **_subprocess_kwargs(),
            )
            out = (proc.stdout or proc.stderr).strip()
            ok = proc.returncode == 0 and (
                "connected to" in out.lower() or "already connected" in out.lower()
            )
            if ok:
                self._last_wireless_serial = target
            return ok, out or ("连接成功" if ok else "连接失败")
        except FileNotFoundError:
            return False, f"找不到 ADB（{self.adb_path}）"
        except Exception as exc:
            return False, f"无线连接失败: {exc}"

    def _send_media_keyevent(self, keycode: int, serial_override: str = "") -> Tuple[bool, str]:
        """Send Android media keyevent (126=PLAY, 127=PAUSE, 85=PLAY_PAUSE)."""
        target_serial = serial_override or self.serial
        if not target_serial:
            status = self.check_connection()
            if not status.connected:
                return False, status.summary
            target_serial = status.serial
        try:
            proc = subprocess.run(
                [*self._base_cmd(serial_override=target_serial), "shell", "input", "keyevent", str(keycode)],
                timeout=self.timeout_sec,
                **_subprocess_kwargs(),
            )
            if proc.returncode == 0:
                return True, "OK"
            return False, (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
        except Exception as exc:
            return False, str(exc)

    def bring_app_to_front(self, package: str, serial_override: str = "") -> Tuple[bool, str]:
        """Bring a background media app to foreground so ADB media keyevents target it."""
        if not package:
            return False, "empty package"
        target_serial = serial_override or self.serial
        if not target_serial:
            status = self.check_connection()
            if not status.connected:
                return False, status.summary
            target_serial = status.serial
        try:
            proc = subprocess.run(
                [
                    *self._base_cmd(serial_override=target_serial),
                    "shell",
                    "monkey",
                    "-p",
                    package,
                    "-c",
                    "android.intent.category.LAUNCHER",
                    "1",
                ],
                timeout=self.timeout_sec,
                **_subprocess_kwargs(),
            )
            return proc.returncode == 0, "OK"
        except Exception as exc:
            return False, str(exc)

    def send_media_pause(self, serial_override: str = "") -> Tuple[bool, str]:
        """Send KEYCODE_MEDIA_PAUSE (127) to pause Android playback."""
        return self._send_media_keyevent(127, serial_override=serial_override)

    def send_media_play(self, serial_override: str = "") -> Tuple[bool, str]:
        """Send KEYCODE_MEDIA_PLAY (126) to resume Android playback."""
        return self._send_media_keyevent(126, serial_override=serial_override)

    def send_media_play_pause(self, serial_override: str = "") -> Tuple[bool, str]:
        """Send KEYCODE_MEDIA_PLAY_PAUSE (85) to toggle Android playback."""
        return self._send_media_keyevent(85, serial_override=serial_override)

    def seek_youtube(
        self,
        video_id: str,
        seconds: int,
        package: str = "com.google.android.youtube",
        serial_override: str = "",
    ) -> Tuple[bool, str]:
        """Jump YouTube Android app to a specific timestamp using VIEW intent."""
        if not video_id or video_id.startswith("music:"):
            return False, "当前媒体暂不支持外部精确跳转"
        target_serial = serial_override or self.serial
        if not target_serial:
            status = self.check_connection()
            if not status.connected:
                return False, status.summary
            target_serial = status.serial
        sec = max(0, int(seconds))
        pkg = package or "com.google.android.youtube"
        shell_cmd = (
            f"am start -a android.intent.action.VIEW "
            f"-d 'https://youtu.be/{video_id}?t={sec}' -p {pkg}"
        )
        try:
            proc = subprocess.run(
                [
                    *self._base_cmd(serial_override=target_serial),
                    "shell",
                    shell_cmd,
                ],
                timeout=self.timeout_sec,
                **_subprocess_kwargs(),
            )
            if proc.returncode == 0:
                return True, f"已跳转至 {sec}s"
            return False, (proc.stderr or proc.stdout).strip() or f"exit {proc.returncode}"
        except Exception as exc:
            return False, str(exc)

    def poll_sessions(self) -> Tuple[List[PlaybackSnapshot], DeviceStatus]:
        """Poll all supported media sessions via `dumpsys media_session`."""
        status = self.check_connection()
        if not status.connected:
            return [], status

        try:
            shell_cmd = (
                "echo \"YT_FLOAT_SUB_UPTIME_MS=$(awk '{print int($1*1000)}' /proc/uptime)\"; "
                "dumpsys media_session"
            )
            proc = subprocess.run(
                [
                    *self._base_cmd(serial_override=status.serial),
                    "shell",
                    shell_cmd,
                ],
                timeout=self.timeout_sec,
                **_subprocess_kwargs(),
            )
        except FileNotFoundError:
            return [], DeviceStatus(
                connected=False,
                level="error",
                summary="未找到 ADB 程序",
                detail=f"找不到 {self.adb_path}",
            )
        except subprocess.TimeoutExpired:
            return [], DeviceStatus(
                connected=False,
                level="warning",
                summary="读取播放状态超时",
                detail="设备已连接但响应较慢，正在重试...",
                serial=status.serial,
                model=status.model,
            )
        except Exception as exc:
            return [], DeviceStatus(
                connected=False,
                level="error",
                summary="读取失败",
                detail=str(exc),
            )

        if proc.returncode != 0:
            err = (proc.stderr or "").strip()
            return [], DeviceStatus(
                connected=False,
                level="warning",
                summary="ADB 读取失败",
                detail=err or f"退出码 {proc.returncode}",
            )

        sessions = parse_all_media_sessions(proc.stdout, packages=self.packages)
        return sessions, status

    def poll_youtube(self) -> Tuple[Optional[PlaybackSnapshot], DeviceStatus]:
        """Poll top-priority playback snapshot."""
        sessions, status = self.poll_sessions()
        return (sessions[0] if sessions else None), status
