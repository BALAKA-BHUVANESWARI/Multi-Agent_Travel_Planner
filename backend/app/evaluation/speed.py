"""A repeatable speed and failure test: the same trips are planned with real outside data, each from an empty cache.

Run it before and after a change. For every plan it notes how long the traveller waited, how long each agent took, and
how every outside lookup ended, also the ones still running after the plan was shown. It never touches the app's own
database, cache or records. The free services are slower at some times than others, so compare runs made close together.
"""
from __future__ import annotations

import json
import statistics
import time
from pathlib import Path
from typing import Callable

from app.evaluation import results
from app.integrations import openstreetmap as osm
from app.integrations import wikivoyage
from app.observability import recorder as observe
from app.observability.store import RecordStore
from app.services import geo_service
from app.services.trip_service import PlannerService

REQUEST = "Plan a 4 day trip to {} from Delhi in December, budget 90000 for 2 by flight"
# two of the hand-checked destinations and four that are built from open data
PLACES = ["Goa", "Jaipur", "Hampi", "Pondicherry", "Mysore", "Rishikesh"]
PAUSE = 20.0                    # seconds between plans, to be fair to the free services
LATE_WAIT = 180.0               # longest wait for lookups still running after a plan
WITHIN = (4, 10, 25)            # "how many of these lookups had answered after this many seconds?"
GOOD, NOT_TRIED = ("ok", "empty"), ("skipped",)


def folder() -> Path:
    return results.folder() / "speed"


def forget_memory() -> None:
    """What the app keeps in memory between plans, so that each plan starts cold."""
    osm.forget_recent()
    wikivoyage._CACHE.clear()
    geo_service._CACHE.clear()


def wait_for_background(limit: float = LATE_WAIT, sleep: Callable = time.sleep) -> bool:
    """True when no map search is still running."""
    end = time.monotonic() + limit
    while osm._RUNNING and time.monotonic() < end:
        sleep(0.5)
    sleep(1.0)                  # the finished search writes its record just after it ends
    return not osm._RUNNING


def one_plan(planner, place: str, sleep: Callable = time.sleep) -> dict:
    forget_memory()
    records = observe.Recorder(RecordStore(":memory:"), False, prune=False)
    service = PlannerService(planner, require_auth=False, recorder=records)
    began = time.perf_counter()
    try:
        state, error = service.plan(REQUEST.format(place)), ""
    except Exception as e:                              # noqa: BLE001 - a failed plan is a result too
        state, error = {}, type(e).__name__
    seconds = time.perf_counter() - began
    finished = wait_for_background(sleep=sleep)
    spans = records.store.spans()
    activities = state.get("activities") or {}
    dining = activities.get("dining") or {}
    return {
        "place": place, "seconds": round(seconds, 2), "status": state.get("status") or "failed", "error": error,
        "background_finished": finished,
        "agents": [{"name": s["name"], "seconds": round(s["duration_ms"] / 1000, 2)}
                   for s in spans if s["type"] == "agent"],
        "lookups": [{"name": s["name"], "status": s["status"], "seconds": round(s["duration_ms"] / 1000, 2),
                     "after_plan": bool(s["attrs"].get("finished_after_request"))}
                    for s in spans if s["type"] == "retrieval"],
        # the AI steps and every call made for them: a slow or failing AI service also makes the traveller wait
        "ai_steps": [{"name": s["name"], "status": s["status"], "seconds": round(s["duration_ms"] / 1000, 2),
                      "answered_by": s["attrs"].get("answered_by", "")} for s in spans if s["type"] == "llm"],
        "ai_calls": [{"service": s["name"], "status": s["status"], "seconds": round(s["duration_ms"] / 1000, 2),
                      "http_status": s["attrs"].get("http_status")} for s in spans if s["type"] == "llm_call"],
        "restaurants": sum(len(dining.get(k) or []) for k in ("veg", "nonveg", "other")),
        "sights": len(activities.get("candidates") or []),
        "nearby": len(activities.get("nearby") or []),
        "data_quality": activities.get("data_quality") or "",
    }


def _middle(values: list) -> float | None:
    return round(statistics.median(values), 1) if values else None


