"""Save agent: marks the approved plan as saved. Nothing is booked and no payment is taken."""
from __future__ import annotations

from app.graph.state import entry

SAVED_MESSAGE = ("Trip successfully saved! Your itinerary has been approved and saved. No bookings or payments "
                 "have been made.")
# plans approved while approving still made a mock booking; they are shown as saved trips
EARLIER_APPROVED = "booked"
FINISHED = ("saved", "cancelled", EARLIER_APPROVED)      # approving or changing these does nothing


def save_node(state: dict, deps) -> dict:
    """The engine stores the state after this step, which is what saves the trip. Safe to repeat."""
    return {"status": "saved", "message": SAVED_MESSAGE,
            "log": [entry("save", "approved plan saved; nothing booked or paid")]}


def as_saved(state: dict) -> dict:
    """The state as it is shown: a plan approved under the old mock booking reads as saved."""
    if state.get("status") != EARLIER_APPROVED:
        return state
    shown = {k: v for k, v in state.items() if k != "booking"}
    summary = str(state.get("summary") or "").split("\n## Booking")[0].rstrip()
    return {**shown, "status": "saved", "message": SAVED_MESSAGE, "summary": summary}
