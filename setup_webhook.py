#!/usr/bin/env python3
"""Point your Linq number's incoming texts at your server.

    python setup_webhook.py https://your-server.example.com

Prints the signing secret once; put it in .env as LINQ_WEBHOOK_SECRET.
"""

from __future__ import annotations

import asyncio
import sys

from twin.config import Settings
from twin.linq import Linq

EVENTS = ["message.received"]
WEBHOOK_VERSION = "2026-02-03"


async def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].startswith("https://"):
        sys.exit("usage: python setup_webhook.py https://your-public-server")
    s = Settings()
    linq = Linq(s.linq_api_key, s.linq_base_url)
    try:
        url = f"{sys.argv[1].rstrip('/')}/webhook?version={WEBHOOK_VERSION}"
        sub = await linq.create_webhook(url, EVENTS)
    finally:
        await linq.close()
    print(f"Subscribed {url}")
    print(f"\nAdd this to .env (it can't be shown again):\nLINQ_WEBHOOK_SECRET={sub.get('signing_secret')}")


if __name__ == "__main__":
    asyncio.run(main())