def summary(plans: list[dict]) -> dict:
    waits = [p["seconds"] for p in plans if not p["error"]]
    agents: dict = {}
    lookups: dict = {}
    for p in plans:
        per_plan: dict = {}
        for a in p["agents"]:
            per_plan[a["name"]] = per_plan.get(a["name"], 0) + a["seconds"]
        for name, total in per_plan.items():
            agents.setdefault(name, []).append(total)
        for s in p["lookups"]:
            lookups.setdefault(s["name"], []).append(s)
    table = {}
    for name, rows in sorted(lookups.items()):
        tried = [r for r in rows if r["status"] not in NOT_TRIED]
        answered = [r for r in tried if r["status"] in GOOD]
        table[name] = {"tried": len(tried), "failed": len(tried) - len(answered),
                       "found_something": sum(r["status"] == "ok" for r in tried),
                       "median_s": _middle([r["seconds"] for r in tried]),
                       **{f"answered_in_{w}s": sum(r["seconds"] <= w for r in answered) for w in WITHIN}}
    calls: dict = {}
    for p in plans:
        for c in p.get("ai_calls", []):
            calls.setdefault(c["service"], []).append(c)
    ai = {name: {"calls": len(rows), "failed": sum(r["status"] != "ok" for r in rows),
                 "median_s": _middle([r["seconds"] for r in rows]),
                 "longest_s": round(max(r["seconds"] for r in rows), 1)} for name, rows in sorted(calls.items())}
    return {"ai_calls": ai, "plans": len(plans), "failed_plans": sum(bool(p["error"]) for p in plans),
            "median_wait_s": _middle(waits), "longest_wait_s": round(max(waits), 1) if waits else None,
            "plans_without_restaurants": sum(not p["restaurants"] for p in plans),
            "agent_median_s": {k: _middle(v) for k, v in agents.items() if max(v) >= 1},
            "lookups": table}


def markdown(run: dict) -> str:
    s = run["summary"]
    lines = [f"# Speed test {run['id']} (code {run['version'] or 'unknown'}, AI: {run['ai']})", "",
             f"- Plans: {s['plans']}, failed: {s['failed_plans']}",
             f"- Wait for a plan: median {s['median_wait_s']} s, longest {s['longest_wait_s']} s",
             f"- Plans without a restaurant list: {s['plans_without_restaurants']} of {s['plans']}",
             "- Live prices were off (they cost credits).", "",
             "| Place | Wait (s) | Slowest agent | Restaurants | Sights |", "|---|---|---|---|---|"]
    for p in run["plans"]:
        slow = max(p["agents"], key=lambda a: a["seconds"], default={"name": "-", "seconds": 0})
        lines.append(f"| {p['place']} | {p['seconds']}{' (failed)' if p['error'] else ''} | "
                     f"{slow['name']} {slow['seconds']} | {p['restaurants']} | {p['sights']} |")
    lines += ["", "| Lookup | Tried | Failed | Found something | Median (s) | "
              + " | ".join(f"Answered within {w} s" for w in WITHIN) + " |",
              "|---|---|---|---|---|" + "---|" * len(WITHIN)]
    for name, row in s["lookups"].items():
        if row["tried"]:
            lines.append(f"| {name} | {row['tried']} | {row['failed']} | {row['found_something']} | "
                         f"{row['median_s']} | " + " | ".join(str(row[f"answered_in_{w}s"]) for w in WITHIN) + " |")
    if s.get("ai_calls"):
        lines += ["", "| AI service | Calls | Failed | Median (s) | Longest (s) |", "|---|---|---|---|---|"]
        lines += [f"| {name} | {r['calls']} | {r['failed']} | {r['median_s']} | {r['longest_s']} |"
                  for name, r in s["ai_calls"].items()]
        for p in run["plans"]:
            bad = [c for c in p.get("ai_calls", []) if c["status"] != "ok"]
            if bad:
                lines.append("")
                lines.append(f"{p['place']}: " + "; ".join(
                    f"{c['service']} {c['status']} {c['http_status'] or ''} after {c['seconds']} s".replace("  ", " ")
                    for c in bad))
    return "\n".join(lines) + "\n"


def save(run: dict) -> Path:
    folder().mkdir(parents=True, exist_ok=True)
    (folder() / f"{run['id']}.json").write_text(json.dumps(run, indent=1), encoding="utf-8")
    report = folder() / f"{run['id']}.md"
    report.write_text(markdown(run), encoding="utf-8")
    return report
