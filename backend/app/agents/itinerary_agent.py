"""Itinerary agent: builds the day-by-day plan and writes the final summary."""
from __future__ import annotations

import re

from app.agents.common import llm_note
from app.core import security as guardrails
from app.data.curated_destinations import place_name
from app.graph.state import RESET, entry
from app.services import ai_guard, fact_checks
from app.services.chat_service import plan_facts, weather_rows
from app.services import group_service as group_mod
from app.services.export_service import render_summary
from app.services.itinerary_builder import RAIN_NOTE, build_itinerary
from app.observability import recorder as observe


def merge_node(state: dict, deps) -> dict:
    c = state["constraints"]
    flight = (state.get("flight") or {}).get("selected")
    hotel = (state.get("hotel") or {}).get("selected")
    cands = (state.get("activities") or {}).get("candidates", [])
    itin, warns = build_itinerary(c, flight, hotel, state.get("weather"), cands)
    nact = sum(1 for d in itin["days"] for it in d["items"] if it["type"] == "activity")
    log = [entry("merge", f"{len(itin['days'])} days, {nact} activities, {len(itin['swaps'])} rain swaps")]
    group = state.get("group") or []
    report = group_mod.satisfaction(group, itin) if group else []
    for m in report:
        if m["likes"] and not m["matched"]:
            warns.append(f"Group: nothing planned matches what {m['name']} likes ({', '.join(m['likes'])}). "
                         "No suitable place fitted the dates and budget tier.")
    earlier = state.get("warnings") or []
    kept = [w for w in earlier if not w.startswith(RAIN_NOTE)]
    if len(kept) != len(earlier):          # a replan: what the last plan lost to rain may not be true of this one
        warns = [RESET, *kept, *warns]
    return {"itinerary": itin, "group_report": report, "warnings": warns, "log": log}


_WRITER_SCHEMA = {"type": "object", "required": ["overview"],
                  "properties": {"overview": {"type": "string"}}}


def numbers_are_grounded(text: str, allowed: set[int]) -> bool:
    """Every rupee amount in LLM text must be one of the plan's own figures."""
    for m in re.finditer(r"₹\s?([\d,]+)", text):
        try:
            if int(m.group(1).replace(",", "")) not in allowed:
                return False
        except ValueError:
            return False
    return not re.search(r"\b(?:rs\.?|inr)\s?\d", text, re.I)


def _allowed_amounts(state: dict) -> set[int]:
    br = state["budget_report"]
    vals = set(br["lines"].values()) | {br["total"], br["budget"], br["per_person"], abs(br["remaining"])}
    fl = (state.get("flight") or {}).get("selected")
    ho = (state.get("hotel") or {}).get("selected")
    if fl:
        vals.add(fl["price_pp"])
    if ho:
        vals.add(ho["price_night_per_room"])
    for d in state["itinerary"]["days"]:
        for it in d["items"]:
            if it["type"] == "activity":
                vals.update({it["cost_pp"], it["cost_total"]})
    return vals


_WRITER_SYSTEM = ("Write a friendly 80-120 word overview of this trip plan. Use ONLY the facts given. Do not "
                  "invent places, prices or times. If you mention money, use the exact rupee figures provided "
                  "with the symbol ₹. Each day has a day_type: arrival and departure days are travel days, so never "
                  "call them free, open or leisure days, even when they have no highlights. Rain chances come from "
                  "weather_source, and a climate estimate is not a forecast. Do not call the trip or a day sunny or "
                  "dry unless the rain chance is under 30 percent on every day you mean. "
                  "Return {\"overview\": \"...\"}.")


def _day_type(day: dict) -> str:
    legs = {item.get("leg") for item in day.get("items", [])}
    if {"arrival", "departure"} <= legs:
        return "arrival and departure day"
    if "departure" in legs:
        return "departure day: check out and travel home"
    return "arrival day: travel there and check in" if "arrival" in legs else "full day"


def _weather_source(weather: dict) -> str:
    if not weather.get("days"):
        return "no weather data"
    return "forecast" if weather.get("mode") == "forecast" and not weather.get("estimated") else \
        "climate estimate, not a forecast"


def ask_overview(state: dict, llm) -> tuple[dict | None, dict]:
    """(the model's answer or None, the facts it was given)."""
    import json
    facts = {"destination": place_name(state["constraints"], "destination"),
             "travel_by": ((state.get("flight") or {}).get("selected") or {}).get("mode") or "not known",
             "weather_source": _weather_source(state.get("weather") or {}),
             "days": [{"day": d["day"], "date": d["date"], "day_type": _day_type(d),
                       "highlights": [x["name"] for x in d["items"] if x["type"] == "activity"],
                       "rain_chance_percent": (d.get("weather") or {}).get("precip_prob"),
                       "heavy_rain_expected": d["rainy"]} for d in state["itinerary"]["days"]],
             "total_inr": state["budget_report"]["total"], "budget_inr": state["budget_report"]["budget"],
             "over_budget": state["budget_report"]["over_budget"],
             "warnings": list(dict.fromkeys(state.get("warnings", [])))}
    return llm.complete_json("writer", _WRITER_SYSTEM, json.dumps(facts), _WRITER_SCHEMA), facts


def writer_node(state: dict, deps) -> dict:
    template = render_summary(state)
    overview, used = "", False
    if deps.llm and deps.llm.available("writer"):
        obj, facts = ask_overview(state, deps.llm)
        grounded = bool(obj) and numbers_are_grounded(obj["overview"], _allowed_amounts(state))
        if obj:
            observe.event("guardrail", "writer_amounts", "ok" if grounded else "rejected")
            c = state["constraints"]
            amounts_ok = grounded
            if amounts_ok:                                        # then the other details
                held = ai_guard.unsupported(
                    str(obj["overview"]), [facts, plan_facts(state), (state.get("flight") or {}).get("journey")],
                    start_date=c.get("start_date"), days=c.get("days"), amounts=_allowed_amounts(state),
                    weather=weather_rows(state))
                observe.event("guardrail", "writer_facts", "rejected" if held else "ok", kinds=held)
                grounded = not held
            fact_checks.record_text("summary", str(obj["overview"]),
                                    lambda: [facts, plan_facts(state), (state.get("flight") or {}).get("journey")],
                                    start_date=c.get("start_date"), days=c.get("days"), shown=grounded,
                                    amounts=lambda: _allowed_amounts(state), amounts_rejected=not amounts_ok,
                                    weather=weather_rows(state))
        if grounded:
            overview, used = guardrails.sanitize_untrusted(obj["overview"], 900), True
    text = (f"{overview}\n\n---\n\n{template}" if overview else template)
    return {"summary": text, "log": [entry("writer", ("LLM overview + template" if used else "template summary")
                                           + llm_note(deps, "writer", used))]}
