"""Cut a whole travel guide into passages that remember their section, so an answer can say where it came from.

The planner's older ``wikivoyage.chunk`` is only used to pick a few tips: it keeps the first 40 paragraphs and loses
the first paragraph under a heading. This one keeps the whole page. The text is untrusted and cleaned the same way.
"""
from __future__ import annotations

import re

from app.core.security import sanitize_untrusted

HEADING = re.compile(r"^[ \t]*(={2,6})[ \t]*(.+?)[ \t]*\1[ \t]*$", re.M)
MAX_CHARS = 700
INTRO = "Introduction"


def sections(text: str) -> list[tuple[str, str]]:
    """(section path such as "See > Beaches", the text directly under that heading), in page order."""
    out, path, level_of, start = [], [INTRO], [1], 0
    for m in HEADING.finditer(text):
        out.append((" > ".join(path), text[start:m.start()]))
        level, name = len(m.group(1)), sanitize_untrusted(m.group(2), 80)
        while level_of and level_of[-1] >= level:
            level_of.pop()
            path.pop()
        if path == [INTRO]:
            path, level_of = [], []
        path.append(name)
        level_of.append(level)
        start = m.end()
    out.append((" > ".join(path), text[start:]))
    return [(name, body) for name, body in out if body.strip()]


def _pieces(line: str, max_chars: int) -> list[str]:
    """A line that is too long, cut after a sentence where possible, otherwise at a space."""
    out = []
    while len(line) > max_chars:
        cut = line.rfind(". ", 0, max_chars)
        cut = cut + 1 if cut > max_chars // 3 else line.rfind(" ", 0, max_chars)
        cut = cut if cut > 0 else max_chars
        out.append(line[:cut].strip())
        line = line[cut:].strip()
    return [*out, line] if line else out


def passages(page: dict, max_chars: int = MAX_CHARS) -> list[dict]:
    """``page``: {"title", "url", "text"}. Passages never run over from one section into the next."""
    out: list[dict] = []
    for section, body in sections(page.get("text") or ""):
        packed: list[str] = []
        for raw in body.split("\n"):
            line = sanitize_untrusted(raw, len(raw))
            for piece in _pieces(line, max_chars):
                if packed and len(packed[-1]) + 1 + len(piece) <= max_chars:
                    packed[-1] = f"{packed[-1]} {piece}"
                else:
                    packed.append(piece)
        for text in packed:
            out.append({"id": f"{page['title']}#{len(out) + 1}", "page": page["title"], "section": section,
                        "text": text, "url": page.get("url", "")})
    return out
