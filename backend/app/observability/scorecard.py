"""The ten headline measures, and the detail behind the ones the other tabs did not have yet. Pure reading.

Two kinds of measure, never mixed in one number:

* **your use**: worked out from the recorded requests that match the filters;
* **saved tests**: read from the files a test run wrote (``app/evaluation/scores.py``); filters do not apply.

A measure with nothing to measure is None ("not measured"), never zero. Definitions:

1. *Task completion*: new plan requests that ended with a complete plan ready for approval, out of those that were
   not stopped on purpose (a question back, a safety block, a refusal or a rate limit).
2. *Budget satisfaction*: trips whose latest plan costs no more than the budget. A plan with no transport or hotel
   is left out, because its total is too low to judge.
3. *Preference matching*: interests asked for that at least one planned activity matches, in each trip's latest plan.
5. *Faithfulness*: AI summaries and chat answers in which the test's AI judge found nothing unsupported.
6. *Hallucination rate*: automatic checks of AI output that flagged something not found in the plan or the request.
7. *Tool success*: tool calls that gave an answer. "Not possible" is a correct answer; every retry counts as a call.
8. *Failure and recovery*: failure = an agent run that ended with an error or with less than asked. Recovery = of
   the requests in which an agent, tool, AI call or data lookup failed, those that still finished well.
9. *Latency*: the average time of the full plans.
10. *Cost per successful trip*: AI tokens and live-price credits of all planning and change requests, failed ones
    included, divided by the trips that reached a plan. Money needs your own prices.
"""
from __future__ import annotations

import os
from pathlib import Path

from app.core import config
from app.evaluation import scores
from app.observability import analytics, safety
from app.observability.analytics import ERROR_STATUSES, Data, at, percentile, timing
from app.observability.cost import cost as price_of, load_prices

STOPPED_ON_PURPOSE = ("needs_info", "blocked", "refused", "rate_limited")
PLANNED = ("awaiting_approval", "saved", "booked")          # the request ended with a plan
FAILURE_TYPES = ("agent", "tool", "llm_call", "retrieval")


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def _latest_plans(data: Data) -> list[dict]:
    """Each trip's newest request that ended with a plan (``data.runs`` is newest first)."""
    seen: dict = {}
    for run in data.runs:
        if run["kind"] in ("plan", "approve") and run["attrs"].get("outcome") in PLANNED:
            seen.setdefault(run["thread_id"] or run["id"], run)
    return list(seen.values())


# ------------------------------------------------------------------ 1. task completion
def completion(data: Data) -> dict:
    plans = [r for r in data.runs if r["kind"] == "plan"]
    stopped = [r for r in plans if r["status"] in STOPPED_ON_PURPOSE]
    eligible = [r for r in plans if r["status"] not in STOPPED_ON_PURPOSE]
    done = [r for r in eligible if r["attrs"].get("outcome") == "awaiting_approval"]
    partial = sum(bool(r["attrs"].get("incomplete")) for r in done)
    why: dict = {}
    for r in stopped:
        why[r["status"]] = why.get(r["status"], 0) + 1
    return {"requests": len(plans), "eligible": len(eligible), "completed": len(done) - partial, "partial": partial,
            "not_completed": len(eligible) - len(done), "stopped": len(stopped), "stopped_by": why,
            "share": _share(len(done) - partial, len(eligible)),
            "share_of_all": _share(len(done) - partial, len(plans))}


# ------------------------------------------------------------------ 2. budget
def budget(data: Data) -> dict:
    known = [r for r in _latest_plans(data) if "over_budget" in r["attrs"]]
    judged = [r for r in known if not r["attrs"].get("incomplete")]
    within = [r for r in judged if not r["attrs"]["over_budget"]]
    cheaper = [r for r in judged if r["attrs"].get("replans")]
    return {"trips": len(judged), "within": len(within), "over": len(judged) - len(within),
            "incomplete": len(known) - len(judged), "share": _share(len(within), len(judged)),
            "needed_replan": len(cheaper),
            "within_after_replan": sum(not r["attrs"]["over_budget"] for r in cheaper),
            "recent_over": [{"id": r["id"], "time": r["started"], "replans": r["attrs"].get("replans", 0)}
                            for r in judged if r["attrs"]["over_budget"]][:20]}


