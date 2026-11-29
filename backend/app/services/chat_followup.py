"""Follow-up questions in the chat ("and the next one?", "how much is it?").

The server keeps no chat history. With each reply about a plan it hands the page a small ``carry`` record, and the
page sends back the last few with the next message. They are used for that one reply and thrown away.

Whatever comes back is untrusted: a browser can send anything. Earlier messages only help to tell what a new
question refers to. They never change a plan (change requests are read from the new message alone) and they are never
facts about it (an AI reply is still checked against the plan or the guide only).
"""
from __future__ import annotations

import re
from typing import Callable

from app.core import config

MAX_EXCHANGES = 3
MAX_REPLY = 600
# what a reply was about; "guide" is the travel guide, the rest is the traveller's own plan
TOPICS = ("day", "hotel", "transport", "budget", "weather", "food", "overview", "plan", "guide")


def carry(thread_id: str, you: str, reply: str, topic: str | None, day: int | None = None) -> dict:
    """What the page may send back with a later message."""
    about = {"kind": topic} if topic else None
    if about and topic == "day" and day is not None:
        about["day"] = day
    return {"thread_id": thread_id, "you": you, "reply": reply[:MAX_REPLY], "topic": about}


def _topic(raw) -> dict | None:
    if not isinstance(raw, dict) or raw.get("kind") not in TOPICS:
        return None
    day = raw.get("day")
    if raw["kind"] != "day":
        return {"kind": raw["kind"]}
    if isinstance(day, int) and not isinstance(day, bool) and 0 < day <= 99:
        return {"kind": "day", "day": day}
    return None


def clean(raw, thread_id: str | None, *, scrub: Callable[[str], str], allowed: Callable[[str], bool],
          private: Callable[[str], bool]) -> list[dict]:
    """The usable part of what the page sent: at most the last few exchanges, about this plan only. Anything with the
    wrong shape is dropped without an error, so old or odd history can never stop the chat from answering."""
    if not isinstance(raw, list) or not thread_id:
        return []
    out = []
    for item in raw[-MAX_EXCHANGES:]:
        if not isinstance(item, dict) or item.get("thread_id") != thread_id:
            continue
        you, reply = item.get("you"), item.get("reply")
        if not isinstance(you, str) or not isinstance(reply, str):
            continue
        if not you.strip() or len(you) > config.MAX_REQUEST_CHARS or len(reply) > MAX_REPLY:
            continue
        you = scrub(" ".join(you.split()))
        if private(you) or not allowed(you):
            continue
        out.append({"you": you, "reply": scrub(reply), "topic": _topic(item.get("topic"))})
    return out


# ------------------------------------------------------------------ does the new message point back?
# "it" that stands for nothing: "is it safe to drink the water?", "will it rain?"
_EMPTY_IT = re.compile(
    r"\bit (?:safe|possible|okay|ok|allowed|legal|easy|hard|difficult|worth|advisable|necessary|common|rude|true)\b"
    r"(?: (?:to|for|that)\b)?|\b(?:will|does|is|can) it (?:rain|raining|snow|get (?:hot|cold))\w*|"
    r"\b(?:how long|how much time) (?:does|will|would) it take\b|\bit costs? to\b", re.I)
# a word that stands for something named before
_STANDS_FOR = re.compile(r"\b(?:it|its|they|them|those|these)\b|\b(?:that|this|which|the same) (?:one|ones)\b", re.I)
_POINTS_BACK = re.compile(
    r"^(?:and|or|also)\b|^(?:what|how) about\b|\b(?:it|its|they|them|those|these|same|instead|else|another)\b|"
    r"\b(?:that|this|which|the) (?:one|ones)\b|\b(?:does|is|was|about|of|for|than) that\b|"
    r"\bthat(?:'s| cost| price| place| day)\b|\b(?:other|rest of)\b|\btoo\W*$", re.I)


def points_back(text: str) -> bool:
    """Does the message seem to lean on an earlier one? Only then are earlier messages passed to an AI model."""
    return bool(_POINTS_BACK.search(_EMPTY_IT.sub(" ", text)))


def stands_for_something(text: str) -> bool:
    """Does a word such as "it" or "those" stand for something named before? Without that, the new question can be
    looked up on its own."""
    return bool(_STANDS_FOR.search(_EMPTY_IT.sub(" ", text)))


# words that can stand around a pointer without naming anything: "and what about the next one then?"
_SMALL_WORDS = frozenset(
    "and or also so ok okay well now please what whats how which about the a an is are was does do did of for to too "
    "with me us you show tell give see there here".split())
_POINTERS = frozenset(
    "next previous prior following other others another again it its that thats those these this them they one ones "
    "same after before instead else last first second third fourth fifth".split())


def only_points_back(text: str) -> bool:
    """A message made only of pointing words ("and the next one?", "and again?", "then?"). With no earlier message to
    go on, there is nothing it can mean."""
    if re.search(r"\d", text):
        return False
    words = re.findall(r"[^\W\d_]+", text.lower().replace("'", "").replace("’", ""))
    if not words or any(w not in _SMALL_WORDS and w not in _POINTERS and w != "then" for w in words):
        return False
    # "then?" asks what comes next; "ok then" asks nothing
    return any(w in _POINTERS for w in words) or ("then" in words and text.rstrip().endswith("?"))


