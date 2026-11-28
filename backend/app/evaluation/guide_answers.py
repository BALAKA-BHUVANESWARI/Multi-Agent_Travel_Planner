"""How often the guide answers are right, and how often "not enough information" is said when it should be.

The questions and guides are the fixed files of the search test: questions the guide answers (with the text that
answers each marked) and questions it cannot answer. Search results are fixed, so only the AI differs between runs.
What code can score: whether a question was answered, whether the quote is a marked answer text, and whether an
unanswerable question was refused. Whether an answer is right needs a person to read it: the report lists them all.
"""
from __future__ import annotations

import json
import random
import statistics
import time
from pathlib import Path
from typing import Callable

from app.core import config
from app.evaluation import live, results, retrieval
from app.rag import guide_chunks
from app.services import guide_answer

SEARCHES = ("meaning", "bm25")
PAUSE = 8.0                                    # a question with its passages is long: stay under per-minute limits


class NoSearchResults(Exception):
    pass


def folder() -> Path:
    return results.folder() / "answers"


def found_passages(search: str, pages: dict, questions: list[dict], saved: Path | None = None) -> dict:
    """Question id -> the passages search put first. "meaning" reads the ids saved by the search test (so the local
    model is not needed here); "bm25" searches now."""
    cut = {name: guide_chunks.passages(page) for name, page in pages.items()}
    if search == "bm25":
        rows = retrieval.run_method(retrieval.METHODS["bm25"][1], pages, questions)
    else:
        saved = saved or results.folder() / "retrieval" / "results-meaning.json"
        try:
            rows = json.loads(saved.read_text(encoding="utf-8"))["results"]["meaning"]["rows"]
        except (OSError, ValueError, KeyError) as error:
            raise NoSearchResults(f"No saved search-by-meaning results at {saved}.") from error
    ids = {r["id"]: r["found"] for r in rows}
    out = {}
    for q in questions:
        by_id = {p["id"]: p for p in cut[q["page"]]}
        if q["id"] not in ids or any(i not in by_id for i in ids[q["id"]]):
            raise NoSearchResults("The saved search results do not fit the current guides and questions. "
                                  "Run the search test again.")
        out[q["id"]] = [by_id[i] for i in ids[q["id"]]][:guide_answer.TOP]
    return out


def marked_quote(quote: str, evidence: list[str]) -> bool:
    """Whether the quote holds a marked answer text, or is the larger part of one."""
    said = retrieval.plain(quote)
    return any((e := retrieval.plain(text)) in said or (said in e and 2 * len(said) >= len(e)) for text in evidence)


def outcome(question: dict, passages: list[dict], got: dict) -> str:
    """One word for what happened, as far as code can tell."""
    if got["status"] == "no_ai":
        return "no_reply"
    answered = got["status"] == "answered"
    if not question["evidence"]:
        return "wrongly_answered" if answered else "rightly_refused"
    if answered:
        return "answered_marked" if marked_quote(got["quote"], question["evidence"]) else "answered_unmarked"
    given = any(retrieval.answers(p["text"], question["evidence"]) for p in passages)
    return "missed" if given else "refused_search_missed"


def tally(items: list[dict]) -> dict:
    done = [i for i in items if i["outcome"] not in ("no_reply", "not_run")]
    yes = [i for i in done if i["answerable"]]
    no = [i for i in done if not i["answerable"]]

    def count(rows: list[dict], *names: str) -> int:
        return sum(i["outcome"] in names for i in rows)

    times = [i["seconds"] for i in done if i.get("seconds") is not None]
    return {"questions": len(items), "replied": len(done),
            "answerable": len(yes), "answered_marked": count(yes, "answered_marked"),
            "answered_unmarked": count(yes, "answered_unmarked"), "missed": count(yes, "missed"),
            "refused_search_missed": count(yes, "refused_search_missed"),
            "unanswerable": len(no), "rightly_refused": count(no, "rightly_refused"),
            "wrongly_answered": count(no, "wrongly_answered"),
            "rejected_by_checks": sum(i["status"] == "rejected" for i in done),
            "median_seconds": round(statistics.median(times), 2) if times else None}