# ------------------------------------------------------------------ 3. preferences
def preferences(data: Data) -> dict:
    latest = _latest_plans(data)
    mine = [r["attrs"] for r in latest if r["attrs"].get("interests_asked")]
    total = {k: sum(a.get(k, 0) for a in mine)
             for k in ("interests_asked", "interests_met", "activities_planned", "activities_matching")}
    return {"trips": len(mine), "trips_without_figure": len(latest) - len(mine),
            "asked": total["interests_asked"], "met": total["interests_met"],
            "share": _share(total["interests_met"], total["interests_asked"]),
            "trips_all_met": sum(a.get("interests_met") == a.get("interests_asked") for a in mine),
            "activities": total["activities_planned"], "activities_matching": total["activities_matching"],
            "activity_share": _share(total["activities_matching"], total["activities_planned"])}


# ------------------------------------------------------------------ 6. hallucination
def hallucination(store, data: Data) -> dict:
    found = safety.fact_checks(store, data)
    real = sum(j["real"] for j in found["jobs"])
    false_alarm = sum(j["false_alarm"] for j in found["jobs"])
    return {"checked": found["checked"], "flagged": found["flagged"],
            "share": _share(found["flagged"], found["checked"]), "marked_real": real,
            "marked_false_alarm": false_alarm, "unmarked": found["flagged"] - real - false_alarm,
            "jobs": [{k: j[k] for k in ("job", "checked", "flagged", "flagged_share")} for j in found["jobs"]]}


# ------------------------------------------------------------------ 7. tools
def tools(data: Data) -> dict:
    by_name: dict = {}
    for _, s in data.each():
        if s["type"] == "tool":
            by_name.setdefault(s["name"], []).append(s)

    def row(steps: list) -> dict:
        errors = sum(s["status"] in ERROR_STATUSES for s in steps)
        not_possible = sum(s["status"] == "not_possible" for s in steps)
        return {"calls": len(steps), "ok": len(steps) - errors - not_possible, "not_possible": not_possible,
                "errors": errors, "retries": sum(s["attrs"].get("attempt", 1) > 1 for s in steps),
                "success_rate": _share(len(steps) - errors, len(steps)),
                **timing([s["duration_ms"] for s in steps])}

    return {"total": row([s for steps in by_name.values() for s in steps]),
            "by_tool": [{"tool": name, **row(steps)} for name, steps in sorted(by_name.items())]}


# ------------------------------------------------------------------ 8. failure and recovery
def _failed(step: dict) -> bool:
    if step["type"] not in FAILURE_TYPES:
        return False
    return step["status"] in ERROR_STATUSES or (step["type"] == "agent" and step["status"] == "degraded")


def _ending(run: dict) -> str:
    """How a request that had a failure ended: recovered, partly, asked (a question back or a stop on purpose,
    which says nothing either way) or not_recovered."""
    if run["status"] in STOPPED_ON_PURPOSE:
        return "asked"
    if run["status"] != "ok":
        return "not_recovered"
    return "partly" if run["attrs"].get("incomplete") else "recovered"


