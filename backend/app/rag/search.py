"""Word matching over guide passages: BM25, the usual strong baseline for search by words. Offline, no packages.

Its settings are the common defaults and were not tuned on the test questions.
"""
from __future__ import annotations

import math
from collections import Counter

from app.rag.vector_store import tokenize

K1, B = 1.5, 0.75
# words that make a question a question, and say nothing about its subject
_ASKING = frozenset("what when where which who why how do does did am my me we our there here any some should would "
                    "could may might much many will if about get go take them they their he she his her".split())


def words(text: str) -> list[str]:
    """Lower-case words without filler and question words; a plural "s" is folded ("temples" = "temple")."""
    return [t[:-1] if len(t) > 3 and t.endswith("s") and not t.endswith("ss") else t
            for t in tokenize(text) if t not in _ASKING]


def searchable(passage: dict) -> str:
    """The section name counts too: a passage under "Stay safe" is about safety even when it never says so."""
    return f"{passage.get('section', '')} {passage['text']}"


class WordIndex:
    def __init__(self, passages: list[dict]) -> None:
        self.passages = passages
        self.counts = [Counter(words(searchable(p))) for p in passages]
        self.lengths = [sum(c.values()) for c in self.counts]
        self.mean = (sum(self.lengths) / len(self.lengths)) if passages else 0.0
        seen: Counter = Counter()
        for counts in self.counts:
            seen.update(counts.keys())
        total = len(passages)
        self.idf = {t: math.log(1 + (total - n + 0.5) / (n + 0.5)) for t, n in seen.items()}

    def search(self, query: str, k: int = 5) -> list[tuple[float, dict]]:
        """(score, passage), best first; passages sharing no word with the question are left out."""
        asked = set(words(query))
        scored = []
        for n, counts in enumerate(self.counts):
            score = 0.0
            for term in asked & counts.keys():
                often = counts[term]
                score += self.idf[term] * often * (K1 + 1) / (
                    often + K1 * (1 - B + B * self.lengths[n] / (self.mean or 1)))
            if score > 0:
                scored.append((score, n))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [(round(score, 4), self.passages[n]) for score, n in scored[:k]]
