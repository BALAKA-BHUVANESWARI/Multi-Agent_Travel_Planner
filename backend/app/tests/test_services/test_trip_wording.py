"""What the AI is told about travel days, the pace and the fare, and which weather words it may use."""
import json
import random

import pytest

from app.agents import itinerary_agent
from app.evaluation import live
from app.services import ai_guard, chat_service, fact_checks
from app.services.export_service import render_summary

MANALI = "Plan a 5 day trip to Manali from Delhi in July, budget 80000 for 2 by bus"
GOA = "Plan a 5 day trip to Goa from Delhi in December, budget 60000 for 2 by flight"


def make_plan(text):
    return live._Run({}, None, None, None, lambda seconds: None, 0, None, random.Random(0)).plan(text)


@pytest.fixture(scope="module")
def plans():
    return {"manali": make_plan(MANALI), "goa": make_plan(GOA)}


class Listening:
    def complete_json(self, role, system, user, schema):
        self.system, self.facts = system, json.loads(user)
        return None


# ------------------------------------------------------------------ what the writer and the chat AI are told
def test_the_writer_is_told_which_days_are_travel_days(plans):
    ai = Listening()
    itinerary_agent.ask_overview(plans["manali"], ai)
    days = ai.facts["days"]
    assert days[0]["day_type"] == "arrival day: travel there and check in"
    assert days[-1]["day_type"] == "departure day: check out and travel home"
    assert [d["day_type"] for d in days[1:-1]] == ["full day"] * 3
    assert ai.facts["travel_by"] == "bus" and "never call them free" in ai.system


def test_the_writer_is_given_no_weather_and_told_to_leave_it_out(plans):
    ai = Listening()
    itinerary_agent.ask_overview(plans["manali"], ai)
    assert all(set(d) == {"day", "date", "day_type", "highlights"} for d in ai.facts["days"])
    assert "weather_source" not in ai.facts and "Do not mention weather" in ai.system
    summary = render_summary(plans["manali"])                       # the traveller still reads it in the plan
    assert all(f"{d['weather']['precip_prob']}% rain" in summary for d in plans["manali"]["itinerary"]["days"])


def test_a_one_day_trip_is_both_travel_days():
    day = {"items": [{"leg": "arrival"}, {"leg": "departure"}]}
    assert itinerary_agent._day_type(day) == "arrival and departure day"


def test_the_chat_ai_is_told_the_pace_and_how_many_activities_each_day_has(plans):
    facts = chat_service.plan_facts(plans["goa"])
    assert facts["trip"]["pace"] == "normal"
    counts = [sum(i["type"] == "activity" for i in d["items"]) for d in plans["goa"]["itinerary"]["days"]]
    assert [d["activities"] for d in facts["itinerary"]] == counts and max(counts) == 3
    relaxed = make_plan(GOA + ", relaxed pace")
    assert chat_service.plan_facts(relaxed)["trip"]["pace"] == "relaxed"
    assert "pace, activity counts and times" in chat_service._AI_SYSTEM


# ------------------------------------------------------------------ sunny and dry claims
def held(state, text):
    c = state["constraints"]
    return ai_guard.unsupported(text, [chat_service.plan_facts(state)], start_date=c["start_date"], days=c["days"],
                                weather=chat_service.weather_rows(state))


@pytest.mark.parametrize("text", [
    "Explore Manali over five sunny days.", "Enjoy the sunshine in the hills.", "Expect clear blue skies.",
    "The weather is mostly dry.", "There is no rain on this trip.", "It will be dry.",
    "Day 2 is a sunny day for walking.",
])
def test_sun_or_dry_weather_is_not_shown_when_rain_is_likely(plans, text):
    assert held(plans["manali"], text) == ["weather"]


@pytest.mark.parametrize("text", [
    "Day 1 starts at sunny Baga Beach.", "The weather is warm and mostly dry.", "Enjoy the sunshine.",
])
def test_sun_is_allowed_when_every_day_has_a_low_rain_chance(plans, text):
    assert max(w["precip_prob"] for w in plans["goa"]["weather"]["days"]) < fact_checks.FAIR_BELOW
    assert held(plans["goa"], text) == []


@pytest.mark.parametrize("text", [
    "It will not be sunny.", "Don't expect sunshine.", "The plan does not say whether it will be sunny.",
    "Carry an umbrella to stay dry.", "Bring dry clothes.", "Rain is likely, so pack a jacket.",
    "Visit the Sun Temple on Sunday.",
])
def test_other_weather_words_are_not_claims_of_sun(plans, text):
    assert fact_checks.check_weather(text, [], plans["manali"]["weather"]["days"], "2027-07-10")[0] == []


def test_a_claim_about_a_named_day_is_checked_against_that_day_only():
    rows = [{"date": "2026-12-15", "precip_prob": 10}, {"date": "2026-12-16", "precip_prob": 70}]

    def flags(text, weather=rows, start="2026-12-15"):
        return [f["value"] for f in fact_checks.check_weather(text, [], weather, start)[0]]

    assert flags("Day 1 is sunny.") == []
    assert flags("Day 2 is sunny.") == ["sunny"]
    assert flags("Day 1 and day 2 are sunny.") == ["sunny"]
    assert flags("The trip is sunny.") == ["sunny"]
    assert flags("Day 9 is sunny.") == ["sunny"]                       # a day the plan has no weather for
    assert flags("The trip is sunny.", weather=[]) == ["sunny"]        # no weather figures at all
    edge = [{"date": "2026-12-15", "precip_prob": fact_checks.FAIR_BELOW}]
    assert flags("Sunny.", weather=edge) == ["Sunny"]


def test_a_place_named_in_the_plan_is_not_a_weather_claim():
    rows = [{"date": "2026-12-15", "precip_prob": 80}]
    assert fact_checks.check_weather("Walk along Sunshine Coast.", ["Sunshine Coast walk"], rows, "2026-12-15") == ([], 0)


def test_callers_that_give_no_weather_are_not_checked_for_it():
    assert ai_guard.unsupported("A sunny week.", [], start_date=None, days=None) == []


# ------------------------------------------------------------------ the fare
@pytest.mark.parametrize("mode, word", [("flight", "flight"), ("train", "train"), ("bus", "bus"), ("car", "car"),
                                        ("bike", "bike"), ("ground", "train/bus")])
def test_the_fare_is_named_after_the_way_of_travelling(mode, word):
    state = {"flight": {"selected": {"mode": mode}},
             "budget_report": {"total": 3000, "budget": 5000, "remaining": 2000, "per_person": 1500,
                               "lines": {"flight": 1000, "hotel": 2000}}}
    assert f"That is {word} ₹1,000, hotel ₹2,000." in chat_service._budget_text(state)


def test_chat_and_the_ai_get_the_same_fare_name_on_a_real_plan(plans):
    answer = chat_service.rule_answer(plans["manali"], "what is the total cost?")
    assert "That is bus ₹" in answer and "flight" not in answer
    assert "flight" not in json.dumps(chat_service.plan_facts(plans["manali"])).lower()
    assert "That is flight ₹" in chat_service.plan_facts(plans["goa"])["budget"]


def test_without_a_chosen_fare_the_requested_way_of_travelling_names_it():
    state = {"constraints": {"travel_mode": "train"},
             "budget_report": {"total": 0, "budget": 5000, "remaining": 5000, "per_person": 0, "lines": {"flight": 0}}}
    assert "That is train ₹0." in chat_service._budget_text(state)
