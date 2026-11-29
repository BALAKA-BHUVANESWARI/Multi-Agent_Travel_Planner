"""A replan must not sit through the same slow or empty OpenStreetMap search again."""
import threading
import time

import pytest

from app.integrations import openstreetmap as osm
from app.integrations import wikivoyage
from app.observability import recorder as observe
from app.observability.store import RecordStore
from app.services import geo_service
from app.tools import places_tools

HERE = (44.3355, 10.5132, 3500)
# Windows' timer moves in steps of about 0.016 s, so a full wait can read a little short (0.094 s for 0.1 s)
CLOCK_SLACK = 0.04
CAFE = {"type": "node", "id": 1, "lat": 44.33, "lon": 10.51,
        "tags": {"name": "Green Leaf", "amenity": "restaurant", "diet:vegetarian": "only"}}


class Overpass:
    """A pretend Overpass that answers only when released."""

    def __init__(self, answer):
        self.answer, self.calls, self.release = answer, 0, threading.Event()

    def __call__(self, query, timeout=0, budget=0):
        self.calls += 1
        assert self.release.wait(10)
        if isinstance(self.answer, Exception):
            raise self.answer
        return {"elements": self.answer}


def finished():
    deadline = time.monotonic() + 5
    while osm._RUNNING and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not osm._RUNNING


@pytest.fixture
def dining(monkeypatch):
    monkeypatch.setenv("REAL_DATA", "1")
    monkeypatch.setattr(places_tools, "DINING_GRACE", 0.2)
    monkeypatch.setattr(places_tools, "DINING_GRACE_WITH_GUIDE", 0.05)
    monkeypatch.setattr(osm, "restaurant_elements", osm.live_restaurant_elements)    # not the offline stand-in
    monkeypatch.setattr(wikivoyage, "eat_listings", lambda *a, **k: [])
    place = {"slug": "x-it", "name": "X", "lat": HERE[0], "lon": HERE[1], "cc": "IT", "population": 45}

    def search():
        started = time.monotonic()
        result = places_tools.search_dining("x-it", destination_geo=place)
        return result, time.monotonic() - started
    return search


def test_a_replan_does_not_wait_again_for_a_search_that_is_still_running(dining, monkeypatch):
    overpass = Overpass([CAFE] * 8)
    monkeypatch.setattr(osm, "_post_with_mirrors", overpass)
    first, waited = dining()
    assert waited >= 0.2 - CLOCK_SLACK and first["data_quality"] == "none"
    for _ in range(2):                                        # the two cheaper replans
        again, waited = dining()
        assert waited < 0.15 and again["data_quality"] == "none"
    assert overpass.calls == 1                                # and the busy free server is not asked again
    overpass.release.set()
    finished()
    later, _ = dining()                                       # the late answer was kept and is used
    assert [r["name"] for r in later["veg"]] == ["Green Leaf"] and not osm._GIVEN_UP


@pytest.mark.parametrize("answer", [[], OSError("busy")])
def test_nothing_found_or_a_failure_is_remembered_for_a_short_while(monkeypatch, answer):
    overpass = Overpass(answer)
    overpass.release.set()
    monkeypatch.setattr(osm, "_post_with_mirrors", overpass)
    assert osm.live_restaurant_elements(*HERE) == []
    calls = overpass.calls
    assert osm.live_restaurant_elements(*HERE) == [] and overpass.calls == calls
    for memory in (osm._EMPTY, osm._FAILED):                  # after the short while it is asked again
        for key in memory:
            memory[key] -= osm.FAILURE_MEMORY + 1
    osm.live_restaurant_elements(*HERE)
    assert overpass.calls > calls


def test_places_and_restaurants_are_remembered_separately(monkeypatch):
    overpass = Overpass([])
    overpass.release.set()
    monkeypatch.setattr(osm, "_post_with_mirrors", overpass)
    osm.place_elements(*HERE)
    asked = overpass.calls
    osm.live_restaurant_elements(*HERE)
    assert overpass.calls > asked


def test_someone_who_has_not_given_up_still_gets_their_own_try(monkeypatch):
    overpass = Overpass([CAFE])
    monkeypatch.setattr(osm, "_post_with_mirrors", overpass)
    first = threading.Thread(target=osm.place_elements, args=HERE)
    first.start()
    while not osm._RUNNING:
        time.sleep(0.01)
    osm.gave_up_waiting("restaurants", *HERE)                 # another kind of search: places are unaffected
    second = threading.Thread(target=osm.place_elements, args=HERE)
    second.start()
    overpass.release.set()
    first.join(5)
    second.join(5)
    assert overpass.calls == 2 and not osm._GIVEN_UP


def test_the_records_say_why_it_was_skipped(dining, monkeypatch):
    overpass = Overpass([CAFE])
    monkeypatch.setattr(osm, "_post_with_mirrors", overpass)
    recorder = observe.Recorder(RecordStore(":memory:"), False)
    with recorder.run("plan"):
        dining()
        dining()
    steps = [s for s in recorder.store.spans() if s["name"] == "openstreetmap.restaurants" and s["type"] == "retrieval"]
    assert [(s["status"], s["attrs"].get("reason")) for s in steps] == [("skipped", "still_running")]
    overpass.release.set()
    finished()


