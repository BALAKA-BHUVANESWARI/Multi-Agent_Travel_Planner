"""The whole text of one Wikivoyage guide, with the address of the exact version read, for answering questions.

The text is CC BY-SA 4.0, so every answer shows its source. It is untrusted: it is cleaned when it is cut into
passages (``rag.guide_chunks``). A guide that was read is kept on disk for 30 days.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Callable

from app.core import cache
from app.integrations.wikivoyage import API
from app.observability import recorder as observe

MAX_TEXT_CHARS = 300_000


def _request(title: str, timeout: float = 8.0) -> dict:
    query = urllib.parse.urlencode({"action": "query", "prop": "extracts|revisions", "explaintext": 1,
                                    "exsectionformat": "wiki", "rvprop": "ids|timestamp", "titles": title,
                                    "redirects": 1, "format": "json", "formatversion": 2})
    request = urllib.request.Request(f"{API}?{query}", headers={"User-Agent": "travel-planner-demo/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as reply:      # noqa: S310
        return json.loads(reply.read().decode("utf-8"))


@observe.retrieval("wikivoyage.full_guide")
def load(title: str, fetch: Callable[[str], dict] | None = None) -> dict | None:
    """{"title", "url", "revised", "text"}, or None when there is no such guide or it could not be read."""
    key = f"wikivoyage-full-guide:v1:{title.lower()}"
    saved = cache.get(key)
    if saved is not None:
        return saved
    try:
        page = (fetch or _request)(title)["query"]["pages"][0]
        text = (page.get("extract") or "")[:MAX_TEXT_CHARS]
        if not text.strip():
            return None
        revision = page["revisions"][0]
        # the address is built here from the version number, so nothing in the reply can change where it points
        found = {"title": str(page.get("title") or title),
                 "url": f"https://en.wikivoyage.org/w/index.php?oldid={int(revision['revid'])}",
                 "revised": str(revision.get("timestamp") or "")[:10], "text": text}
    except Exception as error:                      # noqa: BLE001 - offline, rate limited or an odd reply
        observe.problem(error)
        return None
    cache.put(key, found)
    return found
