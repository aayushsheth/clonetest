#!/usr/bin/env python3
"""Blind test: can you tell your real reply from the twin's?

Takes recent real exchanges the twin has never seen as examples, asks the twin to reply,
and shows you both shuffled. ~50% correct means the twin is indistinguishable from you.

    python blind_test.py --n 20
"""

from __future__ import annotations

import argparse
import asyncio
import random

from twin.brain import Twin
from twin.data import format_exchange


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    twin = Twin()
    dms = [e for e in twin.exchanges if not e.is_group]
    held_out = random.Random(args.seed).sample(dms[-max(200, args.n) :], min(args.n, len(dms)))
    exclude = {e.id for e in held_out}
    rng = random.Random(args.seed + 1)
    correct = asked = 0

    for i, ex in enumerate(held_out, 1):
        fake = await twin.reply(ex.context, ex.handle, exclude=exclude)
        if not fake:
            continue
        options = [("real", ex.reply), ("twin", fake)]
        rng.shuffle(options)
        context_only = format_exchange(type(ex)(**{**ex.__dict__, "reply": []}))
        print(f"\n--- {i}/{len(held_out)} ---\n{context_only}")
        for label, (_, texts) in zip("AB", options):
            print(f"\n  {label}:")
            for t in texts:
                print(f"     {t}")
        guess = ""
        while guess not in {"a", "b"}:
            guess = input("\nWhich one did YOU send? [a/b] ").strip().lower()
        picked = options[0 if guess == "a" else 1][0]
        asked += 1
        correct += picked == "real"
        print("correct" if picked == "real" else "fooled you, that was the twin")

    if asked:
        pct = 100 * correct / asked
        print(f"\nYou spotted your real text {correct}/{asked} times ({pct:.0f}%). 50% = indistinguishable.")


if __name__ == "__main__":
    asyncio.run(main())
