"""One object that drives every light you own: LAN first, cloud as fallback."""

from __future__ import annotations

import threading
from typing import Callable

from . import colors, config
from .cloud import CloudClient
from .lan import LanClient, LanDevice, discover


class Lights:
    def __init__(self, cfg: dict | None = None, target: str | None = None, auto_discover: bool = True):
        self.cfg = cfg if cfg is not None else config.load()
        devices = [LanDevice(**d) for d in self.cfg.get("devices", [])]
        if not devices and auto_discover:
            devices = discover(timeout=2.0, extra_ips=self.cfg.get("scan_ips"))
        self.lan = [(d, LanClient(d.ip)) for d in devices if _matches(target, d.name, d.ip, d.sku)]
        lan_ids = {d.device for d, _ in self.lan}
        self.cloud_devices = [
            c for c in self.cfg.get("cloud_devices", [])
            if c.get("device") not in lan_ids and _matches(target, c.get("name", ""), c.get("sku", ""))
        ]
        self._cloud = CloudClient(self.cfg["api_key"]) if self.cloud_devices and self.cfg.get("api_key") else None
        if not self.lan and not self.cloud_devices:
            hint = f" matching '{target}'" if target else ""
            raise RuntimeError(
                f"No Govee lights found{hint}. Enable 'LAN Control' for each light in the Govee Home app "
                "and run `govee discover`, or add a cloud key with `govee config --api-key ...` "
                "then `govee cloud-sync`."
            )

    # --- basic controls (LAN + cloud) ---------------------------------------
    def power(self, on: bool) -> None:
        for _, c in self.lan:
            c.power(on)
        self._each_cloud(lambda d: self._cloud.power(d["sku"], d["device"], on))

    def brightness(self, level: int) -> None:
        for _, c in self.lan:
            c.brightness(level)
        self._each_cloud(lambda d: self._cloud.brightness(d["sku"], d["device"], level))

    def color(self, rgb) -> None:
        for _, c in self.lan:
            c.color(*rgb)
        self._each_cloud(lambda d: self._cloud.color(d["sku"], d["device"], *rgb))

    def color_temp(self, kelvin: int) -> None:
        for _, c in self.lan:
            c.color_temp(kelvin)
        self._each_cloud(lambda d: self._cloud.color_temp(d["sku"], d["device"], kelvin))

    def set(self, value: str) -> None:
        """Set a color from any string colors.parse understands."""
        kind, v = colors.parse(value)
        self.color(v) if kind == "rgb" else self.color_temp(v)

    # --- fast path for effects (LAN only: cloud is rate limited) ------------
    def fast_color(self, rgb) -> None:
        for _, c in self.lan:
            c.color(*rgb)

    def fast_colors(self, rgbs: list) -> None:
        """Different color per light (spreads effects across a room)."""
        for i, (_, c) in enumerate(self.lan):
            c.color(*rgbs[i % len(rgbs)])

    @property
    def lan_count(self) -> int:
        return len(self.lan)

    def names(self) -> list[str]:
        return [d.label() for d, _ in self.lan] + [f"{c.get('name') or c['sku']} (cloud)" for c in self.cloud_devices]

    def _each_cloud(self, fn: Callable[[dict], object]) -> None:
        if not self._cloud:
            return
        for d in self.cloud_devices:
            fn(d)


def _matches(target: str | None, *fields: str) -> bool:
    if not target or target.lower() == "all":
        return True
    t = target.lower()
    return any(t in (f or "").lower() for f in fields)


class EffectRunner:
    """Runs at most one background effect (music sync, party, sunrise...) at a time."""

    def __init__(self):
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.current: str | None = None
        self.last_error: str | None = None

    def start(self, name: str, fn: Callable[[threading.Event], None]) -> None:
        self.stop()
        self._stop = threading.Event()
        stop = self._stop
        self.last_error = None

        def run():
            try:
                fn(stop)
            except Exception as e:  # surfaced via /status and the MCP tool
                self.last_error = f"{name}: {e}"
            finally:
                if self._stop is stop:
                    self.current = None

        self.current = name
        self._thread = threading.Thread(target=run, name=f"effect-{name}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread and self._thread.is_alive():
            self._stop.set()
            self._thread.join(timeout=3)
        self.current = None

    def wait(self) -> None:
        """Block until the effect ends (Ctrl+C stops it)."""
        try:
            while self._thread and self._thread.is_alive():
                self._thread.join(timeout=0.5)
        except KeyboardInterrupt:
            self.stop()
