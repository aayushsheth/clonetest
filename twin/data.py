"""Turn a raw message export into (context -> your reply) exchanges, plus style stats."""

from __future__ import annotations

import datetime as dt
import json
import re
import statistics
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

NEW_CONVO_GAP = 6 * 3600  # a gap longer than this starts a new conversation
CONTEXT_TURNS = 6  # turns of history kept before each reply
ATTACHMENT = "[attachment]"

EMOJI_RE = re.compile(
    "[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f000-\U0001f2ff\U0001f900-\U0001f9ff]"
)


@dataclass
class Turn:
    me: bool
    texts: list[str]
    ts: float  # unix seconds of first message in the turn
    end_ts: float


@dataclass
class Exchange:
    id: str
    chat_id: str
    handle: str  # the other person (for DMs), or chat id for groups
    is_group: bool
    context: list[dict]  # [{"me": bool, "texts": [...]}] oldest first; last item is theirs
    reply: list[str]  # the texts you actually sent back, in order
    reply_delay_s: float
    ts: float

    def key_text(self) -> str:
        """What retrieval matches on: what they just said (+ a bit before)."""
        theirs = [t for t in self.context if not t["me"]][-2:]
        return " ".join(" ".join(t["texts"]) for t in theirs)


def normalize_handle(h: str | None) -> str:
    if not h:
        return ""
    h = h.strip().lower()
    if "@" in h:
        return h
    digits = re.sub(r"[^\d+]", "", h)
    if digits and not digits.startswith("+"):
        digits = "+1" + digits if len(digits) == 10 else "+" + digits
    return digits


def _ts(iso: str | None) -> float:
    return dt.datetime.fromisoformat(iso).timestamp() if iso else 0.0


def load_messages(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def build_turns(msgs: list[dict]) -> list[list[Turn]]:
    """Group one chat's messages into conversations, each a list of alternating turns."""
    convos: list[list[Turn]] = []
    current: list[Turn] = []
    last_ts = None
    for m in sorted(msgs, key=lambda m: m["ts"] or ""):
        ts = _ts(m["ts"])
        text = m["text"] or ATTACHMENT
        if last_ts is not None and ts - last_ts > NEW_CONVO_GAP and current:
            convos.append(current)
            current = []
        if current and current[-1].me == m["is_from_me"]:
            current[-1].texts.append(text)
            current[-1].end_ts = ts
        else:
            current.append(Turn(me=m["is_from_me"], texts=[text], ts=ts, end_ts=ts))
        last_ts = ts
    if current:
        convos.append(current)
    return convos


def build_exchanges(messages: list[dict]) -> list[Exchange]:
    by_chat: dict[str, list[dict]] = {}
    for m in messages:
        by_chat.setdefault(m["chat_id"], []).append(m)

    out: list[Exchange] = []
    for chat_id, msgs in by_chat.items():
        is_group = msgs[0]["is_group"]
        handle = normalize_handle(chat_id) if not is_group else chat_id
        for convo in build_turns(msgs):
            for i, turn in enumerate(convo):
                if not turn.me or i == 0:
                    continue
                reply = [t for t in turn.texts if t != ATTACHMENT]
                if not reply:
                    continue
                ctx = convo[max(0, i - CONTEXT_TURNS) : i]
                out.append(
                    Exchange(
                        id=f"{chat_id}:{int(turn.ts)}",
                        chat_id=chat_id,
                        handle=handle,
                        is_group=is_group,
                        context=[{"me": t.me, "texts": t.texts} for t in ctx],
                        reply=reply,
                        reply_delay_s=max(0.0, turn.ts - convo[i - 1].end_ts),
                        ts=turn.ts,
                    )
                )
    out.sort(key=lambda e: e.ts)
    return out


def save_exchanges(exchanges: list[Exchange], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for e in exchanges:
            f.write(json.dumps(asdict(e), ensure_ascii=False) + "\n")


def load_exchanges(path: Path) -> list[Exchange]:
    with path.open(encoding="utf-8") as f:
        return [Exchange(**json.loads(line)) for line in f if line.strip()]


def style_stats(messages: list[dict]) -> dict:
    """Hard numbers about how you text. These go straight into the prompt."""
    mine = [m["text"] for m in messages if m["is_from_me"] and m["text"]]
    if not mine:
        return {}
    words = [w for t in mine for w in re.findall(r"[a-zA-Z']+", t.lower())]
    lengths = [len(t) for t in mine]
    alpha = [t for t in mine if any(c.isalpha() for c in t)]
    starts_lower = sum(1 for t in alpha if t.lstrip()[0:1].islower()) / max(1, len(alpha))
    ends_period = sum(1 for t in mine if t.rstrip().endswith(".")) / len(mine)
    ends_q = sum(1 for t in mine if t.rstrip().endswith("?")) / len(mine)
    all_lower = sum(1 for t in alpha if t == t.lower()) / max(1, len(alpha))
    with_emoji = sum(1 for t in mine if EMOJI_RE.search(t)) / len(mine)
    emojis = Counter(e for t in mine for e in EMOJI_RE.findall(t))
    exclam = sum(1 for t in mine if "!" in t) / len(mine)

    # How many texts you send in a row
    bursts: list[int] = []
    for convo_msgs in _by_chat(messages).values():
        run = 0
        for m in convo_msgs:
            if m["is_from_me"]:
                run += 1
            elif run:
                bursts.append(run)
                run = 0
        if run:
            bursts.append(run)

    common = Counter(words)
    return {
        "messages_from_me": len(mine),
        "median_chars": statistics.median(lengths),
        "p90_chars": sorted(lengths)[int(len(lengths) * 0.9)],
        "pct_starts_lowercase": round(starts_lower * 100),
        "pct_all_lowercase": round(all_lower * 100),
        "pct_ends_with_period": round(ends_period * 100),
        "pct_ends_with_question_mark": round(ends_q * 100),
        "pct_with_exclamation": round(exclam * 100),
        "pct_with_emoji": round(with_emoji * 100),
        "top_emojis": [e for e, _ in emojis.most_common(12)],
        "avg_texts_in_a_row": round(statistics.mean(bursts), 2) if bursts else 1,
        "pct_single_text_replies": round(100 * sum(1 for b in bursts if b == 1) / max(1, len(bursts))),
        "top_words": [w for w, _ in common.most_common(60)],
    }


def _by_chat(messages: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for m in sorted(messages, key=lambda m: m["ts"] or ""):
        out.setdefault(m["chat_id"], []).append(m)
    return out


def format_exchange(e: Exchange, name_for_them: str = "them") -> str:
    lines = []
    for t in e.context:
        who = "me" if t["me"] else name_for_them
        lines.extend(f"{who}: {x}" for x in t["texts"])
    lines.extend(f"me: {x}" for x in e.reply)
    return "<example>\n" + "\n".join(lines) + "\n</example>"


__all__ = [
    "Exchange",
    "Turn",
    "build_exchanges",
    "build_turns",
    "format_exchange",
    "load_exchanges",
    "load_messages",
    "normalize_handle",
    "save_exchanges",
    "style_stats",
]
