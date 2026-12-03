#!/usr/bin/env python3
"""Text your twin from the terminal before putting it on a real number.

    python chat.py                      # as a stranger
    python chat.py --as +14155551234    # pretend to be a specific friend (uses your history with them)
"""

from __future__ import annotations

import argparse
import asyncio

from twin.brain import Twin
from twin.data import normalize_handle


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--as", dest="handle", default="", help="friend's phone number or email")
    args = ap.parse_args()
    twin = Twin()
    handle = normalize_handle(args.handle)
    history: list[dict] = []
    print(f"Texting {twin.s.name}'s twin. Ctrl+C to quit.\n")
    while True:
        try:
            text = input("you: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if not text:
            continue
        if history and not history[-1]["me"]:
            history[-1]["texts"].append(text)
        else:
            history.append({"me": False, "texts": [text]})
        texts = await twin.reply(history, handle)
        if not texts:
            print("   (left on read)")
            continue
        for t in texts:
            print(f"{twin.s.name}: {t}")
        history.append({"me": True, "texts": texts})


if __name__ == "__main__":
    asyncio.run(main())