def reliability(data: Data) -> dict:
    agent_runs = agent_failures = 0
    hit: list = []                                       # (request, the kinds of step that failed in it)
    for run in data.runs:
        spans = data.spans(run["id"])
        for s in spans:
            if s["type"] == "agent" and s["status"] != "not_needed":
                agent_runs += 1
                agent_failures += _failed(s)
        kinds = {s["type"] for s in spans if _failed(s)}
        if kinds:
            hit.append((run, kinds))

    def endings(rows: list) -> dict:
        out = {k: 0 for k in ("recovered", "partly", "not_recovered", "asked")}
        for run, _ in rows:
            out[_ending(run)] += 1
        judged = len(rows) - out["asked"]
        return {"requests": len(rows), **out, "judged": judged, "recovery_rate": _share(out["recovered"], judged)}

    return {"agent_runs": agent_runs, "agent_failures": agent_failures,
            "failure_rate": _share(agent_failures, agent_runs), **endings(hit),
            "by_type": [{"type": t, **endings([(r, k) for r, k in hit if t in k])}
                        for t in FAILURE_TYPES if any(t in k for _, k in hit)],
            "unrecovered": [{"id": r["id"], "time": r["started"], "request": r["kind"], "ending": _ending(r),
                             "failed": sorted(k)}
                            for r, k in hit if _ending(r) in ("partly", "not_recovered")][:20]}


# ------------------------------------------------------------------ 9. latency
def latency(data: Data) -> dict:
    times = [r["duration_ms"] for r in data.runs
             if r["kind"] == "plan" and r["attrs"].get("outcome") == "awaiting_approval"
             and r["duration_ms"] is not None]
    return {"average_ms": round(sum(times) / len(times), 1) if times else None,
            "p95_ms": round(percentile(times, 0.95), 1) if times else None, **timing(times)}


# ------------------------------------------------------------------ 10. cost
def configured_prices() -> tuple[dict | None, str]:
    """(prices from the file EVAL_PRICES names, why there are none)."""
    named = str(os.environ.get("EVAL_PRICES") or "").strip()
    if not named:
        return None, "no price file is set"
    path = Path(named)
    if not path.is_absolute() and not path.is_file():
        path = config.PROJECT_ROOT / named
    try:
        return load_prices(path), ""
    except ValueError as e:
        return None, str(e)


def trip_cost(data: Data) -> dict:
    planning = {r["id"] for r in data.runs if r["kind"] in ("plan", "approve")}
    trips = len(_latest_plans(data))
    calls = [c for c in analytics.ai_calls(data) if c["provider"] not in ("cache", "none") and c["job"] != "voice"]
    mine = [c for c in calls if c["run_id"] in planning]
    credits = {"planning": 0, "other": 0}
    for run, s in data.each():
        if s["type"] == "retrieval" and s["name"] == "live_prices.page":
            credits["planning" if run["id"] in planning else "other"] += s["attrs"].get("credits") or 0

    def tokens(rows: list) -> dict:
        return {"calls": len(rows), "tokens_in": sum(c["tokens_in"] or 0 for c in rows),
                "tokens_out": sum(c["tokens_out"] or 0 for c in rows),
                "estimated_calls": sum(bool(c["tokens_estimated"]) for c in rows)}

    used = tokens(mine)
    total = used["tokens_in"] + used["tokens_out"]
    jobs: dict = {}
    for c in calls:
        jobs.setdefault((c["job"], c["model"]), []).append(c)
    prices, why = configured_prices()
    money = None
    if prices:
        worked = price_of(mine, prices)
        if worked["value"] is not None:
            money = {"currency": worked["currency"], "total": worked["value"], "partial": worked["partial"],
                     "per_trip": round(float(worked["value"]) / trips, 6) if trips else None,
                     "by_model": worked["by_model"], "note": worked["note"]}
        else:
            why = worked["note"]
    return {"trips": trips, **used, "tokens": total,
            "tokens_per_trip": round(total / trips) if trips else None,
            "credits": credits["planning"],
            "credits_per_trip": round(credits["planning"] / trips, 2) if trips else None,
            "money": money, "money_note": "" if money else why,
            "other": {**tokens([c for c in calls if c["run_id"] not in planning]), "credits": credits["other"]},
            "by_job": [{"job": job, "model": model, "in_trip_cost": job != "chat", **tokens(rows)}
                       for (job, model), rows in sorted(jobs.items())]}


