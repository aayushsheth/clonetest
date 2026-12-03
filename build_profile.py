#!/usr/bin/env python3
"""Build your twin's profile from an iMessage export.

    python build_profile.py --messages data/messages.jsonl

Writes, all inside data/ (git-ignored):
  exchanges.jsonl  every (context -> your reply) pair, used as examples
  stats.json       measured style numbers (length, caps, emoji, ...)
  persona.md       a style guide Claude writes from your real texts (edit it freely)
  about_me.md      facts about you the twin may use (you fill this in)
"""

from __future__ import annotations

import argparse
import json
import random
import sys

import anthropic

from twin.config import Settings
from twin.data import build_exchanges, format_exchange, load_messages, save_exchanges, style_stats

PERSONA_SAMPLE = 400

PERSONA_PROMPT = """\
Below are {n} real text conversations. Every line starting with "me:" was written by {name}. \
Measured stats about {name}'s texts are in <stats>.

Write a style guide that would let a skilled writer text exactly like {name}, so close their \
friends couldn't tell. Be concrete and quote real phrasings. Cover:
- length, capitalization, punctuation, and how often they split one thought into several texts
- vocabulary: slang, abbreviations, filler words, recurring phrases, how they laugh (lol/lmao/haha/emoji)
- emoji and how they use them
- tone and humor, how they show enthusiasm, annoyance, affection, sarcasm
- how they open and close conversations, answer questions, make or dodge plans
- how they differ with different kinds of people (close friends, family, newer contacts)
- habits to avoid: things {name} never does that a generic AI would

Describe only patterns, not private facts about {name} or the people they text. \
Output only the guide, in Markdown.

<stats>
{stats}
</stats>

<conversations>
{examples}
</conversations>
"""

ABOUT_TEMPLATE = """\
# About me (the twin may use these facts; delete anything you don't want it to say)

- Name:
- Where I live:
- What I do (job / school):
- Things I'm into right now:
- People I talk about a lot (first names only) and who they are:
- Running jokes with friends:
- Things I'd never say or talk about:
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--messages", default="data/messages.jsonl")
    ap.add_argument("--no-llm", action="store_true", help="skip writing persona.md with Claude")
    args = ap.parse_args()

    s = Settings()
    from pathlib import Path

    messages = load_messages(Path(args.messages))
    exchanges = build_exchanges(messages)
    if not exchanges:
        sys.exit("No replies found in that export. Check the file has messages from you.")
    save_exchanges(exchanges, s.exchanges_path)
    stats = style_stats(messages)
    s.stats_path.write_text(json.dumps(stats, indent=2, ensure_ascii=False))
    if not s.about_path.exists():
        s.about_path.write_text(ABOUT_TEMPLATE)
    print(f"{len(exchanges):,} exchanges from {len({e.chat_id for e in exchanges}):,} chats")
    print(json.dumps({k: v for k, v in stats.items() if k != "top_words"}, indent=2, ensure_ascii=False))

    if args.no_llm:
        return
    dms = [e for e in exchanges if not e.is_group]
    sample = random.Random(7).sample(dms, min(PERSONA_SAMPLE, len(dms)))
    prompt = PERSONA_PROMPT.format(
        n=len(sample),
        name=s.name,
        stats=json.dumps(stats, indent=2, ensure_ascii=False),
        examples="\n".join(format_exchange(e) for e in sample),
    )
    print(f"Asking {s.model} to write your style guide...")
    client = anthropic.Anthropic()
    with client.messages.stream(
        model=s.model,
        max_tokens=32000,
        output_config={"effort": "high"},
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        sys.exit("The model declined to write the guide; try again or write data/persona.md by hand.")
    guide = "".join(b.text for b in msg.content if b.type == "text").strip()
    s.persona_path.write_text(guide + "\n")
    print(f"Wrote {s.persona_path}. Read it and fix anything that's off.")
    print(f"Fill in {s.about_path} so the twin knows basic facts about you.")


if __name__ == "__main__":
    main()
