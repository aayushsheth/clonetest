"""Govee cloud Developer API (v2 "router" API).

Get a free key in the Govee Home app: Profile -> Settings -> Apply for API Key.
Limits: about 100 requests/min and 10,000/day, so never use this for music sync.
Useful for lights that don't support LAN Control, and for Siri when your laptop is off.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid

BASE_URL = "https://openapi.api.govee.com/router/api/v1"

CAP_TYPES = {
    "powerSwitch": "devices.capabilities.on_off",
    "brightness": "devices.capabilities.range",
    "colorRgb": "devices.capabilities.color_setting",
    "colorTemperatureK": "devices.capabilities.color_setting",
}


class CloudError(RuntimeError):
    pass


class CloudClient:
    def __init__(self, api_key: str, timeout: float = 10.0):
        if not api_key:
            raise CloudError("No Govee API key. Run: govee config --api-key YOUR_KEY")
        self.api_key = api_key
        self.timeout = timeout

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(BASE_URL + path, data=data, method=method)
        req.add_header("Govee-API-Key", self.api_key)
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise CloudError(f"Govee API HTTP {e.code}: {e.read()[:200]!r}") from e
        code = payload.get("code")
        if code not in (200, 0, None):
            raise CloudError(f"Govee API error {code}: {payload.get('message') or payload.get('msg')}")
        return payload

    def devices(self) -> list[dict]:
        """[{sku, device, deviceName, capabilities: [...]}, ...]"""
        return self._request("GET", "/user/devices").get("data", [])

    def control(self, sku: str, device: str, instance: str, value) -> dict:
        body = {
            "requestId": str(uuid.uuid4()),
            "payload": {
                "sku": sku,
                "device": device,
                "capability": {"type": CAP_TYPES[instance], "instance": instance, "value": value},
            },
        }
        return self._request("POST", "/device/control", body)

    def power(self, sku, device, on: bool):
        return self.control(sku, device, "powerSwitch", 1 if on else 0)

    def brightness(self, sku, device, level: int):
        return self.control(sku, device, "brightness", max(1, min(100, int(level))))

    def color(self, sku, device, r, g, b):
        return self.control(sku, device, "colorRgb", rgb_to_int(r, g, b))

    def color_temp(self, sku, device, kelvin: int):
        return self.control(sku, device, "colorTemperatureK", int(kelvin))


def rgb_to_int(r, g, b) -> int:
    return (int(r) << 16) | (int(g) << 8) | int(b)
