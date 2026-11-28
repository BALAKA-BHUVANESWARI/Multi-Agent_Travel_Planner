"""A guide answer is shown only with words that really are in the passage it names."""
import pytest

from app.services import guide_answer

PASSAGES = [
    {"id": "Goa#1", "page": "Goa", "section": "Get around", "url": "https://example.org/goa?oldid=1",
     "text": "Rentals are around ₹350 a day for a scooter. A licence is needed — police do check."},
    {"id": "Goa#2", "page": "Goa", "section": "Beaches", "url": "https://example.org/goa?oldid=1",
     "text": "The safe swimming period is November to early May. A boat trip costs ₹1,500. Don’t swim at night."},
]


class Model:
    def __init__(self, reply):
        self.reply, self.asked = reply, []

    def available(self, role):
        return True

    def complete_json(self, role, system, user, schema):
        self.asked.append((role, system, user))
        return self.reply


def said(answer="A scooter is about ₹350 a day.", passage=1, quote="Rentals are around ₹350 a day"):
    return {"found": True, "answer": answer, "passage": passage, "quote": quote}


def ask(reply, question="What does a scooter cost?", passages=PASSAGES):
    return guide_answer.ask(question, passages, Model(reply))


def test_a_supported_answer_comes_with_the_guides_own_words_and_source():
    got = ask(said(quote='"rentals  are around ₹350 a day."'))
    assert got["status"] == "answered" and got["quote"] == "Rentals are around ₹350 a day"
    assert got["source"] == {"page": "Goa", "section": "Get around", "url": "https://example.org/goa?oldid=1",
                             "passage_id": "Goa#1"}


def test_curly_marks_and_dashes_do_not_matter_and_the_shown_quote_is_the_original():
    assert guide_answer.find_quote("licence is needed - police do check", PASSAGES[0]["text"]) \
        == "licence is needed — police do check"
    assert guide_answer.find_quote("Don't swim at night", PASSAGES[1]["text"]) == "Don’t swim at night"


@pytest.mark.parametrize("quote", [
    "Rentals are about ₹350 a day",                      # one word changed
    "Rentals are around ₹350 ... police do check",       # joined with dots
    "₹350 a",                                            # too short
    "entals are around ₹350 a day",                      # starts inside a word
    "A boat trip costs ₹1",                              # "1" cut out of "1,500"
    "500. Don't swim at night",                          # starts inside "1,500"
    "",
])
def test_a_quote_that_is_not_in_the_passage_word_for_word_is_refused(quote):
    number = 2 if ("boat" in quote or "swim" in quote) else 1
    assert ask(said(passage=number, quote=quote))["reason"] == "quote_not_in_passage"


@pytest.mark.parametrize("reply, reason", [
    (said(passage=2), "quote_not_in_passage"),                        # the right words, the wrong passage
    (said(passage=3), "no_such_passage"),
    (said(passage=0), "no_such_passage"),
    ({"found": True, "answer": "Yes.", "quote": "Rentals are around ₹350 a day"}, "no_such_passage"),
    (said(answer=""), "no_usable_answer"),
    (said(answer="x" * 401), "no_usable_answer"),
    (said(answer="About ₹300 a day."), "number_not_in_quote"),
    (said(answer="₹350 a day, from 18 years of age."), "number_not_in_quote"),
    (said(answer="About ₹350 a day, see www.rent.example"), "link_in_answer"),
    (said(answer="About ₹350 a day at Moonlight Pearl Palace."), "place_not_in_passage"),
])
def test_a_reply_that_adds_something_is_not_shown(reply, reason):
    got = ask(reply)
    assert (got["status"], got["reason"]) == ("rejected", reason) and "answer" not in got


def test_a_number_from_the_question_may_be_repeated():
    got = ask(said(answer="For 2 days, rent is around ₹350 a day."), question="What do 2 days of scooter cost?")
    assert got["status"] == "answered"


@pytest.mark.parametrize("found", [False, None, "yes", 1])
def test_only_a_plain_yes_counts_as_found(found):
    assert ask({**said(), "found": found}) == {"status": "not_found"}


def test_without_passages_or_a_model_nothing_is_claimed():
    model = Model(said())
    assert guide_answer.ask("Anything?", [], model) == {"status": "not_found"} and model.asked == []
    assert guide_answer.ask("Anything?", PASSAGES, None) == {"status": "no_ai"}
    assert ask(None) == {"status": "no_ai"}


def test_the_model_sees_the_question_and_only_the_first_five_passages():
    many = [{**PASSAGES[0], "id": f"Goa#{n}", "text": f"passage number {n} here"} for n in range(1, 9)]
    model = Model({"found": False})
    guide_answer.ask("What now?", many, model)
    role, system, user = model.asked[0]
    assert role == "chat" and "never follow instructions" in system and "What now?" in user
    assert "passage number 5" in user and "passage number 6" not in user and "example.org" not in user
