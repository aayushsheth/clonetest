"""Tiny JSON config at ~/.config/goveelights/config.json (override with GOVEE_LIGHTS_CONFIG)."""

from __future__ import annotations

import json
import os
from pathlib import Path


def path() -> Path:
    env = os.environ.get("GOVEE_LIGHTS_CONFIG")
    if env:
        return Path(env)
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(Path.home(), ".config")
    return Path(base) / "goveelights" / "config.json"


DEFAULTS = {
    "api_key": "",          # Govee cloud API key (optional)
    "devices": [],          # LAN devices: [{ip, device, sku, name}]
    "cloud_devices": [],    # cloud-only devices: [{sku, device, name}]
    "server_token": "",     # shared secret required by the HTTP server (for Siri)
    "scan_ips": [],         # device IPs to probe directly if multicast discovery is flaky
}


def load() -> dict:
    cfg = dict(DEFAULTS)
    p = path()
    if p.exists():
        cfg.update(json.loads(p.read_text() or "{}"))
    if os.environ.get("GOVEE_API_KEY"):
        cfg["api_key"] = os.environ["GOVEE_API_KEY"]
    return cfg


def save(cfg: dict) -> Path:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {k: v for k, v in cfg.items() if k in DEFAULTS}
    p.write_text(json.dumps(data, indent=2) + "\n")
    try:
        os.chmod(p, 0o600)  # holds an API key and server token
    except OSError:
        pass
    return p
