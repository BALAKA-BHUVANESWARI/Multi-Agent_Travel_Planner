"""The speed test itself, run offline with the built-in data."""
from app.evaluation import speed


def test_a_plan_is_timed_without_changing_it(make):
    planner = make()
    got = speed.one_plan(planner, "Goa", sleep=lambda s: None)
    assert got["status"] == "awaiting_approval" and not got["error"] and got["background_finished"]
    assert got["seconds"] > 0 and got["sights"] > 0
    assert {"intake", "activities", "budget"} <= {a["name"] for a in got["agents"]}


def test_a_failed_plan_is_a_result(make, monkeypatch):
    def broken(self, *a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(speed.PlannerService, "plan", broken)
    got = speed.one_plan(make(), "Goa", sleep=lambda s: None)
    assert got["error"] == "RuntimeError" and got["status"] == "failed"


def _lookup(name, status, seconds):
    return {"name": name, "status": status, "seconds": seconds, "after_plan": False}


def _plan(place, seconds, lookups, restaurants=3, error=""):
    return {"place": place, "seconds": seconds, "error": error, "restaurants": restaurants, "sights": 5,
            "agents": [{"name": "activities", "seconds": seconds - 1}, {"name": "activities", "seconds": 1},
                       {"name": "budget", "seconds": 0.01}], "lookups": lookups}


def test_the_summary_counts_waits_failures_and_how_soon_lookups_answered():
    plans = [_plan("Goa", 10, [_lookup("map", "ok", 3), _lookup("map", "skipped", 0)]),
             _plan("Hampi", 30, [_lookup("map", "timeout", 8), _lookup("map", "empty", 20)], restaurants=0),
             _plan("Ooty", 20, [_lookup("map", "ok", 60)]),
             _plan("Pune", 99, [], error="RuntimeError")]
    got = speed.summary(plans)
    assert (got["plans"], got["failed_plans"], got["plans_without_restaurants"]) == (4, 1, 1)
    assert (got["median_wait_s"], got["longest_wait_s"]) == (20, 30)
    assert got["lookups"]["map"] == {"tried": 4, "failed": 1, "found_something": 2, "median_s": 14.0,
                                     "answered_in_4s": 1, "answered_in_10s": 1, "answered_in_25s": 2}
    assert got["agent_median_s"] == {"activities": 25.0}
    text = speed.markdown({"id": "x", "version": "abc", "ai": "off", "plans": plans, "summary": got})
    assert "median 20 s" in text and "| map | 4 | 1 | 2 | 14.0 | 1 | 1 | 2 |" in text


def test_waiting_for_background_searches_has_a_limit(monkeypatch):
    from app.integrations import openstreetmap as osm
    osm._RUNNING.add(("stuck",))
    assert speed.wait_for_background(limit=0, sleep=lambda s: None) is False
    osm.forget_recent()


def test_ai_calls_are_counted_and_the_failed_ones_listed():
    plans = [dict(_plan("Goa", 40, []), ai_calls=[
        {"service": "groq", "status": "http_error", "seconds": 6.0, "http_status": 429},
        {"service": "gemini", "status": "timeout", "seconds": 20.0, "http_status": None},
        {"service": "groq", "status": "ok", "seconds": 1.0, "http_status": 200}])]
    got = speed.summary(plans)
    assert got["ai_calls"]["groq"] == {"calls": 2, "failed": 1, "median_s": 3.5, "longest_s": 6.0}
    text = speed.markdown({"id": "x", "version": "abc", "ai": "on", "plans": plans, "summary": got})
    assert "| gemini | 1 | 1 | 20.0 | 20.0 |" in text
    assert "Goa: groq http_error 429 after 6.0 s; gemini timeout after 20.0 s" in text


def test_a_plan_with_ai_notes_each_call(make):
    def transport(url, headers, body, timeout):
        return 503, "busy"
    got = speed.one_plan(make(env={"GROQ_API_KEY": "k"}, transport=transport), "Goa", sleep=lambda s: None)
    assert got["ai_calls"] and all(c["service"] == "groq" and c["status"] == "http_error" and c["http_status"] == 503
                                   for c in got["ai_calls"])
    assert got["ai_steps"] and not got["error"]
