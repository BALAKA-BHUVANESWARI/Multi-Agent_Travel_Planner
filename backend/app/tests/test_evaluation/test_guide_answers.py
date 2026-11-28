"""The test of guide answers, run here with a pretend provider (no internet, no keys)."""
import json

import pytest

from app.evaluation import guide_answers, retrieval
from app.tests.test_evaluation.test_live import KEYS, reply

PAGES, QUESTIONS = retrieval.load()


def honest(url, headers, body, timeout):
    """A pretend AI that reads the passages: it quotes a marked answer when one is there, else says no."""
    user = json.loads(body["messages"][1]["content"][len("<user_data>"):-len("</user_data>")])
    question = next(q for q in QUESTIONS if q["question"] == user["question"])
    for passage in user["passages"]:
        for marked in question["evidence"]:
            if retrieval.answers(passage["text"], [marked]):
                text = " ".join(passage["text"].split())
                start = text.lower().index(retrieval.plain(marked))
                quote = text[start:start + len(retrieval.plain(marked))]
                return reply({"found": True, "answer": "The guide says so.", "passage": passage["number"],
                              "quote": quote})
    return reply({"found": False})


def run(tmp_path, transport, **kwargs):
    kwargs.setdefault("search", "bm25")
    kwargs.setdefault("pause", 0)
    return guide_answers.run(dict(KEYS), provider="groq", db=str(tmp_path / "t.db"), transport=transport,
                             sleep=lambda s: None, save=False, **kwargs)


def test_every_question_is_asked_once_and_sorted_by_what_happened(tmp_path):
    record = run(tmp_path, honest)
    totals = record["totals"]
    assert record["finished"] and record["calls_used"] == totals["replied"] == len(QUESTIONS) == 65
    assert totals["answerable"] == 50 and totals["unanswerable"] == 15 and totals["rightly_refused"] == 15
    # what BM25 puts in the first five is what the search test measured
    found = retrieval.evaluate(["bm25"])["bm25"]["all"]["top5"]
    assert totals["answerable"] - totals["refused_search_missed"] == found
    assert totals["answered_marked"] + totals["rejected_by_checks"] == found
    assert totals["answered_unmarked"] == 0


def test_an_ai_that_always_answers_shows_up(tmp_path):
    def eager(url, headers, body, timeout):
        user = json.loads(body["messages"][1]["content"][len("<user_data>"):-len("</user_data>")])
        quote = " ".join(user["passages"][0]["text"].split()[:6])
        return reply({"found": True, "answer": "Yes.", "passage": 1, "quote": quote})

    totals = run(tmp_path, eager)["totals"]
    assert totals["rightly_refused"] == 0
    assert totals["wrongly_answered"] + totals["rejected_by_checks"] >= 15
    assert totals["answered_marked"] < 50


def test_the_call_limit_is_never_passed_and_the_rest_is_marked_not_run(tmp_path):
    sent = []

    def counted(*args):
        sent.append(1)
        return honest(*args)

    record = run(tmp_path, counted, limit=4)
    assert len(sent) == record["calls_used"] == 4
    assert record["totals"]["replied"] == 4
    assert [i["outcome"] for i in record["items"][4:]] == ["not_run"] * 61


def test_a_silent_provider_is_given_up_on(tmp_path):
    record = run(tmp_path, lambda *args: (503, {}))
    assert record["totals"]["replied"] == 0 and record["calls_used"] < 20
    assert [i["outcome"] for i in record["items"][:3]] == ["no_reply"] * 3
    assert {i["outcome"] for i in record["items"][3:]} == {"not_run"}


def test_saved_meaning_results_are_used_and_must_fit_the_guides(tmp_path):
    rows = retrieval.evaluate(["bm25"])["bm25"]["rows"]
    saved = tmp_path / "results-meaning.json"
    saved.write_text(json.dumps({"results": {"meaning": {"rows": rows}}}), encoding="utf-8")
    found = guide_answers.found_passages("meaning", PAGES, QUESTIONS, saved)
    assert [p["id"] for p in found[QUESTIONS[0]["id"]]] == rows[0]["found"][:5]
    rows[0]["found"] = ["Goa#99999"]
    saved.write_text(json.dumps({"results": {"meaning": {"rows": rows}}}), encoding="utf-8")
    with pytest.raises(guide_answers.NoSearchResults):
        guide_answers.found_passages("meaning", PAGES, QUESTIONS, saved)
    with pytest.raises(guide_answers.NoSearchResults):
        guide_answers.found_passages("meaning", PAGES, QUESTIONS, tmp_path / "missing.json")


def test_the_record_and_report_hold_no_key_and_say_the_figures_are_not_accuracy(tmp_path):
    def refuses(url, headers, body, timeout):
        return 401, {"error": {"message": f"bad key {KEYS['GROQ_API_KEY']}"}}

    for record in (run(tmp_path, refuses), run(tmp_path, honest, only="test")):
        text = guide_answers.text(record)
        assert "not accuracy figures" in text and "CC BY-SA" in text
        assert all(key not in text + json.dumps(record) for key in KEYS.values())
    assert record["totals"]["questions"] == sum(q["split"] == "test" for q in QUESTIONS)


@pytest.mark.parametrize("quote, marked", [
    ("rentals are around ₹350 a day", True),
    ("Usually rentals are around ₹350 a day in season", True),   # holds the marked text
    ("are around ₹350 a day", True),                            # the larger part of it
    ("a day", False),                                           # a scrap of it
    ("rentals are cheap", False),
])
def test_when_a_quote_counts_as_a_marked_answer(quote, marked):
    assert guide_answers.marked_quote(quote, ["Rentals are around ₹350 a day"]) is marked
