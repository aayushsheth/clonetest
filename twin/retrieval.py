"""Tiny BM25 index: find your past replies to messages most like the one just received."""

from __future__ import annotations

import math
import re
from collections import Counter

from .data import Exchange

TOKEN_RE = re.compile(r"[a-z0-9']+|[\U0001f300-\U0001faff]")


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


class ExchangeIndex:
    def __init__(self, exchanges: list[Exchange], k1: float = 1.4, b: float = 0.75):
        self.exchanges = exchanges
        self.k1, self.b = k1, b
        self.docs = [Counter(tokenize(e.key_text())) for e in exchanges]
        self.lens = [sum(d.values()) for d in self.docs]
        self.avg_len = (sum(self.lens) / len(self.lens)) if self.lens else 1.0
        df: Counter = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}
        self.by_handle: dict[str, list[int]] = {}
        for i, e in enumerate(exchanges):
            self.by_handle.setdefault(e.handle, []).append(i)

    def _score(self, q: list[str], i: int) -> float:
        d, dl, s = self.docs[i], self.lens[i], 0.0
        for t in q:
            f = d.get(t)
            if f:
                s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avg_len))
        return s

    def search(
        self,
        query: str,
        k: int = 12,
        handle: str | None = None,
        exclude: set[str] | None = None,
        handle_boost: float = 1.5,
    ) -> list[Exchange]:
        q = tokenize(query)
        if not q:
            return []
        exclude = exclude or set()
        scored = []
        for i, e in enumerate(self.exchanges):
            if e.id in exclude:
                continue
            s = self._score(q, i)
            if s <= 0:
                continue
            if handle and e.handle == handle:
                s *= handle_boost
            scored.append((s, i))
        scored.sort(reverse=True)
        return [self.exchanges[i] for _, i in scored[:k]]

    def recent_with(self, handle: str, k: int = 8, exclude: set[str] | None = None) -> list[Exchange]:
        """Your most recent real exchanges with this specific person."""
        exclude = exclude or set()
        idxs = [i for i in self.by_handle.get(handle, []) if self.exchanges[i].id not in exclude]
        return [self.exchanges[i] for i in idxs[-k:]]
