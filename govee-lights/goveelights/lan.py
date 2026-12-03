"""Govee LAN API: local UDP control, no cloud, no rate limit, low latency.

Protocol (enable "LAN Control" per device in the Govee Home app first):
  * discovery: JSON "scan" to multicast 239.255.255.250:4001, devices reply to us on :4002
  * control:   JSON commands to <device-ip>:4003
  * status:    "devStatus" to :4003, reply arrives on :4002

The protocol is unauthenticated plaintext UDP, so anything on your Wi-Fi can send it too.
"""

from __future__ import annotations

import json
import socket
import time
from dataclasses import asdict, dataclass

MULTICAST_ADDR = "239.255.255.250"
SCAN_PORT = 4001
LISTEN_PORT = 4002
CONTROL_PORT = 4003


@dataclass
class LanDevice:
    ip: str
    device: str  # MAC-like id, e.g. "AB:CD:..."
    sku: str  # model, e.g. "H6159"
    name: str = ""

    def label(self) -> str:
        return self.name or f"{self.sku} ({self.ip})"

    def to_dict(self) -> dict:
        return asdict(self)


def _listen_socket(port: int = LISTEN_PORT, timeout: float = 0.2) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass
    sock.bind(("", port))
    sock.settimeout(timeout)
    return sock


def discover(timeout: float = 2.0, extra_ips: list[str] | None = None,
             scan_port: int = SCAN_PORT, listen_port: int = LISTEN_PORT) -> list[LanDevice]:
    """Find Govee devices on the local network that have LAN Control enabled."""
    payload = json.dumps({"msg": {"cmd": "scan", "data": {"account_topic": "reserve"}}}).encode()
    listener = _listen_socket(listen_port)
    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sender.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    found: dict[str, LanDevice] = {}
    try:
        targets = [MULTICAST_ADDR] + list(extra_ips or [])
        for ip in targets:
            try:
                sender.sendto(payload, (ip, scan_port))
            except OSError:
                pass
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                data, addr = listener.recvfrom(4096)
            except socket.timeout:
                continue
            try:
                msg = json.loads(data.decode()).get("msg", {})
            except (ValueError, UnicodeDecodeError):
                continue
            if msg.get("cmd") != "scan":
                continue
            d = msg.get("data", {})
            dev = LanDevice(ip=d.get("ip") or addr[0], device=d.get("device", ""), sku=d.get("sku", ""))
            found[dev.device or dev.ip] = dev
    finally:
        listener.close()
        sender.close()
    return list(found.values())


class LanClient:
    """Sends commands to one device. Cheap to create; reuses one socket."""

    def __init__(self, ip: str, port: int = CONTROL_PORT):
        self.ip = ip
        self.port = port
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)

    def close(self) -> None:
        self._sock.close()

    def send(self, cmd: str, data: dict) -> None:
        msg = json.dumps({"msg": {"cmd": cmd, "data": data}}).encode()
        self._sock.sendto(msg, (self.ip, self.port))

    def power(self, on: bool) -> None:
        self.send("turn", {"value": 1 if on else 0})

    def brightness(self, level: int) -> None:
        self.send("brightness", {"value": max(1, min(100, int(level)))})

    def color(self, r: int, g: int, b: int) -> None:
        c = {"r": _clamp(r), "g": _clamp(g), "b": _clamp(b)}
        self.send("colorwc", {"color": c, "colorTemInKelvin": 0})

    def color_temp(self, kelvin: int) -> None:
        k = max(2000, min(9000, int(kelvin)))
        self.send("colorwc", {"color": {"r": 0, "g": 0, "b": 0}, "colorTemInKelvin": k})

    def status(self, timeout: float = 1.5, listen_port: int = LISTEN_PORT) -> dict | None:
        listener = _listen_socket(listen_port)
        try:
            self.send("devStatus", {})
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    data, addr = listener.recvfrom(4096)
                except socket.timeout:
                    continue
                try:
                    msg = json.loads(data.decode()).get("msg", {})
                except (ValueError, UnicodeDecodeError):
                    continue
                if msg.get("cmd") == "devStatus" and addr[0] == self.ip:
                    return msg.get("data", {})
            return None
        finally:
            listener.close()


def _clamp(v) -> int:
    return max(0, min(255, int(v)))
