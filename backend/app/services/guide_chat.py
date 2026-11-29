"""Travel-guide answers in the chat: find the destination's guide, search it, and let ``guide_answer`` check the reply.

An answer is always shown with the whole passage it came from. The checks cannot tell whether an answer reports its
quote correctly (in the measured run one answer left out a warning that was in the passage), so the traveller has to
be able to read the words around it.

Search is by words (BM25), which needs no extra package. ``GUIDE_SEARCH=meaning`` uses the optional local model,
which found more of the test answers; without its package, search stays by words.
"""
from __future__ import annotations

import os
from typing import Callable

from app.core import config
from app.integrations import wikivoyage_guide
from app.observability import recorder as observe
from app.rag import guide_chunks
from app.rag.search import WordIndex
from app.services import guide_answer

CREDIT = "Wikivoyage, CC BY-SA 4.0"


def enabled() -> bool:
    """Guides are read from the internet, so offline mode (REAL_DATA=0) has none."""
    return config.real_data_enabled() and config.env_bool("GUIDE_ANSWERS", True)


class Guides:
    def __init__(self, load: Callable[[str], dict | None] | None = None, embedder: Callable | None = None) -> None:
        self._load = load or wikivoyage_guide.load
        self._make_embedder = embedder
        self._embedder = None
        self._no_meaning = False

    def _meaning_index(self, passages: list[dict]):
        """The optional search by meaning, or None. A model that cannot be loaded is not tried again."""
        if os.environ.get("GUIDE_SEARCH", "").strip().lower() != "meaning" or self._no_meaning:
            return None
        try:
            from app.rag import embeddings
            if self._embedder is None:
                self._embedder = (self._make_embedder or embeddings.load)()
            return embeddings.MeaningIndex(passages, self._embedder)
        except Exception:                           # noqa: BLE001 - the optional model must never break the chat
            self._no_meaning = True
            return None

    def search(self, page: dict, question: str) -> list[dict]:
        passages = guide_chunks.passages(page)
        index = self._meaning_index(passages) or WordIndex(passages)
        return [passage for _, passage in index.search(question, guide_answer.TOP)]

    def ask(self, destination: str, question: str, llm) -> dict:
        """{"status", "page"?, ...}. "answered" also has answer, quote, passage and source. The other statuses:
        "no_guide", "no_ai", "not_found" and "rejected" (the reply failed a check, so it is not shown)."""
        page = self._load(destination) if destination else None
        if not page:
            return {"status": "no_guide"}
        about = {"title": page["title"], "url": page["url"], "revised": page.get("revised", "")}
        if llm is None or not llm.available("chat"):
            return {"status": "no_ai", "page": about}
        passages = self.search(page, question)
        got = guide_answer.ask(question, passages, llm)
        observe.event("guardrail", "guide_quote", "rejected" if got["status"] == "rejected" else "ok",
                      result=got["status"], reason=got.get("reason"))
        if got["status"] == "answered":
            used = next(p for p in passages if p["id"] == got["source"]["passage_id"])
            got["passage"] = used["text"]
        got.pop("reply", None)                      # a reply that failed a check goes no further
        return {**got, "page": about}


def shown_source(got: dict) -> dict:
    """What the page shows under a guide answer."""
    source, page = got["source"], got["page"]
    return {"page": page["title"], "section": source["section"], "url": source["url"], "quote": got["quote"],
            "passage": got["passage"], "revised": page["revised"], "credit": CREDIT}


def link(got: dict) -> dict | None:
    """The guide to read when there is no answer to show."""
    page = got.get("page")
    return {"page": page["title"], "url": page["url"], "revised": page["revised"], "credit": CREDIT} if page else None
