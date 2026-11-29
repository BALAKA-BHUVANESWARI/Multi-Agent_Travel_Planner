"""Travel-guide answers in the chat, with a stand-in guide and a pretend AI. No internet."""
import json

import pytest

from app.integrations import wikivoyage_guide
from app.services import chat_service, guide_answer, guide_chat
from app.services.trip_service import PlannerService

GOA = "Plan a 5 day trip to Goa from Delhi in December, budget 3 lakh for 2 by flight"
SWIM = "The safe swimming period in Goa is November to early May."
PAGE = {"title": "Goa", "url": "https://en.wikivoyage.org/w/index.php?oldid=1", "revised": "2026-01-02",
        "text": "Goa is on the coast.\n== Stay safe ==\nDo not swim in the monsoon. " + SWIM + "\n"
                "== Get around ==\nA metro ticket is not sold because there is no metro; scooters can be rented."}
GOOD = {"found": True, "answer": "It is safe to swim from November to early May.", "passage": 1, "quote": SWIM}
QUESTION = "which months are safe for a swim?"


class Pretend:
    """An AI that answers the guide job and the plan job as told."""

    def __init__(self, guide=None, plan="The plan does not say."):
        self.guide, self.plan, self.asked = guide, plan, []

    def available(self, role):
        return True

    def complete_json(self, role, system, user, schema):
        job = "guide" if system == guide_answer.SYSTEM else "plan"
        self.asked.append((job, user))
        if job == "guide":
            return self.guide
        return {"answer": self.plan} if self.plan else None

    def begin_run(self):
        pass


@pytest.fixture
def setup(make, monkeypatch):
    def _setup(ai, page=PAGE):
        planner = make()
        service = PlannerService(planner)
        thread = service.plan(GOA)["thread_id"]
        planner.deps.llm = ai
        loaded = []
        service.guides = guide_chat.Guides(load=lambda title: loaded.append(title) or page)
        monkeypatch.setattr(guide_chat, "enabled", lambda: True)
        return (lambda message: service.chat({"message": message, "thread_id": thread})), service, thread, loaded
    return _setup


def test_an_answer_comes_with_the_whole_passage_and_its_source(setup):
    ai = Pretend(guide=GOOD)
    say, _, _, loaded = setup(ai)
    got = say(QUESTION)
    assert got["source"] == "guide" and got["reply"] == GOOD["answer"] and loaded == ["Goa"]
    shown = got["guide"]
    assert shown["quote"] in shown["passage"] and "Do not swim in the monsoon." in shown["passage"]
    assert (shown["url"], shown["section"], shown["credit"]) == (PAGE["url"], "Stay safe", guide_chat.CREDIT)
    assert [job for job, _ in ai.asked] == ["guide"]


def test_only_the_question_and_guide_passages_go_with_a_guide_question(setup):
    ai = Pretend(guide=GOOD)
    say = setup(ai)[0]
    say(QUESTION)
    sent = json.loads(ai.asked[0][1])
    assert set(sent) == {"question", "passages"} and sent["question"] == QUESTION


@pytest.mark.parametrize("reply", [{"found": False},
                                   {**GOOD, "quote": "Swimming is safe all year round."},
                                   {**GOOD, "answer": "Swim from November to May for 500 rupees."}])
def test_without_a_checked_answer_the_chat_says_there_is_not_enough(setup, reply):
    say = setup(Pretend(guide=reply, plan=None))[0]
    got = say(QUESTION)
    assert got["reply"] == guide_answer.NOT_ENOUGH and got["source"] == "rules"
    assert got["guide"]["url"] == PAGE["url"] and "passage" not in got["guide"]
    assert "500" not in str(got)


def test_when_the_guide_has_no_answer_the_plan_may_still_have_one(setup):
    ai = Pretend(guide={"found": False}, plan="The plan does not say.")
    got = setup(ai)[0]("would a swim suit my parents?")
    assert got["source"] == "ai" and got["guide"]["page"] == "Goa"
    assert got["reply"] == f"{guide_answer.NOT_ENOUGH}\nAbout your plan: The plan does not say."
    assert [job for job, _ in ai.asked] == ["guide", "plan"]


