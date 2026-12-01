"""The ten headline measures, checked against hand-made records and saved files with answers worked out by hand."""
import json

import pytest

from app.evaluation import scores
from app.observability import scorecard
from app.observability.summary import plan_summary
from app.tests.test_observability.test_analytics import Book


def planned(book, trip, kind="plan", outcome="awaiting_approval", over=False, incomplete=(), **more):
    return book.run(kind, trip=trip, outcome=outcome, over_budget=over, incomplete=list(incomplete), **more)


# ------------------------------------------------------------------ 1. task completion
def test_completion_leaves_out_questions_and_stops_and_does_not_count_a_part_plan():
    book = Book()
    planned(book, "a")
    planned(book, "b", incomplete=["flight"])                              # a part plan is not a completed task
    book.run(status="failed")
    book.run(status="needs_info", outcome="needs_info")
    book.run(status="blocked", outcome="blocked")
    book.run("chat")                                                       # not a plan request
    out = scorecard.completion(book.data())
    assert (out["requests"], out["eligible"], out["completed"], out["partial"]) == (5, 3, 1, 1)
    assert out["share"] == pytest.approx(1 / 3, abs=1e-4) and out["share_of_all"] == 0.2
    assert out["stopped_by"] == {"needs_info": 1, "blocked": 1}


def test_nothing_to_measure_is_not_zero():
    card = scorecard.scorecard(Book().store, Book().data())
    for part in ("completion", "budget", "preferences", "hallucination"):
        assert card[part]["share"] is None
    assert card["tools"]["success_rate"] is None and card["latency"]["average_ms"] is None
    assert card["reliability"]["failure_rate"] is None and card["reliability"]["recovery_rate"] is None
    assert card["cost"]["tokens_per_trip"] is None and card["cost"]["money"] is None
    assert card["tests"]["search"] is None and card["tests"]["judge"] is None
    assert card["tests"]["planner"] is None
    assert [r["value"] for r in scorecard.rows(card)] == [None] * len(scorecard.rows(card))


# ------------------------------------------------------------------ 2 and 3
def test_budget_uses_each_trips_newest_plan_and_leaves_out_part_plans():
    book = Book()
    planned(book, "a", over=True, replans=2)
    planned(book, "a", "approve", over=False)                              # changed: now within budget
    planned(book, "b", over=True, replans=2)
    planned(book, "c", incomplete=["hotel"])
    book.run("approve", trip="a", outcome="cancelled")                     # no plan in it
    out = scorecard.budget(book.data())
    assert (out["trips"], out["within"], out["over"], out["incomplete"]) == (2, 1, 1, 1)
    assert out["share"] == 0.5 and out["needed_replan"] == 1 and out["within_after_replan"] == 0


def test_preference_matching_adds_up_counts_and_says_how_many_trips_have_none():
    book = Book()
    planned(book, "a", interests_asked=2, interests_met=1, activities_planned=6, activities_matching=3)
    planned(book, "b", interests_asked=2, interests_met=2, activities_planned=4, activities_matching=4)
    planned(book, "old")                                                   # recorded before this was noted
    out = scorecard.preferences(book.data())
    assert (out["trips"], out["trips_without_figure"], out["met"], out["asked"]) == (2, 1, 3, 4)
    assert out["share"] == 0.75 and out["activity_share"] == 0.7 and out["trips_all_met"] == 1


def _state(preferences, memory=None):
    days = [{"items": [{"type": "activity", "id": "c1", "tags": ["beach"]},
                       {"type": "activity", "id": "c2", "tags": ["food", "nature"]},
                       {"type": "meal", "tags": ["history"]},
                       {"type": "activity", "id": "c3"}]}]
    return {"status": "awaiting_approval", "constraints": {"preferences": preferences}, "memory": memory or {},
            "itinerary": {"days": days}}


def test_a_plan_records_how_many_interests_it_meets_but_never_which():
    found = plan_summary(_state(["beach", "history"]))
    assert (found["interests_asked"], found["interests_met"]) == (2, 1)      # a meal is not an activity
    assert (found["activities_planned"], found["activities_matching"]) == (3, 1)
    assert not any(word in json.dumps(found) for word in ("beach", "history", "food", "nature"))


@pytest.mark.parametrize("state", [_state([]), _state(["beach"], {"preferences": ["beach"]}),
                                   {"status": "needs_info", "constraints": {"preferences": ["beach"]}}])
