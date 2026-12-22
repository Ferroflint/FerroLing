"""Zero-dependency LAN client for FerroLing Android companion app (UDP discovery + TCP NDJSON)."""

from __future__ import annotations

import json
import socket
import threading
import time
from typing import Callable, Iterable, List, Optional, Tuple

from .adb_monitor import DEFAULT_YOUTUBE_PACKAGES, DeviceStatus, PlaybackSnapshot


FERROLING_TCP_PORT = 48765
FERROLING_UDP_PORT = 48766


def parse_ferroling_sessions_payload(
    payload: dict,
    packages: Iterable[str] = DEFAULT_YOUTUBE_PACKAGES,
    now_monotonic: Optional[float] = None,
) -> Tuple[str, List[PlaybackSnapshot]]:
    """Convert a FerroLing JSON `sessions` message into (device_name, List[PlaybackSnapshot])."""
    device = str(payload.get("device") or "Android")
    uptime_ms = payload.get("uptime_ms")
    pkg_set = {p.strip() for p in packages if p.strip()}
    fetched_at = time.monotonic() if now_monotonic is None else now_monotonic

    raw_sessions = payload.get("sessions") or []
    result: List[PlaybackSnapshot] = []
    for item in raw_sessions:
        if not isinstance(item, dict):
            continue
        pkg = str(item.get("package") or "").strip()
        if pkg_set and pkg not in pkg_set:
            continue

        is_playing = bool(item.get("is_playing", False))
        state_code = int(item.get("state_code", 3 if is_playing else 2))
        pos_ms = max(0, int(item.get("position_ms", 0)))
        speed = float(item.get("speed", 1.0) or 1.0)
        updated_ms = item.get("updated_ms")

        if (
            is_playing
            and isinstance(uptime_ms, (int, float))
            and isinstance(updated_ms, (int, float))
        ):
            delta = int(uptime_ms) - int(updated_ms)
            if 0 < delta < 12 * 3600 * 1000:
                rate = speed if speed > 0 else 1.0
                pos_ms = max(0, int(pos_ms + delta * rate))

        result.append(
            PlaybackSnapshot(
                package=pkg,
                title=str(item.get("title") or "").strip(),
                artist=str(item.get("artist") or "").strip(),
                is_playing=is_playing,
                state_code=state_code,
                position_ms=pos_ms,
                speed=speed,
                fetched_monotonic=fetched_at,
            )
        )
    return device, result


class FerroLingClient:
    """Maintains UDP discovery + TCP NDJSON link to FerroLing Android companion app."""

    def __init__(
        self,
        packages: Iterable[str] = DEFAULT_YOUTUBE_PACKAGES,
        manual_host: str = "",
        port: int = FERROLING_TCP_PORT,
        on_update: Optional[Callable[[List[PlaybackSnapshot], DeviceStatus], None]] = None,
    ) -> None:
        self.packages = tuple(packages)
        self.manual_host = manual_host.strip()
        self.port = port
        self.on_update = on_update

        self._running = False
        self._discovered_host: str = ""
        self._discovered_port: int = port
        self._sock_lock = threading.Lock()
        self._sock: Optional[socket.socket] = None
        self._connected = False
        self._connected_host = ""
        self._device_name = ""

    @property
    def is_connected(self) -> bool:
        return self._connected

    def set_manual_host(self, host: str) -> None:
        new_host = host.strip()
        if new_host != self.manual_host:
            self.manual_host = new_host
            self._close_socket()

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        threading.Thread(
            target=self._udp_discovery_loop, name="FerroLing-UDP", daemon=True
        ).start()
        threading.Thread(
            target=self._tcp_client_loop, name="FerroLing-TCP", daemon=True
        ).start()

    def stop(self) -> None:
        self._running = False
        self._close_socket()

    def _close_socket(self) -> None:
        with self._sock_lock:
            if self._sock is not None:
                try:
                    self._sock.close()
                except Exception:
                    pass
                self._sock = None
        self._connected = False

    def send_command(self, action: str, package: str = "", position_ms: int = 0) -> bool:
        payload = (
            json.dumps(
                {
                    "type": "command",
                    "action": action,
                    "package": package,
                    "position_ms": max(0, int(position_ms)),
                },
                ensure_ascii=False,
            )
            + "\n"
        ).encode("utf-8")

        with self._sock_lock:
            if self._sock is None:
                return False
            try:
                self._sock.sendall(payload)
                return True
            except Exception:
                return False

    def _udp_discovery_loop(self) -> None:
        udp: Optional[socket.socket] = None
        try:
            udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            udp.settimeout(1.0)
            udp.bind(("", FERROLING_UDP_PORT))
            while self._running:
                try:
                    data, addr = udp.recvfrom(4096)
                except socket.timeout:
                    continue
                except Exception:
                    break
                try:
                    obj = json.loads(data.decode("utf-8", errors="replace"))
                    if obj.get("type") == "ferroling_beacon":
                        self._discovered_host = addr[0]
                        self._discovered_port = int(obj.get("port") or FERROLING_TCP_PORT)
                except Exception:
                    continue
        except Exception:
            pass
        finally:
            if udp is not None:
                try:
                    udp.close()
                except Exception:
                    pass

    def _target_endpoint(self) -> Tuple[str, int]:
        if self.manual_host:
            if ":" in self.manual_host:
                h, p = self.manual_host.rsplit(":", 1)
                try:
                    return h.strip(), int(p)
                except ValueError:
                    return h.strip(), self.port
            return self.manual_host, self.port
        return self._discovered_host, self._discovered_port

    def _tcp_client_loop(self) -> None:
        while self._running:
            host, port = self._target_endpoint()
            if not host:
                time.sleep(0.6)
                continue

            sock: Optional[socket.socket] = None
            try:
                sock = socket.create_connection((host, port), timeout=3.0)
                sock.settimeout(5.0)
                with self._sock_lock:
                    self._sock = sock
                self._connected = True
                self._connected_host = host

                buf = ""
                while self._running:
                    try:
                        chunk = sock.recv(8192)
                    except socket.timeout:
                        continue
                    if not chunk:
                        break
                    buf += chunk.decode("utf-8", errors="replace")
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        self._handle_line(line)
            except Exception:
                pass
            finally:
                self._close_socket()
                if self.on_update and self._running:
                    self.on_update(
                        [],
                        DeviceStatus(
                            connected=False,
                            level="warning",
                            summary="等待飞灵小灵连接",
                            detail="请确保手机已打开「飞灵小灵」并与电脑在同一 Wi-Fi 下",
                        ),
                    )
                time.sleep(1.2)

    def _handle_line(self, line: str) -> None:
        trimmed = line.strip()
        if not trimmed:
            return
        try:
            obj = json.loads(trimmed)
        except Exception:
            return
        if obj.get("type") != "sessions":
            return

        device, sessions = parse_ferroling_sessions_payload(obj, packages=self.packages)
        self._device_name = device
        status = DeviceStatus(
            connected=True,
            level="connected",
            summary=f"飞灵小灵 · {device} (Wi-Fi)",
            detail=f"无线直连 {self._connected_host}:{self.port} · 免 USB 调试",
            serial=f"ferroling:{self._connected_host}",
            model=device,
            is_wireless=True,
        )
        if self.on_update:
            self.on_update(sessions, status)