def anchor(history: list[dict], text: str) -> str | None:
    """The earlier message a follow-up hangs on: the latest one that does not point back itself."""
    said = [h["you"] for h in history if h["you"].lower() != text.lower()]
    if not said:
        return None
    return next((s for s in reversed(said) if not points_back(s) and not _bare_move(s)), said[0])


def guide_question(history: list[dict], text: str) -> str:
    """The question put to the travel guide: both the earlier question and the new one, in the traveller's words.
    Earlier replies are left out, so nothing an AI said can pass as part of the question."""
    earlier = anchor(history, text)
    return f"{earlier} Follow-up question: {text}" if earlier else text


def for_ai(history: list[dict]) -> list[dict]:
    return [{"traveller": h["you"], "reply": h["reply"]} for h in history]


# ------------------------------------------------------------------ follow-ups that need no AI
_LEAD = re.compile(r"^(?:(?:ok(?:ay)?|and|so|then|also|now|please)\b[\s,]*)*(?:(?:what|how) about\b\s*)?", re.I)
_SHOW = r"(?:(?:show|see|give)(?: me)?\s+)?"
_NEXT = re.compile(
    _SHOW + r"(?:(?:the )?next(?: (?:one|day))?|(?:the )?following (?:one|day)|(?:the )?day after(?: that)?|"
    r"(?:same for )?the one after(?: that)?|after that|what(?:'s| is| comes) (?:next|after(?: that| this)?)|"
    r"what (?:do we do|is on) (?:the )?(?:next day|day after(?: that)?))", re.I)
_PREVIOUS = re.compile(
    _SHOW + r"(?:(?:the )?previous(?: (?:one|day))?|(?:the )?day before(?: that)?|(?:the )?one before(?: that)?|"
    r"before that|go back(?: (?:one|a day))?|(?:one|a day) back|back (?:one|a day))", re.I)
_NUMBERS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
_DAY_WORD = re.compile(_SHOW + rf"(?:the )?day (?P<number>{'|'.join(_NUMBERS)})", re.I)
_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth")
_ORDINAL = re.compile(
    _SHOW + rf"(?:the )?(?P<which>{'|'.join(_ORDINALS)}|last|\d{{1,2}}(?:st|nd|rd|th))(?: (?:one|day))?", re.I)
_PRICE = re.compile(
    r"(?:how much (?:is|does|will|would) (?:it|that|this)(?: (?:cost|be|going to (?:cost|be)))?|"
    r"how much (?:are|do) they(?: cost)?|how much(?: for (?:it|that))?|"
    r"what(?:'s| is| does| will| would)? (?:it|that|its price|the price)(?: (?:cost|going to cost))?|"
    r"(?:the )?(?:price|cost)(?: (?:per|a|each) night)?|"
    r"(?:is (?:it|that)|how) (?:expensive|pricey|costly)(?: is (?:it|that))?)(?: (?:for )?(?:us|me))?", re.I)
_THAT_DAY = re.compile(r"\b(?:that|the same) day\b", re.I)
_ABOUT_THE_DAY = re.compile(
    r"\b(?:weather|rain|rainy|temperature|hot|cold|umbrella)\b|\b(?:what(?:'s| is| do we do| are we doing)|plan)\b",
    re.I)


def _core(text: str) -> str:
    """The message without polite lead-ins and end marks: "and what about the next one?" -> "the next one"."""
    core = _LEAD.sub("", " ".join(text.split()).strip(" ?!.")).strip()
    return re.sub(r"[\s,]+please$", "", core, flags=re.I)


def _bare_move(text: str) -> bool:
    core = _core(text)
    return any(p.fullmatch(core) for p in (_NEXT, _PREVIOUS, _DAY_WORD, _ORDINAL, _PRICE))


def day_wanted(history: list[dict], text: str, days: list[int]) -> int | None:
    """For a move from the day just shown ("next one", "go back one", "the third day"): the day number asked for,
    which may be one the plan does not have. None when this is not such a message."""
    about = (history[-1]["topic"] or {}) if history else {}
    if about.get("kind") != "day" or not days:
        return None
    core = _core(text)
    if _NEXT.fullmatch(core):
        return about["day"] + 1
    if _PREVIOUS.fullmatch(core):
        return about["day"] - 1
    spelled = _DAY_WORD.fullmatch(core)
    if spelled:
        return _NUMBERS.index(spelled["number"].lower()) + 1
    found = _ORDINAL.fullmatch(core)
    if not found:
        return None
    which = found["which"].lower()
    if which == "last":
        return days[-1]
    return _ORDINALS.index(which) + 1 if which in _ORDINALS else int(which[:-2])


def with_the_day(history: list[dict], text: str) -> str:
    """"Will it rain that day?" after a day was shown: the same question with the day's number."""
    about = (history[-1]["topic"] or {}) if history else {}
    if about.get("kind") == "day" and _THAT_DAY.search(text) and _ABOUT_THE_DAY.search(text):
        return _THAT_DAY.sub(f"day {about['day']}", text)
    return text


def is_price_question(text: str) -> bool:
    """"How much is it?": a price question that does not say of what."""
    return bool(_PRICE.fullmatch(_core(text)))