@pytest.mark.parametrize("question", ["is my hotel near the beach?", "is this plan too tiring?",
                                      "what makes our trip special?"])
def test_questions_about_the_own_plan_do_not_open_the_guide(setup, question):
    ai = Pretend(guide=GOOD)
    say, _, _, loaded = setup(ai)
    say(question)
    assert loaded == [] and "guide" not in [job for job, _ in ai.asked]


def test_a_rule_answer_offers_the_guide_and_the_offer_works(setup):
    ai = Pretend(guide=GOOD)
    say, _, _, loaded = setup(ai)
    first = say("how much is it to swim?")
    assert first["source"] == "rules" and "Estimated total" in first["reply"] and loaded == [] and ai.asked == []
    offer = first["suggestions"][0]
    assert offer == {"label": "Check the travel guide", "send": "guide: how much is it to swim?"}
    assert say(offer["send"])["source"] == "guide"


@pytest.mark.parametrize("message", ["guide: do I need a visa?", "guide: where is the police station?",
                                     "do we need a visa for swimming?"])
def test_visa_and_emergency_questions_never_reach_the_guide(setup, message):
    ai = Pretend(guide=GOOD)
    say, _, _, loaded = setup(ai)
    say(message)
    assert loaded == [] and ai.asked == []


@pytest.mark.parametrize("message", ["guide: make it cheaper", "guide: approve and book it"])
def test_a_guide_question_never_changes_or_books(setup, message):
    say, service, thread, _ = setup(Pretend(guide={"found": False}))
    before = service.get(thread)
    say(message)
    assert service.get(thread) == before


def test_no_guide_and_no_model_are_said_plainly(setup):
    assert "couldn't get a travel guide" in setup(Pretend(guide=GOOD, plan=None), page=None)[0]("guide: " + QUESTION)["reply"]

    class Off(Pretend):
        def available(self, role):
            return False
    got = setup(Off(plan=None))[0]("guide: " + QUESTION)
    assert "without a reply from an AI model" in got["reply"] and got["guide"]["url"] == PAGE["url"]


def test_offline_mode_has_no_guides(make):
    service = PlannerService(make())                     # conftest sets REAL_DATA=0
    thread = service.plan(GOA)["thread_id"]
    assert not guide_chat.enabled()
    got = service.chat({"message": "guide: " + QUESTION, "thread_id": thread})
    assert "switched off" in got["reply"] and got["guide"] is None


def test_a_guide_question_without_a_plan_asks_for_one():
    got = chat_service.respond("guide: " + QUESTION, None, plan=None, revise=None, ask_ai=None)
    assert "Make a plan first" in got["reply"]


def _wiki_reply(text, title="Goa", revid=5):
    return {"query": {"pages": [{"title": title, "extract": text,
                                 "revisions": [{"revid": revid, "timestamp": "2026-03-04T05:06:07Z"}]}]}}


def test_the_guide_address_is_built_from_the_version_and_the_guide_is_kept():
    calls = []
    found = wikivoyage_guide.load("Goa", fetch=lambda t: calls.append(t) or _wiki_reply("Some text."))
    assert found == {"title": "Goa", "url": "https://en.wikivoyage.org/w/index.php?oldid=5",
                     "revised": "2026-03-04", "text": "Some text."}
    assert wikivoyage_guide.load("Goa", fetch=lambda t: pytest.fail("should be saved")) == found and calls == ["Goa"]


@pytest.mark.parametrize("reply", [{}, _wiki_reply(""), {"query": {"pages": [{"title": "X", "missing": True}]}},
                                   _wiki_reply("text", revid="javascript:alert(1)")])
def test_a_missing_or_odd_guide_is_none(reply):
    assert wikivoyage_guide.load("Nowhere", fetch=lambda t: reply) is None


def test_a_model_that_cannot_load_leaves_search_by_words(monkeypatch):
    monkeypatch.setenv("GUIDE_SEARCH", "meaning")
    tried = []

    def broken():
        tried.append(1)
        raise ImportError("no fastembed")
    guides = guide_chat.Guides(load=lambda t: PAGE, embedder=broken)
    for _ in range(2):
        assert any(SWIM in p["text"] for p in guides.search(PAGE, QUESTION))
    assert tried == [1]
