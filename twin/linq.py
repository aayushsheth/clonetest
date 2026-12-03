"""Minimal async client for the Linq Partner API v3 (iMessage), plus webhook verification.

Docs: https://docs.linqapp.com/channel/imessage/
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
import uuid

import httpx


class LinqError(RuntimeError):
    pass


class Linq:
    def __init__(self, api_key: str, base_url: str = "https://api.linqapp.com/api/partner/v3"):
        if not api_key:
            raise ValueError("LINQ_API_KEY is not set")
        self.http = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            timeout=20,
        )

    async def _req(self, method: str, path: str, json: dict | None = None) -> dict:
        r = await self.http.request(method, path, json=json)
        if r.status_code >= 400:
            raise LinqError(f"{method} {path} -> {r.status_code}: {r.text[:500]}")
        return r.json() if r.content else {}

    async def send_text(self, chat_id: str, text: str, idempotency_key: str | None = None) -> dict:
        return await self._req(
            "POST",
            f"/chats/{chat_id}/messages",
            {
                "message": {
                    "parts": [{"type": "text", "value": text}],
                    "idempotency_key": idempotency_key or str(uuid.uuid4()),
                }
            },
        )

    async def typing_start(self, chat_id: str) -> None:
        await self._req("POST", f"/chats/{chat_id}/typing")

    async def typing_stop(self, chat_id: str) -> None:
        await self._req("DELETE", f"/chats/{chat_id}/typing")

    async def mark_read(self, chat_id: str) -> None:
        await self._req("POST", f"/chats/{chat_id}/read")

    async def create_webhook(self, target_url: str, events: list[str]) -> dict:
        return await self._req(
            "POST", "/webhook-subscriptions", {"target_url": target_url, "subscribed_events": events}
        )

    async def close(self) -> None:
        await self.http.aclose()


def verify_webhook(secret: str, body: bytes, headers, tolerance_s: int = 300) -> bool:
    """Standard Webhooks signature check, as described in Linq's webhook docs."""
    msg_id = headers.get("webhook-id")
    timestamp = headers.get("webhook-timestamp")
    signature = headers.get("webhook-signature")
    if not (secret and msg_id and timestamp and signature):
        return False
    try:
        if abs(time.time() - int(timestamp)) > tolerance_s:
            return False
        key = base64.b64decode(secret.removeprefix("whsec_"))
    except ValueError:
        return False
    signed = f"{msg_id}.{timestamp}.".encode() + body
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    return any(
        s.startswith("v1,") and hmac.compare_digest(expected, s[3:]) for s in signature.split(" ")
    )


def text_from_parts(parts: list[dict]) -> str:
    out = []
    for p in parts or []:
        if p.get("type") == "text" and p.get("value"):
            out.append(p["value"])
        elif p.get("type") == "link" and p.get("value"):
            out.append(p["value"])
        elif p.get("type") == "media":
            out.append("[attachment]")
    return "\n".join(out).strip()
