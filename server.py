"""Webhook server: friends text your Linq number, your twin texts back.

    uvicorn server:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request

from twin.brain import Twin
from twin.config import Settings
from twin.data import normalize_handle
from twin.linq import Linq, LinqError, text_from_parts, verify_webhook
from twin.store import Store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("twin.server")

STOP_WORDS = {"stop", "unsubscribe", "stopall", "cancel", "end", "quit"}
START_WORDS = {"start", "unstop"}
MAX_REGENERATIONS = 3


class Responder:
    """Waits for a friend to finish a burst of texts, then replies with human-ish pacing."""

    def __init__(self, s: Settings, twin: Twin, linq: Linq, store: Store):
        self.s, self.twin, self.linq, self.store = s, twin, linq, store
        self.pending: dict[str, asyncio.Task] = {}  # chat_id -> debounce task
        self.locks: dict[str, asyncio.Lock] = {}

    def on_inbound(self, chat_id: str, handle: str) -> None:
        task = self.pending.get(chat_id)
        if task and not task.done():
            task.cancel()  # they're still typing; restart the wait
        self.pending[chat_id] = asyncio.create_task(self._debounced(chat_id, handle))

    async def _debounced(self, chat_id: str, handle: str) -> None:
        try:
            await asyncio.sleep(self.s.debounce_s)
        except asyncio.CancelledError:
            return
        self.pending.pop(chat_id, None)
        lock = self.locks.setdefault(chat_id, asyncio.Lock())
        async with lock:
            try:
                await self._respond(chat_id, handle)
            except Exception:
                log.exception("failed to respond in chat %s", chat_id)

    async def _respond(self, chat_id: str, handle: str) -> None:
        await self._quiet(self.linq.mark_read(chat_id))
        await asyncio.sleep(random.uniform(self.s.min_reply_delay_s, self.s.max_reply_delay_s))
        await self._quiet(self.linq.typing_start(chat_id))

        texts: list[str] = []
        for _ in range(MAX_REGENERATIONS):
            seen_up_to = self.store.last_inbound_id(chat_id)
            texts = await self.twin.reply(self.store.history(chat_id), handle)
            if self.store.last_inbound_id(chat_id) == seen_up_to:
                break  # nothing new arrived while we were thinking
            log.info("new text arrived mid-reply in %s; regenerating", chat_id)

        if not texts:
            await self._quiet(self.linq.typing_stop(chat_id))
            return
        for i, text in enumerate(texts):
            if i:
                await self._quiet(self.linq.typing_start(chat_id))
            await asyncio.sleep(min(12.0, len(text) / self.s.chars_per_second + random.uniform(0.3, 1.5)))
            await self.linq.send_text(chat_id, text)
            self.store.add(chat_id, handle, True, text)
        log.info("sent %d text(s) to %s", len(texts), handle)

    @staticmethod
    async def _quiet(coro) -> None:
        try:
            await coro
        except LinqError as e:  # typing/read receipts are nice-to-have
            log.debug("ignored: %s", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = Settings()
    linq = Linq(s.linq_api_key, s.linq_base_url)
    app.state.settings = s
    app.state.store = Store(s.db_path)
    app.state.responder = Responder(s, Twin(s), linq, app.state.store)
    log.info("twin of %s ready (%d past exchanges loaded)", s.name, len(app.state.responder.twin.exchanges))
    yield
    await linq.close()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
async def health():
    return {"ok": True}


@app.post("/webhook")
async def webhook(request: Request):
    s: Settings = request.app.state.settings
    store: Store = request.app.state.store
    body = await request.body()
    if not verify_webhook(s.linq_webhook_secret, body, request.headers):
        raise HTTPException(status_code=401, detail="bad signature")

    event = json.loads(body)
    if not store.first_time_seen(event.get("event_id", "")):
        return {"ok": True, "duplicate": True}
    if event.get("event_type") != "message.received":
        return {"ok": True, "ignored": event.get("event_type")}

    data = event["data"]
    sender = data.get("sender_handle") or {}
    if sender.get("is_me") or data.get("direction") != "inbound":
        return {"ok": True}
    chat = data.get("chat") or {}
    chat_id, handle = chat.get("id"), normalize_handle(sender.get("handle"))
    if not chat_id:
        return {"ok": True}
    if chat.get("is_group") and not s.respond_in_groups:
        return {"ok": True, "ignored": "group"}
    allowed = {normalize_handle(h) for h in s.allowed_handles}
    if allowed and handle not in allowed:
        log.info("ignoring text from %s (not in ALLOWED_HANDLES)", handle)
        return {"ok": True, "ignored": "not allowed"}

    text = text_from_parts(data.get("parts", []))
    if not text:
        return {"ok": True}
    word = text.strip().lower().strip(".! ")
    if word in START_WORDS:
        store.opt_in(handle)
    elif word in STOP_WORDS:
        store.opt_out(handle)
        log.info("%s opted out", handle)
        return {"ok": True, "opted_out": True}
    if store.is_opted_out(handle):
        return {"ok": True, "ignored": "opted out"}

    store.add(chat_id, handle, False, text)
    request.app.state.responder.on_inbound(chat_id, handle)
    return {"ok": True}