def test_nothing_is_noted_without_interests_a_plan_or_when_saved_preferences_exist(state):
    assert not any(k.startswith(("interests_", "activities_")) for k in plan_summary(state))


# ------------------------------------------------------------------ 7 and 8
def test_tool_success_counts_not_possible_as_an_answer_and_every_retry_as_a_call():
    book = Book()
    run = book.run()
    book.span(run, "tool", "get_weather", "error", attempt=1)
    book.span(run, "tool", "get_weather", "ok", attempt=2)
    book.span(run, "tool", "search_flights", "not_possible", attempt=1)
    out = scorecard.tools(book.data())
    assert out["total"]["calls"] == 3 and out["total"]["errors"] == 1 and out["total"]["retries"] == 1
    assert out["total"]["success_rate"] == pytest.approx(2 / 3, abs=1e-4)
    weather = next(r for r in out["by_tool"] if r["tool"] == "get_weather")
    assert (weather["calls"], weather["ok"], weather["success_rate"]) == (2, 1, 0.5)


def test_recovery_is_the_share_of_requests_with_a_failure_that_still_finished_well():
    book = Book()
    fine = planned(book, "a")
    book.span(fine, "agent", "weather")
    book.span(fine, "agent", "writer", "not_needed")                       # did not run
    book.span(fine, "retrieval", "openstreetmap.places", "timeout")        # failed, but the plan finished
    book.span(fine, "retrieval", "wikivoyage.listings", "empty")           # found nothing: not a failure
    part = planned(book, "b", incomplete=["flight"])
    book.span(part, "agent", "flight", "degraded")
    crashed = book.run(status="failed")
    book.span(crashed, "agent", "budget", "error")
    asked = book.run(status="needs_info")
    book.span(asked, "tool", "resolve_place", "error")                     # ended with a question: not judged
    clean = planned(book, "c")
    book.span(clean, "tool", "get_weather", "not_possible")                # an answer, not a failure
    out = scorecard.reliability(book.data())
    assert (out["agent_runs"], out["agent_failures"]) == (3, 2)
    assert (out["requests"], out["recovered"], out["partly"], out["not_recovered"], out["asked"]) == (4, 1, 1, 1, 1)
    assert out["judged"] == 3 and out["recovery_rate"] == pytest.approx(1 / 3, abs=1e-4)
    kinds = {t["type"]: t for t in out["by_type"]}
    assert kinds["retrieval"]["recovery_rate"] == 1.0 and kinds["tool"]["recovery_rate"] is None
    assert {u["id"] for u in out["unrecovered"]} == {part, crashed}


# ------------------------------------------------------------------ 9 and 10
def test_average_latency_is_of_full_plans_only():
    book = Book()
    for ms in (1_000, 2_000, 9_000):
        book.run(ms=ms, outcome="awaiting_approval")
    book.run(ms=60_000, status="needs_info", outcome="needs_info")
    out = scorecard.latency(book.data())
    assert (out["count"], out["average_ms"], out["median_ms"]) == (3, 4_000, 2_000)


def _used(book):
    good = planned(book, "a")
    planned(book, "a", "approve", outcome="saved")                          # same trip: counted once
    failed = book.run(status="failed")
    talk = book.run("chat")
    for run, job, tokens in ((good, "writer", (1000, 500)), (failed, "activities", (3000, 500)),
                             (talk, "chat", (7000, 7000))):
        parent = book.span(run, "llm", job)
        book.span(run, "llm_call", "groq", parent=parent, model="m1", tokens_in=tokens[0], tokens_out=tokens[1])
    book.span(good, "retrieval", "live_prices.page", credits=4)


def test_cost_per_trip_includes_failed_requests_and_keeps_chat_apart():
    book = Book()
    _used(book)
    out = scorecard.trip_cost(book.data())
    assert (out["trips"], out["calls"], out["tokens"], out["tokens_per_trip"]) == (1, 2, 5000, 5000)
    assert (out["credits"], out["credits_per_trip"]) == (4, 4.0)
    assert out["other"]["calls"] == 1 and out["other"]["tokens_in"] == 7000
    assert out["money"] is None and out["money_note"] == "no price file is set"


