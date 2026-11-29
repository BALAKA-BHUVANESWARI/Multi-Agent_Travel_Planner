"""Pictures for the day-by-day plan: for each sight in a saved plan, the article its photos can be taken from.

Curated places use a hand-checked list (data/curated_photos.py). Other real, named sights are looked up, and an
article is accepted only when its location matches the sight (see tools/explore_tools.py). The page then loads the
article's photos in the visitor's browser. Flexible suggestions ("Dinner at a local restaurant") are not a particular
place, so the page shows them labelled example photos instead.
"""
from __future__ import annotations

from app.core import config
from app.data.curated_photos import CURATED_PHOTOS, SKIP
from app.integrations import wikipedia
from app.tools.client import call_with_retry
from app.tools.errors import ToolError
from app.tools.explore_tools import MAX_ITEMS

MAX_SIGHTS = 60        # more than a 14-day plan can hold


def plan_sights(state: dict) -> list[dict]:
    """The real sights of the itinerary, once each, as {id, name, lat?, lon?}."""
    found: dict[str, dict] = {}
    for day in (state.get("itinerary") or {}).get("days") or []:
        for item in day.get("items") or []:
            pid = str(item.get("id") or "")
            if item.get("type") != "activity" or not pid or pid.startswith("gen") or pid in found:
                continue
            found[pid] = {"id": pid, "name": item.get("name", ""),
                          **{k: item[k] for k in ("lat", "lon") if k in item}}
    return list(found.values())[:MAX_SIGHTS]


def plan_photos(state: dict, deps) -> dict:
    """{"photos": {sight id: article title}, "place": the destination's own article or None, "checked": bool,
    "attribution": [...]}, plus "notes" and "skip" (by sight id) when a hand-picked article needs them.
    ``checked`` is false when the lookup did not run (offline, or the free service did not answer); hand-picked
    articles need no lookup, so they are still listed if only the service is down."""
    sights = plan_sights(state)
    geo = (state.get("constraints") or {}).get("destination_geo") or {}
    result = {"photos": {}, "place": None, "checked": True, "attribution": []}
    if "lat" not in geo:
        return result
    place = {"name": geo["name"], "lat": geo["lat"], "lon": geo["lon"], "region": geo.get("admin1") or "",
             "country": geo.get("country") or ""}
    picked = [s["id"] for s in sights if s["id"] in CURATED_PHOTOS] if config.real_data_enabled() else []
    sights = [s for s in sights if s["id"] not in picked]
    # a plan with no sights left to look up still asks once, to confirm the destination's article
    for start in range(0, len(sights) or 1, MAX_ITEMS):
        try:
            found = call_with_retry(deps.tools, "find_place_photos", retries=2, sleep=deps.sleep, place=place,
                                    sights=sights[start:start + MAX_ITEMS])
        except ToolError:
            result["checked"] = False
            continue
        result["photos"].update(found["sights"])
        result["place"] = result["place"] or found["place"]
        result["checked"] = result["checked"] and found["checked"]
        result["attribution"] = list(dict.fromkeys(result["attribution"] + found["attribution"]))
    for pid in picked:
        article, note = CURATED_PHOTOS[pid]
        result["photos"][pid] = article
        if note:
            result.setdefault("notes", {})[pid] = note
        if pid in SKIP:
            result.setdefault("skip", {})[pid] = list(SKIP[pid])
    if picked:
        result["attribution"] = list(dict.fromkeys(result["attribution"] + [wikipedia.ATTRIBUTION]))
    return result