# ------------------------------------------------------------------ all ten
def tests() -> dict:
    return {"planner": scores.planner_cases(), "search": scores.guide_search(), "judge": scores.judged_answers(),
            "guide": scores.guide_answers(), "preferences": scores.preference_tests()}


def scorecard(store, data: Data) -> dict:
    return {"requests": len(data.runs), "completion": completion(data), "budget": budget(data),
            "preferences": preferences(data), "hallucination": hallucination(store, data),
            "tools": tools(data)["total"], "reliability": reliability(data), "latency": latency(data),
            "cost": trip_cost(data), "tests": tests()}


def rows(card: dict) -> list[dict]:
    """One row for each measure, for the download. ``value`` is empty when there was nothing to measure."""
    out = []

    def add(number: int, measure: str, value, unit: str, part=None, whole=None, source="your use"):
        out.append({"number": number, "measure": measure, "value": value, "unit": unit, "part": part,
                    "whole": whole, "source": source})

    c, b, p, t = card["completion"], card["budget"], card["preferences"], card["tests"]
    add(1, "Task completion rate", c["share"], "share", c["completed"], c["eligible"])
    add(2, "Budget constraint satisfaction", b["share"], "share", b["within"], b["trips"])
    add(3, "Preference matching: interests met", p["share"], "share", p["met"], p["asked"])
    for m in t["preferences"]["measures"]:
        add(3, f"Preference matching: {m['label']}", m["mean"], "share", None, m["cases"], "saved test")
    for m in (t["search"] or {}).get("methods", []):
        for k in (1, 3, 5):
            add(4, f"Recall@{k} ({m['method']})", m[f"recall{k}"], "share", m[f"hit{k}"], m["questions"],
                "saved test")
        add(4, f"MRR@5 ({m['method']})", m["mrr"], "score 0 to 1", None, m["questions"], "saved test")
    judge = t["judge"] or {}
    add(5, "Answer faithfulness (AI judge)", judge.get("share"), "share", judge.get("faithful"), judge.get("judged"),
        "saved test")
    h, tool, r, lat, money = (card[k] for k in ("hallucination", "tools", "reliability", "latency", "cost"))
    add(6, "Hallucination rate (flagged by automatic checks)", h["share"], "share", h["flagged"], h["checked"])
    add(7, "Tool execution success rate", tool["success_rate"], "share", tool["calls"] - tool["errors"],
        tool["calls"])
    add(8, "Agent failure rate", r["failure_rate"], "share", r["agent_failures"], r["agent_runs"])
    add(8, "Recovery rate", r["recovery_rate"], "share", r["recovered"], r["judged"])
    add(9, "Average latency of a full plan", lat["average_ms"], "ms", None, lat["count"])
    add(10, "AI tokens per successful trip", money["tokens_per_trip"], "tokens", money["tokens"], money["trips"])
    add(10, "Live price credits per successful trip", money["credits_per_trip"], "credits", money["credits"],
        money["trips"])
    if money["money"]:
        add(10, f"Cost per successful trip ({money['money']['currency']}, at your prices)",
            money["money"]["per_trip"], money["money"]["currency"], money["money"]["total"], money["trips"])
    return out


def recent_trips(data: Data, limit: int = 50) -> list[dict]:
    """The latest plan of each trip, for the Trip quality tab: numbers only."""
    return [{"id": r["id"], "time": at(r["started"], 0), **{k: r["attrs"].get(k) for k in (
        "days", "travelers", "over_budget", "replans", "incomplete", "interests_asked", "interests_met",
        "activities_planned", "activities_matching")}} for r in _latest_plans(data)[:limit]]


def quality(data: Data) -> dict:
    """The Trip quality tab: budget and preference matching."""
    return {"budget": budget(data), "preferences": preferences(data), "tests": scores.preference_tests(),
            "trips": recent_trips(data)}
