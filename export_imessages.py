#!/usr/bin/env python3
"""Export your iMessage history to a JSONL file.

Run this ON YOUR MAC (it reads ~/Library/Messages/chat.db). Standard library only,
so no install needed:

    python3 export_imessages.py --out data/messages.jsonl

Your terminal app needs Full Disk Access:
System Settings -> Privacy & Security -> Full Disk Access -> enable Terminal (or iTerm).

Each output line is one message:
    {"chat_id", "is_group", "chat_name", "sender", "is_from_me", "text", "ts", "has_attachment"}
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sqlite3
import sys
from pathlib import Path

DEFAULT_DB = Path.home() / "Library" / "Messages" / "chat.db"
APPLE_EPOCH = 978307200  # 2001-01-01 in unix seconds
OBJ_REPLACEMENT = "￼"  # placeholder char iMessage puts where an attachment sits

QUERY = """
SELECT
    m.ROWID                    AS rowid,
    m.text                     AS text,
    m.attributedBody           AS body,
    m.is_from_me               AS is_from_me,
    m.date                     AS date,
    m.associated_message_type  AS assoc_type,
    m.item_type                AS item_type,
    m.cache_has_attachments    AS has_attachment,
    h.id                       AS sender,
    c.chat_identifier          AS chat_identifier,
    c.style                    AS style,
    c.display_name             AS display_name
FROM message m
JOIN chat_message_join cmj ON cmj.message_id = m.ROWID
JOIN chat c                ON c.ROWID = cmj.chat_id
LEFT JOIN handle h         ON h.ROWID = m.handle_id
ORDER BY c.ROWID, m.date
"""


def decode_attributed_body(blob: bytes | None) -> str | None:
    """Newer macOS versions leave `text` NULL and store it in a typedstream blob."""
    if not blob:
        return None
    try:
        idx = blob.index(b"NSString")
    except ValueError:
        return None
    content = blob[idx + len(b"NSString") + 5 :]
    if not content:
        return None
    length, start = content[0], 1
    if length == 0x81:
        length, start = int.from_bytes(content[1:3], "little"), 3
    elif length == 0x82:
        length, start = int.from_bytes(content[1:4], "little"), 4
    return content[start : start + length].decode("utf-8", errors="replace")


def apple_time(value: int | None) -> str | None:
    if value is None:
        return None
    seconds = value / 1e9 if value > 1e12 else value  # ns on modern macOS, s on old
    return dt.datetime.fromtimestamp(seconds + APPLE_EPOCH, tz=dt.timezone.utc).isoformat()


def snapshot(db_path: Path) -> sqlite3.Connection:
    """Copy the live DB into memory so we never lock or touch Messages' own file."""
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    mem = sqlite3.connect(":memory:")
    src.backup(mem)
    src.close()
    mem.row_factory = sqlite3.Row
    return mem


def export(db_path: Path, out_path: Path, since: str | None, include_groups: bool) -> dict:
    conn = snapshot(db_path)
    since_ts = dt.datetime.fromisoformat(since).replace(tzinfo=dt.timezone.utc) if since else None
    counts = {"messages": 0, "from_me": 0, "chats": set(), "skipped_reactions": 0}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        for row in conn.execute(QUERY):
            if row["assoc_type"]:  # tapbacks / reactions / edits
                counts["skipped_reactions"] += 1
                continue
            if row["item_type"]:  # group renames, participant changes, etc.
                continue
            is_group = row["style"] == 43
            if is_group and not include_groups:
                continue
            ts = apple_time(row["date"])
            if since_ts and ts and dt.datetime.fromisoformat(ts) < since_ts:
                continue

            text = row["text"] or decode_attributed_body(row["body"]) or ""
            text = text.replace(OBJ_REPLACEMENT, "").strip()
            has_attachment = bool(row["has_attachment"])
            if not text and not has_attachment:
                continue

            is_me = bool(row["is_from_me"])
            record = {
                "chat_id": row["chat_identifier"],
                "is_group": is_group,
                "chat_name": row["display_name"] or None,
                "sender": "me" if is_me else (row["sender"] or row["chat_identifier"]),
                "is_from_me": is_me,
                "text": text,
                "ts": ts,
                "has_attachment": has_attachment,
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            counts["messages"] += 1
            counts["from_me"] += int(is_me)
            counts["chats"].add(row["chat_identifier"])

    counts["chats"] = len(counts["chats"])
    return counts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", type=Path, default=DEFAULT_DB, help="path to chat.db")
    ap.add_argument("--out", type=Path, default=Path("data/messages.jsonl"))
    ap.add_argument("--since", help="only export messages on/after this date, e.g. 2023-01-01")
    ap.add_argument("--include-groups", action="store_true", help="also export group chats")
    args = ap.parse_args()

    if not args.db.exists():
        sys.exit(f"Can't find {args.db}. Are you running this on your Mac?")
    try:
        counts = export(args.db, args.out, args.since, args.include_groups)
    except sqlite3.OperationalError as e:
        sys.exit(
            f"Couldn't open the Messages database ({e}).\n"
            "Give your terminal Full Disk Access: System Settings -> Privacy & Security -> "
            "Full Disk Access, then restart the terminal."
        )
    print(
        f"Exported {counts['messages']:,} messages ({counts['from_me']:,} from you) "
        f"across {counts['chats']:,} chats to {args.out}"
    )
    print(f"Skipped {counts['skipped_reactions']:,} tapbacks/reactions.")
    print(f"This file is private. Keep it out of git (data/ is already in .gitignore).")
    os.chmod(args.out, 0o600)


if __name__ == "__main__":
    main()