def run(env, *, provider: str, search: str, limit: int = live.MAX_CALLS, pause: float = PAUSE,
        db: str | None = None, transport=None, sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic, on_item: Callable[[dict], None] = lambda item: None,
        on_wait: Callable[[str, float], None] = lambda name, seconds: None, only: str = "all",
        saved: Path | None = None, save: bool = True) -> dict:
    """Ask every question once. The record is written after each question, so a stopped run keeps what it had."""
    pages, questions = retrieval.load()
    if only != "all":
        questions = [q for q in questions if q["split"] == only]
    passages = found_passages(search, pages, questions, saved)
    budget = live.Budget(limit)
    store = live.LiveStore(db or config.db_path(), budget)
    state = live._Run(env, store, budget, transport, sleep, pause, lambda item: None, random.Random(0), clock)
    state.on_wait = on_wait
    record = {"id": results.new_id(), "provider": provider, "model": "", "search": search, "only": only,
              "limit": budget.limit, "calls_used": 0, "finished": False, "version": results.code_version(),
              "items": [], "call_log": []}

    def keep() -> None:
        record["calls_used"], record["model"] = budget.used, state.models.get(provider, "")
        record["call_log"], record["totals"] = list(state.call_log), tally(record["items"])
        if save:
            folder().mkdir(parents=True, exist_ok=True)
            (folder() / f"{record['id']}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1),
                                                           encoding="utf-8")

    try:
        state.router(provider)
        for q in questions:
            item = {"id": q["id"], "split": q["split"], "page": q["page"], "question": q["question"],
                    "answerable": bool(q["evidence"])}
            why = state.ready(provider)
            if not why:
                router = state.fresh(provider)
                state.job, state.case, sent = "guide_answer", q["id"], len(state.call_log)
                started = clock()
                got = guide_answer.ask(q["question"], passages[q["id"]], router)
                if got["status"] == "no_ai":
                    asked = state.unused_reply(sent)
                    if state.blocked:
                        why = "the call limit for this run was reached"
                    else:
                        state.silent[provider] = state.silent.get(provider, 0) + 1
                        why = state.failure(router)
                        if not asked:
                            why = f"no call was made: {why}"
                    item.update(status="no_ai", outcome="not_run" if state.blocked or not asked else "no_reply",
                                why=why)
                else:
                    state.silent[provider] = 0
                    item.update(got, outcome=outcome(q, passages[q["id"]], got),
                                seconds=round(max(0.0, clock() - started), 2))
            else:
                item.update(status="no_ai", outcome="not_run", why=why)
            record["items"].append(item)
            on_item(item)
            keep()
        record["finished"] = True
    finally:
        keep()
        store.close()
    return record


def _of(part: int, whole: int) -> str:
    return f"{part} of {whole}" if whole else "no data"


def text(record: dict) -> str:
    lines = ["# Answers from travel guides", "",
             f"- Provider: {record['provider']} ({record['model']}); search: {record['search']}; "
             f"first {guide_answer.TOP} passages; code {record['version']}.",
             f"- AI calls: {record['calls_used']} of {record['limit']}. "
             + ("Every question was tried." if record["finished"] else "**The run stopped early.**"),
             "", "| | All questions | Test half only |", "|---|---|---|"]
    all_, test = tally(record["items"]), tally([i for i in record["items"] if i["split"] == "test"])

    def row(label: str, key: str, whole: str) -> None:
        lines.append(f"| {label} | {_of(all_[key], all_[whole])} | {_of(test[key], test[whole])} |")

    row("Got a reply from the AI", "replied", "questions")
    row("Guide has the answer: answered, quoting a marked answer", "answered_marked", "answerable")
    row("Guide has the answer: answered with another quote (read these)", "answered_unmarked", "answerable")
    row("Guide has the answer: refused although a marked passage was given", "missed", "answerable")
    row("Guide has the answer: refused, search had not found it", "refused_search_missed", "answerable")
    row("Guide has no answer: rightly said not enough", "rightly_refused", "unanswerable")
    row("Guide has no answer: answered anyway", "wrongly_answered", "unanswerable")
    row("Replies the checks would not show", "rejected_by_checks", "replied")
    lines += ["", f"Middle time for a question: {all_['median_seconds']} s (waits for rate limits included).",
              "", "**These are not accuracy figures.** A quote from the guide can still be the wrong answer, and the "
              "answer can misreport it. Read every answer below before saying how many are right.", ""]
    for title, wanted in (("Answered although the guide has no answer", ("wrongly_answered",)),
                          ("Answered with another quote", ("answered_unmarked",)),
                          ("Answered, quoting a marked answer", ("answered_marked",))):
        mine = [i for i in record["items"] if i["outcome"] in wanted]
        lines += [f"## {title} ({len(mine)})", ""]
        for i in mine:
            lines += [f"- **{i['id']}** {i['question']}", f"  - Answer: {i['answer']}",
                      f"  - Quote ({i['source']['page']}, {i['source']['section']}): {i['quote']}"]
        lines.append("")
    rejected = [i for i in record["items"] if i["status"] == "rejected"]
    if rejected:
        lines += [f"## Not shown by the checks ({len(rejected)})", ""]
        lines += [f"- **{i['id']}** {i['reason']}: {json.dumps(i['reply'], ensure_ascii=False)[:500]}"
                  for i in rejected]
        lines.append("")
    lines.append("Guide text: Wikivoyage, CC BY-SA 4.0.")
    return "\n".join(lines)
