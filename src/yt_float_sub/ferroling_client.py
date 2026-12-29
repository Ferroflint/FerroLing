"""Zero-dependency LAN client for FerroLing Android companion app (UDP discovery + TCP NDJSON)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import socket
import threading
import time
from typing import Callable, Iterable, List, Optional, Tuple

from .adb_monitor import DEFAULT_YOUTUBE_PACKAGES, DeviceStatus, PlaybackSnapshot


FERROLING_TCP_PORT = 48765
FERROLING_UDP_PORT = 48766
HEARTBEAT_TIMEOUT_SEC = 6.0
RECV_POLL_TIMEOUT_SEC = 2.0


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


def _local_lan_prefixes() -> List[str]:
    """Return local private IPv4 /24 prefixes (e.g. ['192.168.100.']) for fast TCP fallback discovery."""
    prefixes: List[str] = []
    seen: set[str] = set()
    ips: List[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ips.append(info[4][0])
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.append(s.getsockname()[0])
        s.close()
    except Exception:
        pass

    for ip in ips:
        if ip.startswith(("192.168.", "10.")) or (
            ip.startswith("172.") and 16 <= int(ip.split(".")[1]) <= 31
        ):
            parts = ip.split(".")
            if len(parts) == 4:
                prefix = ".".join(parts[:3]) + "."
                if prefix not in seen:
                    seen.add(prefix)
                    prefixes.append(prefix)
    return prefixes


def scan_lan_for_ferroling(port: int = FERROLING_TCP_PORT, timeout: float = 0.35) -> Optional[str]:
    """Fast concurrent /24 TCP port probe when UDP broadcast is blocked by router/firewall."""
    prefixes = _local_lan_prefixes()
    if not prefixes:
        return None

    # Prioritize 192.168.x.x first (most common Wi-Fi LAN)
    prefixes.sort(key=lambda p: (0 if p.startswith("192.168.") else 1, p))

    found_ip: List[str] = []
    stop_event = threading.Event()

    def _probe(ip: str) -> None:
        if stop_event.is_set():
            return
        try:
            sock = socket.create_connection((ip, port), timeout=timeout)
            sock.close()
            if not stop_event.is_set():
                found_ip.append(ip)
                stop_event.set()
        except Exception:
            pass

    for prefix in prefixes:
        candidates = [f"{prefix}{i}" for i in range(1, 255)]
        with ThreadPoolExecutor(max_workers=64) as pool:
            for ip in candidates:
                if stop_event.is_set():
                    break
                pool.submit(_probe, ip)
        if found_ip:
            return found_ip[0]
    return None


class FerroLingClient:
    """Maintains UDP discovery + TCP NDJSON link to FerroLing Android companion app."""

    def __init__(
        self,
        packages: Iterable[str] = DEFAULT_YOUTUBE_PACKAGES,
        manual_host: str = "",
        port: int = FERROLING_TCP_PORT,
        on_update: Optional[Callable[[List[PlaybackSnapshot], DeviceStatus], None]] = None,
        heartbeat_timeout_sec: float = HEARTBEAT_TIMEOUT_SEC,
        recv_timeout_sec: float = RECV_POLL_TIMEOUT_SEC,
        connect_timeout_sec: float = 3.0,
        reconnect_backoff_sec: float = 1.0,
    ) -> None:
        self.packages = tuple(packages)
        self.manual_host = manual_host.strip()
        self.port = port
        self.on_update = on_update
        self.heartbeat_timeout_sec = max(0.2, float(heartbeat_timeout_sec))
        self.recv_timeout_sec = max(0.05, min(float(recv_timeout_sec), self.heartbeat_timeout_sec))
        self.connect_timeout_sec = max(0.2, float(connect_timeout_sec))
        self.reconnect_backoff_sec = max(0.05, float(reconnect_backoff_sec))

        self._running = False
        self._discovered_host: str = ""
        self._discovered_port: int = port
        self._sock_lock = threading.Lock()
        self._sock: Optional[socket.socket] = None
        self._connected = False
        self._connected_host = ""
        self._connected_port = port
        self._device_name = ""
        self._last_rx_ts: float = 0.0
        self._last_scan_ts: float = 0.0
        self._reconnect_event = threading.Event()

    @property
    def is_connected(self) -> bool:
        return self._connected

    def set_manual_host(self, host: str) -> None:
        new_host = host.strip()
        if new_host != self.manual_host:
            self.manual_host = new_host
            self._close_socket()
            self._reconnect_event.set()

    def reconnect(self, clear_discovered: bool = True) -> None:
        """Force closing current TCP link and immediately rediscover/reconnect."""
        if clear_discovered and not self.manual_host:
            self._discovered_host = ""
        self._last_scan_ts = 0.0
        self._close_socket()
        self._reconnect_event.set()

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._reconnect_event.clear()
        threading.Thread(
            target=self._udp_discovery_loop, name="FerroLing-UDP", daemon=True
        ).start()
        threading.Thread(
            target=self._tcp_client_loop, name="FerroLing-TCP", daemon=True
        ).start()

    def stop(self) -> None:
        self._running = False
        self._close_socket()
        self._reconnect_event.set()

    def _close_socket(self, expected_sock: Optional[socket.socket] = None) -> None:
        sock_to_close: Optional[socket.socket] = None
        with self._sock_lock:
            if self._sock is not None and (
                expected_sock is None or self._sock is expected_sock
            ):
                sock_to_close = self._sock
                self._sock = None
                self._connected = False
            elif expected_sock is not None and expected_sock is not self._sock:
                sock_to_close = expected_sock

        if sock_to_close is not None:
            try:
                sock_to_close.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
            try:
                sock_to_close.close()
            except Exception:
                pass

    def _sleep_or_wake(self, seconds: float) -> None:
        if not self._running or seconds <= 0:
            return
        self._reconnect_event.wait(timeout=seconds)
        self._reconnect_event.clear()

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

        failed_sock: Optional[socket.socket] = None
        with self._sock_lock:
            if self._sock is None:
                return False
            try:
                self._sock.sendall(payload)
                return True
            except Exception:
                failed_sock = self._sock

        if failed_sock is not None:
            self._close_socket(expected_sock=failed_sock)
            self._reconnect_event.set()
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
                        new_host = addr[0]
                        new_port = int(obj.get("port") or FERROLING_TCP_PORT)
                        self._discovered_host = new_host
                        self._discovered_port = new_port
                        if not self.manual_host:
                            if not self._connected:
                                self._reconnect_event.set()
                            elif (
                                (new_host != self._connected_host or new_port != self._connected_port)
                                and time.monotonic() - self._last_rx_ts > min(3.5, self.heartbeat_timeout_sec * 0.6)
                            ):
                                self._close_socket()
                                self._reconnect_event.set()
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
        consecutive_failures = 0
        while self._running:
            self._reconnect_event.clear()
            host, port = self._target_endpoint()
            if not host:
                now = time.monotonic()
                if now - self._last_scan_ts >= 5.0:
                    self._last_scan_ts = now
                    scanned = scan_lan_for_ferroling(port=self.port)
                    if scanned:
                        self._discovered_host = scanned
                        self._discovered_port = self.port
                        host, port = scanned, self.port
                if not host:
                    self._sleep_or_wake(0.6)
                    continue

            sock: Optional[socket.socket] = None
            did_connect = False
            got_data = False
            try:
                sock = socket.create_connection((host, port), timeout=self.connect_timeout_sec)
                try:
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except Exception:
                    pass
                sock.settimeout(self.recv_timeout_sec)
                with self._sock_lock:
                    if not self._running:
                        break
                    self._sock = sock
                    self._connected = True
                    self._connected_host = host
                    self._connected_port = port
                did_connect = True
                self._last_rx_ts = time.monotonic()

                buf = ""
                while self._running:
                    try:
                        chunk = sock.recv(8192)
                    except socket.timeout:
                        if time.monotonic() - self._last_rx_ts >= self.heartbeat_timeout_sec:
                            # Peer stopped sending heartbeats (half-open/dead Wi-Fi link)
                            break
                        continue
                    if not chunk:
                        break
                    self._last_rx_ts = time.monotonic()
                    got_data = True
                    consecutive_failures = 0
                    buf += chunk.decode("utf-8", errors="replace")
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        self._handle_line(line)
            except Exception:
                pass
            finally:
                self._close_socket(expected_sock=sock)
                if not did_connect or not got_data:
                    consecutive_failures += 1
                    if consecutive_failures >= 2 and not self.manual_host:
                        # Phone IP may have changed after Wi-Fi reconnect; clear stale host to re-scan LAN
                        self._discovered_host = ""
                        self._last_scan_ts = 0.0
                        consecutive_failures = 0
                else:
                    consecutive_failures = 0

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
                self._sleep_or_wake(self.reconnect_backoff_sec)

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
            detail=f"无线直连 {self._connected_host}:{self._connected_port} · 免 USB 调试",
            serial=f"ferroling:{self._connected_host}",
            model=device,
            is_wireless=True,
        )
        if self.on_update:
            self.on_update(sessions, status)
