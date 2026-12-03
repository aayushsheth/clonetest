import asyncio
import base64
import hashlib
import hmac
import json
import sqlite3
import time
import types

import pytest

import export_imessages
from twin.data import build_exchanges, load_messages, normalize_handle, style_stats
from twin.linq import text_from_parts, verify_webhook
from twin.retrieval import ExchangeIndex
from twin.store import Store

NS = 1_000_000_000
B = 700_000_000 * NS  # ~2023 in Apple time


def make_chat_db(path):
    db = sqlite3.connect(path)
    db.executescript(
        """
        CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id TEXT);
        CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, chat_identifier TEXT, style INTEGER, display_name TEXT);
        CREATE TABLE message (ROWID INTEGER PRIMARY KEY, text TEXT, attributedBody BLOB, is_from_me INTEGER,
            date INTEGER, associated_message_type INTEGER, item_type INTEGER, cache_has_attachments INTEGER,
            handle_id INTEGER);
        CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER);
        INSERT INTO handle VALUES (1, '+14155550001');
        INSERT INTO chat VALUES (1, '+14155550001', 45, '');
        INSERT INTO chat VALUES (2, 'chat123', 43, 'the group');
        """
    )
    # attributedBody blob the way newer macOS stores text
    body = b"\x04\x0bstreamtyped\x81\xe8\x03\x84\x01@\x84\x84\x84\x12NSAttributedString\x00\x84\x84\x08NSObject\x00\x85\x92\x84\x84\x84\x08NSString\x01\x94\x84\x01+\x10yeah im down lol\x86"
    rows = [
        # rowid, text, body, me, date(ns since 2001), assoc, item, attach, handle, chat
        (1, "yo you coming tonight?", None, 0, B + 100 * NS, 0, 0, 0, 1, 1),
        (2, None, body, 1, B + 160 * NS, 0, 0, 0, 0, 1),
        (3, "what time", None, 1, B + 170 * NS, 0, 0, 0, 0, 1),
        (4, "Loved “what time”", None, 0, B + 175 * NS, 2000, 0, 0, 1, 1),  # tapback
        (5, "like 9", None, 0, B + 200 * NS, 0, 0, 0, 1, 1),
        (6, "bet", None, 1, B + 260 * NS, 0, 0, 0, 0, 1),
        (7, "group msg", None, 0, B + 300 * NS, 0, 0, 0, 1, 2),
    ]
    for r in rows:
        db.execute("INSERT INTO message VALUES (?,?,?,?,?,?,?,?,?)", r[:9])
        db.execute("INSERT INTO chat_message_join VALUES (?, ?)", (r[9], r[0]))
    db.commit()
    db.close()


@pytest.fixture
def export(tmp_path):
    db = tmp_path / "chat.db"
    make_chat_db(db)
    out = tmp_path / "messages.jsonl"
    counts = export_imessages.export(db, out, since=None, include_groups=False)
    return counts, load_messages(out)


def test_export_decodes_and_filters(export):
    counts, msgs = export
    assert counts["skipped_reactions"] == 1
    texts = [m["text"] for m in msgs]
    assert texts == ["yo you coming tonight?", "yeah im down lol", "what time", "like 9", "bet"]
    assert all(not m["is_group"] for m in msgs)


def test_exchanges_and_stats(export):
    _, msgs = export
    ex = build_exchanges(msgs)
    assert [e.reply for e in ex] == [["yeah im down lol", "what time"], ["bet"]]
    assert ex[0].handle == "+14155550001"
    assert ex[1].context[-1] == {"me": False, "texts": ["like 9"]}
    stats = style_stats(msgs)
    assert stats["pct_all_lowercase"] == 100
    assert stats["avg_texts_in_a_row"] == 1.5


def test_retrieval_prefers_similar(export):
    _, msgs = export
    idx = ExchangeIndex(build_exchanges(msgs))
    hits = idx.search("are you coming tonight", k=1)
    assert hits and hits[0].reply[0] == "yeah im down lol"
    assert idx.search("coming tonight", exclude={e.id for e in idx.exchanges}) == []


def test_normalize_handle():
    assert normalize_handle("(415) 555-0001") == "+14155550001"
    assert normalize_handle("+1 415 555 0001") == "+14155550001"
    assert normalize_handle("Me@Mail.com") == "me@mail.com"