def test_money_is_worked_out_only_from_your_own_prices(tmp_path, monkeypatch):
    prices = tmp_path / "prices.json"
    prices.write_text(json.dumps({"currency": "USD",
                                  "models": {"m1": {"input_per_million": 100, "output_per_million": 200}}}))
    monkeypatch.setenv("EVAL_PRICES", str(prices))
    book = Book()
    _used(book)
    money = scorecard.trip_cost(book.data())["money"]
    assert (money["currency"], money["partial"]) == ("USD", False)
    assert money["per_trip"] == pytest.approx(0.6)       # 4000 in at 100 and 1000 out at 200 a million
    prices.write_text("{}")
    broken = scorecard.trip_cost(book.data())
    assert broken["money"] is None and "price file" in broken["money_note"]


# ------------------------------------------------------------------ saved tests: 3, 4 and 5
def _search(**methods):
    rows = [{"answerable": True}] * 4 + [{"answerable": False}]
    return {"results": {name: {"label": name, "checked": checked, "rows": rows,
                               "all": {"questions": 4, "top1": top1, "top3": 3, "top5": 4, "mrr": 0.5}}
                        for name, (top1, checked) in methods.items()}}


def test_recall_and_mrr_come_from_the_saved_search_files(tmp_path, monkeypatch):
    assert scores.guide_search(tmp_path) is None
    (tmp_path / "results-meaning.json").write_text(json.dumps(_search(meaning=(3, False), bm25=(2, True))))
    (tmp_path / "results.json").write_text("not json")
    found = scores.guide_search(tmp_path)
    assert [m["method"] for m in found["methods"]] == ["bm25", "meaning"] and found["in_use"] == "bm25"
    first = found["methods"][0]
    assert (first["recall1"], first["recall3"], first["recall5"], first["mrr"]) == (0.5, 0.75, 1.0, 0.5)
    assert first["unanswerable"] == 1 and found["methods"][1]["marked_final"] is False
    monkeypatch.setenv("GUIDE_SEARCH", "meaning")
    assert scores.guide_search(tmp_path)["in_use"] == "meaning"


def test_faithfulness_comes_from_the_newest_finished_judged_run():
    def run(name, finished, **groups):
        return {"id": name, "finished": finished, "providers": {"groq": {"groups": groups}}}

    runs = [run("stopped", False, chat={"judged": 8, "judge_flagged": 0}),
            run("unjudged", True, chat={"judged": 0}),
            run("used", True, summary={"judged": 4, "judge_flagged": 1, "judged_by_itself": 4},
                chat={"judged": 8, "judge_flagged": 3})]
    found = scores.judged_answers(runs)
    assert (found["run"], found["judged"], found["faithful"], found["judged_by_itself"]) == ("used", 12, 8, 4)
    assert scores.judged_answers(runs[:2]) is None


def test_a_guide_test_with_unanswered_questions_is_not_shown(tmp_path):
    def save(name, **totals):
        (tmp_path / f"{name}.json").write_text(json.dumps({"id": name, "finished": "x", "totals": totals}))

    save("20261101-a", replied=65, without_reply=0)
    save("20261102-b", replied=7, without_reply=58)
    assert scores.guide_answers(tmp_path)["run"] == "20261101-a"


def test_the_planner_line_counts_unsupported_cases_in_its_share(tmp_path):
    assert scores.planner_cases(tmp_path) is None                          # no saved report: nothing made up
    planner = {"passed": 158, "failed": 0, "error": 0, "not_supported": 22, "not_run": 0, "total": 180,
               "pass_rate": 1.0}
    (tmp_path / "report.json").write_text(json.dumps(
        {"timestamp": "2026-12-01T11:46:39+05:30", "version": "abc1234",
         "summary": {"planner": planner, "self_check": {"passed": 92, "total": 92}}}))
    found = scores.planner_cases(tmp_path)
    assert (found["passed"], found["total"], found["not_supported"]) == (158, 180, 22)
    assert found["share"] == pytest.approx(158 / 180, abs=1e-4)            # never the report's 100% pass rate
    assert found["saved"] == "2026-12-01T11:46:39+05:30" and found["version"] == "abc1234"


def test_saved_preference_tests_are_read_from_the_evaluation_report(tmp_path):
    assert scores.preference_tests(tmp_path, tmp_path / "none.md")["measures"] == []
    (tmp_path / "report.json").write_text(json.dumps(
        {"metrics": {"activity": {"averages": {"preference_match_share": {"mean": 0.54, "cases": 9}}}}}))
    found = scores.preference_tests(tmp_path, tmp_path / "none.md")
    assert [(m["part"], m["mean"], m["cases"]) for m in found["measures"]] == [("activity", 0.54, 9)]
    assert found["saved"] and found["judge_mean"] is None
