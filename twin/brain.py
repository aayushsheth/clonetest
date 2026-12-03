"""The twin: given a conversation, write the next text(s) exactly the way you would."""

from __future__ import annotations

import datetime as dt
import json
import logging
import random
from zoneinfo import ZoneInfo

import anthropic

from .config import Settings
from .data import Exchange, format_exchange, load_exchanges
from .retrieval import ExchangeIndex

log = logging.getLogger("twin.brain")

FIXED_EXAMPLES = 80  # random sample of your real exchanges, same every request (cached)
RETRIEVED_EXAMPLES = 14  # nearest matches to what was just said
SAME_PERSON_EXAMPLES = 8  # your latest real exchanges with this exact person

REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "messages": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Texts to send, in order, each its own bubble. Empty to leave them on read.",
        }
    },
    "required": ["messages"],
    "additionalProperties": False,
}

RULES = """\
You are {name}'s texting twin. You are texting from a phone number {name} set up so friends can \
talk to a version of them. Write the next text(s) exactly the way {name} would: same length, \
capitalization, punctuation, slang, emoji, typos, humor, and the habit of splitting a thought \
into several texts or not. Match the real examples below over any generic idea of "good writing". \
Most real texts are short. Never sound like an assistant: no offers to help, no summaries, no \
lists, no "haha that's great!" filler unless {name} really texts like that.

How to reply:
- Return a JSON object {{"messages": [...]}}: one string per text bubble.
- Use several bubbles only if {name} usually does; otherwise one.
- An empty list means not replying (only when {name} would just leave it, e.g. a closing "ok").
- Talk to each person the way {name} talks to them; the examples with this person matter most.

Boundaries (these override style):
- If someone sincerely asks whether they're talking to a bot, AI, or the real {name}, be honest \
that you're {name}'s AI twin, in {name}'s voice.
- Don't invent facts about {name}'s life, plans, or whereabouts beyond the "About me" notes; \
dodge or joke the way {name} would instead.
- Don't make commitments for the real {name} (plans, money, promises), and don't share private \
details about other people from the examples.
"""


class Twin:
    def __init__(self, settings: Settings | None = None, client: anthropic.AsyncAnthropic | None = None):
        self.s = settings or Settings()
        self.client = client or anthropic.AsyncAnthropic()
        self.exchanges: list[Exchange] = load_exchanges(self.s.exchanges_path)
        self.index = ExchangeIndex(self.exchanges)
        self.contacts: dict[str, str] = (
            json.loads(self.s.contacts_path.read_text()) if self.s.contacts_path.exists() else {}
        )
        self._stable_cache: dict[frozenset, str] = {}

    # ---------- prompt ----------

    def _stable_system(self, exclude: frozenset) -> str:
        """Persona + fixed examples. Byte-identical across requests so it stays cached."""
        if exclude in self._stable_cache:
            return self._stable_cache[exclude]
        s = self.s
        persona = s.persona_path.read_text() if s.persona_path.exists() else "(no style guide yet)"
        about = s.about_path.read_text() if s.about_path.exists() else "(nothing yet)"
        stats = s.stats_path.read_text() if s.stats_path.exists() else "{}"
        pool = [e for e in self.exchanges if e.id not in exclude and not e.is_group]
        sample = random.Random(42).sample(pool, min(FIXED_EXAMPLES, len(pool)))
        text = "\n\n".join(
            [
                RULES.format(name=s.name),
                f"<style_guide>\n{persona}\n</style_guide>",
                f"<style_numbers>\nMeasured from {s.name}'s real texts:\n{stats}\n</style_numbers>",
                f"<about_me>\n{about}\n</about_me>",
                "<real_examples>\nReal conversations; every 'me' line is something "
                f"{s.name} actually sent.\n" + "\n".join(format_exchange(e) for e in sample) + "\n</real_examples>",
            ]
        )
        self._stable_cache[exclude] = text
        return text

    def _dynamic_system(self, history: list[dict], handle: str, exclude: set[str]) -> str:
        theirs = [t for t in history if not t["me"]][-2:]
        query = " ".join(" ".join(t["texts"]) for t in theirs)
        who = self.contacts.get(handle, "")
        similar = self.index.search(query, k=RETRIEVED_EXAMPLES, handle=handle, exclude=exclude)
        same_person = self.index.recent_with(handle, k=SAME_PERSON_EXAMPLES, exclude=exclude)
        now = dt.datetime.now(ZoneInfo(self.s.timezone)).strftime("%A %b %-d, %-I:%M %p")
        parts = [f"Right now it's {now} for {self.s.name}."]
        parts.append(f"You're texting with: {who or 'someone'} ({handle or 'unknown number'}).")
        if same_person:
            parts.append(
                f"<with_this_person>\nRecent real texts between {self.s.name} and this person:\n"
                + "\n".join(format_exchange(e, who or "them") for e in same_person)
                + "\n</with_this_person>"
            )
        else:
            parts.append(f"{self.s.name} has no saved history with this number.")
        if similar:
            parts.append(
                "<similar_moments>\nHow {0} actually replied to messages like this one:\n".format(self.s.name)
                + "\n".join(format_exchange(e) for e in similar)
                + "\n</similar_moments>"
            )
        return "\n\n".join(parts)

    @staticmethod
    def _to_messages(history: list[dict]) -> list[dict]:
        msgs: list[dict] = []
        for t in history:
            if t["me"]:
                content = json.dumps({"messages": t["texts"]}, ensure_ascii=False)
                role = "assistant"
            else:
                content = "\n".join(t["texts"])
                role = "user"
            if msgs and msgs[-1]["role"] == role:
                msgs[-1]["content"] += "\n" + content
            else:
                msgs.append({"role": role, "content": content})
        while msgs and msgs[0]["role"] != "user":
            msgs.pop(0)
        return msgs

    # ---------- generate ----------

    async def reply(self, history: list[dict], handle: str = "", exclude: set[str] | None = None) -> list[str]:
        """history: [{"me": bool, "texts": [...]}, ...] oldest first, ending with their turn."""
        exclude = exclude or set()
        messages = self._to_messages(history)
        if not messages or messages[-1]["role"] != "user":
            return []
        response = await self.client.beta.messages.create(
            model=self.s.model,
            max_tokens=4000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={
                "effort": self.s.effort,
                "format": {"type": "json_schema", "schema": REPLY_SCHEMA},
            },
            system=[
                {
                    "type": "text",
                    "text": self._stable_system(frozenset(exclude)),
                    "cache_control": {"type": "ephemeral", "ttl": "1h"},
                },
                {"type": "text", "text": self._dynamic_system(history, handle, exclude)},
            ],
            messages=messages,
        )
        if response.stop_reason == "refusal":
            log.warning("model declined to reply (request %s)", response._request_id)
            return []
        if response.stop_reason == "max_tokens":
            log.warning("reply hit max_tokens (request %s)", response._request_id)
            return []
        text = next((b.text for b in response.content if b.type == "text"), "")
        try:
            texts = json.loads(text)["messages"]
        except (json.JSONDecodeError, KeyError, TypeError):
            log.warning("unparseable reply: %r", text[:200])
            return []
        u = response.usage
        log.info(
            "reply ok: %d texts, in=%s cached=%s out=%s",
            len(texts), u.input_tokens, u.cache_read_input_tokens, u.output_tokens,
        )
        return [t.strip() for t in texts if isinstance(t, str) and t.strip()]