def _sign(secret, body, ts=None, msg_id="evt_1"):
    ts = str(ts or int(time.time()))
    key = base64.b64decode(secret.removeprefix("whsec_"))
    sig = base64.b64encode(hmac.new(key, f"{msg_id}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return {"webhook-id": msg_id, "webhook-timestamp": ts, "webhook-signature": f"v1,{sig}"}


SECRET = "whsec_" + base64.b64encode(b"k" * 32).decode()


def test_webhook_signature():
    body = b'{"a":1}'
    assert verify_webhook(SECRET, body, _sign(SECRET, body))
    assert not verify_webhook(SECRET, b'{"a":2}', _sign(SECRET, body))
    assert not verify_webhook(SECRET, body, _sign(SECRET, body, ts=int(time.time()) - 3600))
    assert not verify_webhook("", body, _sign(SECRET, body))


def test_text_from_parts():
    assert text_from_parts([{"type": "text", "value": "hi"}, {"type": "media", "url": "x"}]) == "hi\n[attachment]"


def test_store_history_and_dedupe(tmp_path):
    s = Store(tmp_path / "t.sqlite3")
    assert s.first_time_seen("e1") and not s.first_time_seen("e1")
    s.add("c", "h", False, "a")
    s.add("c", "h", False, "b")
    s.add("c", "h", True, "c")
    assert s.history("c") == [{"me": False, "texts": ["a", "b"]}, {"me": True, "texts": ["c"]}]


def test_twin_message_shaping():
    from twin.brain import Twin

    msgs = Twin._to_messages(
        [{"me": True, "texts": ["hey"]}, {"me": False, "texts": ["yo", "sup"]}, {"me": True, "texts": ["nm"]},
         {"me": False, "texts": ["cool"]}]
    )
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[0]["content"] == "yo\nsup"
    assert json.loads(msgs[1]["content"]) == {"messages": ["nm"]}


def test_server_end_to_end(tmp_path, monkeypatch):
    """Signed webhook in -> debounced -> twin reply -> sent via Linq, with fakes for both APIs."""
    monkeypatch.setenv("LINQ_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("ALLOWED_HANDLES", "+14155550001")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    for k in ("DEBOUNCE_SECONDS", "MIN_REPLY_DELAY", "MAX_REPLY_DELAY"):
        monkeypatch.setenv(k, "0")
    monkeypatch.setenv("TYPING_CHARS_PER_SEC", "100000")

    import server
    from twin.config import Settings

    monkeypatch.setattr(server.random, "uniform", lambda a, b: 0)  # no human-like pauses in tests

    sent = []

    class FakeLinq:
        async def send_text(self, chat_id, text):
            sent.append((chat_id, text))

        async def typing_start(self, chat_id): ...
        async def typing_stop(self, chat_id): ...
        async def mark_read(self, chat_id): ...

    class FakeTwin:
        async def reply(self, history, handle, exclude=None):
            assert history[-1] == {"me": False, "texts": ["yo", "you up"]}
            return ["ya", "whats good"]

    async def run():
        s = Settings()
        app = types.SimpleNamespace(state=types.SimpleNamespace())
        app.state.settings = s
        app.state.store = Store(s.db_path)
        app.state.responder = server.Responder(s, FakeTwin(), FakeLinq(), app.state.store)

        async def post(event, handle="+14155550001"):
            body = json.dumps(event).encode()
            req = types.SimpleNamespace(app=app, headers=_sign(SECRET, body, msg_id=event["event_id"]))

            async def _body():
                return body

            req.body = _body
            return await server.webhook(req)

        def inbound(eid, text, handle="+14155550001"):
            return {
                "event_id": eid,
                "event_type": "message.received",
                "data": {
                    "chat": {"id": "chat-1", "is_group": False},
                    "direction": "inbound",
                    "sender_handle": {"handle": handle, "is_me": False},
                    "parts": [{"type": "text", "value": text}],
                },
            }

        await post(inbound("e1", "yo"))
        assert (await post(inbound("e1", "yo")))["duplicate"]
        await post(inbound("e2", "you up"))
        assert (await post(inbound("e3", "hi", handle="+19998887777")))["ignored"] == "not allowed"
        await asyncio.sleep(0.2)
        assert sent == [("chat-1", "ya"), ("chat-1", "whats good")]

    asyncio.run(run())
