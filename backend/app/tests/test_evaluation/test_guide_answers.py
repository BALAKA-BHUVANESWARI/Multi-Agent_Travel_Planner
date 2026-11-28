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
    kwargs.setdefault("save", False)
    return guide_answers.run(dict(KEYS), provider="groq", db=str(tmp_path / "t.db"), transport=transport,
                             sleep=lambda s: None, **kwargs)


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


# ------------------------------------------------------------------ a daily limit, and going on later
def day_limit_after(good: int, sent: list):
    def transport(url, headers, body, timeout):
        sent.append(1)
        if len(sent) > good:
            return 429, {"error": {"message": "Rate limit reached on tokens per day (TPD): Limit 200000, Used 199000"}}
        return honest(url, headers, body, timeout)
    return transport


@pytest.fixture
def saved_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("EVAL_DIR", str(tmp_path / "evals"))
    return tmp_path


def test_a_daily_limit_stops_the_calls_at_once_without_waiting(tmp_path):
    sent, waits = [], []
    record = run(tmp_path, day_limit_after(3, sent), on_wait=lambda name, seconds: waits.append(seconds))
    assert len(sent) == record["calls_used"] == 4 and waits == []
    assert record["totals"]["replied"] == 3 and record["totals"]["without_reply"] == 62
    assert {i["why"] for i in record["items"][3:]} == {guide_answers.DAY_LIMIT_WHY}
    text = guide_answers.text(record)
    assert "62 of 65 questions have no reply" in text and "All 65 questions" not in text


def test_a_per_minute_limit_still_waits_and_goes_on(tmp_path):
    sent, waits = [], []

    def busy_once(url, headers, body, timeout):
        sent.append(1)
        if len(sent) == 1:
            return 429, {"error": {"message": "Rate limit reached on tokens per minute (TPM): Limit 8000"}}
        return honest(url, headers, body, timeout)

    record = run(tmp_path, busy_once, on_wait=lambda name, seconds: waits.append(seconds))
    assert record["totals"]["replied"] == 65 and waits == [60.0]


@pytest.mark.parametrize("message, daily", [
    ("on tokens per day (TPD): Limit 200000", True), ("requests per day (RPD)", True),
    ("quotaId: GenerateRequestsPerDayPerProjectPerModel", True), ("tokens per minute (TPM)", False),
    ("You exceeded your current quota", False),
])
def test_which_limits_count_as_daily(message, daily):
    assert bool(guide_answers._PER_DAY.search(message)) is daily


def test_continuing_asks_only_the_questions_without_a_reply(saved_runs):
    sent: list = []
    first = run(saved_runs, day_limit_after(5, sent), save=True)
    later: list = []

    def counted(*args):
        later.append(1)
        return honest(*args)

    second = run(saved_runs, counted, save=True, resume=True)
    assert len(later) == second["calls_used"] == 60 and second["totals"]["replied"] == 65
    assert second["continues"] == first["id"] and second["kept"] == 5
    assert [i["id"] for i in second["items"]] == [q["id"] for q in QUESTIONS]
    assert all(i["from_run"] == first["id"] for i in second["items"][:5])
    assert "5 replies were kept" in guide_answers.text(second) and "All 65 questions" in guide_answers.text(second)


def test_nothing_is_kept_when_what_is_sent_or_the_model_has_changed(saved_runs, monkeypatch):
    run(saved_runs, honest, save=True)
    asked: list = []

    def counted(*args):
        asked.append(1)
        return honest(*args)

    assert run(saved_runs, counted, resume=True)["calls_used"] == 0                 # all 65 are there already
    other_model = guide_answers.run({**KEYS, "GROQ_MODEL": "another-model"}, provider="groq", search="bm25",
                                    pause=0, db=str(saved_runs / "t.db"), transport=counted,
                                    sleep=lambda s: None, save=False, resume=True)
    assert other_model["calls_used"] == 65 and other_model["kept"] == 0
    monkeypatch.setattr(guide_answers.guide_answer, "SYSTEM", "different instructions")
    changed = run(saved_runs, counted, resume=True)
    assert changed["kept"] == 0 and changed["calls_used"] == 65


def test_a_run_saved_before_setups_were_noted_is_continued_only_when_unchanged(tmp_path):
    old = {"id": "20261129-013536-0332", "provider": "groq", "search": "meaning", "only": "all",
           "version": guide_answers.FIRST_RUN_CODE, "items": []}
    (tmp_path / f"{old['id']}.json").write_text(json.dumps(old), encoding="utf-8")
    (tmp_path / "z-broken.json").write_text("not json", encoding="utf-8")
    find = guide_answers.earlier_run
    assert find("groq", "meaning", "all", guide_answers.FIRST_RUN_SETUP, tmp_path)["id"] == old["id"]
    assert find("groq", "meaning", "all", "0" * 16, tmp_path) is None
    assert find("groq", "bm25", "all", guide_answers.FIRST_RUN_SETUP, tmp_path) is None


@pytest.mark.parametrize("quote, marked", [
    ("rentals are around ₹350 a day", True),
    ("Usually rentals are around ₹350 a day in season", True),   # holds the marked text
    ("are around ₹350 a day", True),                            # the larger part of it
    ("a day", False),                                           # a scrap of it
    ("rentals are cheap", False),
])
def test_when_a_quote_counts_as_a_marked_answer(quote, marked):
    assert guide_answers.marked_quote(quote, ["Rentals are around ₹350 a day"]) is marked