# ---------------------------------------------------------------- how long a plan waits
GUIDE_EATERY = {"type": "wv", "tags": {"name": "Trattoria Uno", "amenity": "restaurant",
                                       "description:en": "Famous for fish."}}


def _released_after(overpass, seconds):
    timer = threading.Timer(seconds, overpass.release.set)
    timer.start()
    return timer


def _names(result):
    return {r["name"] for key in ("veg", "nonveg", "other") for r in result[key]}


@pytest.fixture
def waits(dining, monkeypatch):
    monkeypatch.setattr(places_tools, "DINING_GRACE", 1.5)
    monkeypatch.setattr(places_tools, "DINING_GRACE_WITH_GUIDE", 0.1)
    return dining


def test_with_restaurants_from_the_guide_the_plan_waits_only_briefly_for_the_map(waits, monkeypatch):
    monkeypatch.setattr(wikivoyage, "eat_listings", lambda *a, **k: [GUIDE_EATERY])
    overpass = Overpass([CAFE] * 8)
    monkeypatch.setattr(osm, "_post_with_mirrors", overpass)
    result, waited = waits()
    assert 0.1 - CLOCK_SLACK <= waited < 1.0
    assert _names(result) == {"Trattoria Uno"} and result["data_quality"] == "wikivoyage"
    overpass.release.set()
    finished()
    later, _ = waits()                                        # the map's late answer is kept for next time
    assert _names(later) == {"Trattoria Uno", "Green Leaf"}


def test_with_none_from_the_guide_the_plan_gives_the_map_longer(waits, monkeypatch):
    overpass = Overpass([CAFE] * 8)
    monkeypatch.setattr(osm, "_post_with_mirrors", overpass)
    timer = _released_after(overpass, 0.4)                    # later than the short wait, within the longer one
    result, _ = waits()
    timer.join()
    assert _names(result) == {"Green Leaf"}
    finished()


def test_a_guide_listing_too_far_to_show_does_not_count(waits, monkeypatch):
    far = {"type": "wv", "tags": {**GUIDE_EATERY["tags"], "x_lat": HERE[0] + 1, "x_lon": HERE[1]}}
    monkeypatch.setattr(wikivoyage, "eat_listings", lambda *a, **k: [far])
    overpass = Overpass([CAFE] * 8)
    monkeypatch.setattr(osm, "_post_with_mirrors", overpass)
    timer = _released_after(overpass, 0.4)
    result, _ = waits()
    timer.join()
    assert _names(result) == {"Green Leaf"}
    finished()


SPOT = {"elements": [{"tags": {"name": "Old Lighthouse", "tourism": "viewpoint"}}]}


@pytest.fixture
def curated(monkeypatch):
    monkeypatch.setenv("REAL_DATA", "1")
    monkeypatch.setattr(places_tools, "NEARBY_GRACE", 0.2)
    monkeypatch.setattr(wikivoyage, "load_chunks", lambda *a, **k: [])

    def search():
        started = time.monotonic()
        result = places_tools.search_places("goa")
        return result, time.monotonic() - started
    return search


class SlowNearby(Overpass):
    def __call__(self, query, timeout=0, budget=0):
        super().__call__(query)
        return self.answer


def test_slow_nearby_ideas_are_not_waited_for_and_are_kept_when_they_arrive(curated, monkeypatch):
    server = SlowNearby(SPOT)
    monkeypatch.setattr(osm, "_post", server)
    first, waited = curated()
    assert 0.2 - CLOCK_SLACK <= waited < 1.5 and first["nearby"] == [] and first["candidates"]
    again, waited = curated()                                 # a replan: no second wait, no second request
    assert waited < 0.15 and again["nearby"] == [] and server.calls == 1
    server.release.set()
    finished()
    later, _ = curated()
    assert [n["name"] for n in later["nearby"]] == ["Old Lighthouse"] and server.calls == 1
    osm.forget_recent()                                       # also kept on disk
    assert curated()[0]["nearby"] == later["nearby"] and server.calls == 1 and not osm._GIVEN_UP


@pytest.mark.parametrize("answer", [{"elements": []}, OSError("busy")])
def test_empty_or_failed_nearby_ideas_are_not_asked_again_at_once(curated, monkeypatch, answer):
    calls = []

    def server(query, timeout=0):
        calls.append(query)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(osm, "_post", server)
    for _ in range(3):
        assert curated()[0]["nearby"] == []
    assert len(calls) == 1


def test_the_guide_text_and_nearby_ideas_are_fetched_at_the_same_time(curated, monkeypatch):
    both = threading.Barrier(2, timeout=3)                    # breaks unless the two run together
    met = []

    def tips(*a, **k):
        both.wait()
        met.append("tips")
        return []

    def server(query, timeout=0):
        both.wait()
        met.append("nearby")
        return SPOT
    monkeypatch.setattr(wikivoyage, "load_chunks", tips)
    monkeypatch.setattr(places_tools, "NEARBY_GRACE", 3.0)
    monkeypatch.setattr(osm, "_post", server)
    result, _ = curated()
    assert sorted(met) == ["nearby", "tips"] and [n["name"] for n in result["nearby"]] == ["Old Lighthouse"]
