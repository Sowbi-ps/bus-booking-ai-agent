"""Approval by voice. Our code decides what counts as yes. The AI is not asked."""

import re
from datetime import datetime

YES_WORDS = {"yes", "yeah", "yep", "confirm", "confirmed", "correct"}
NO_WORDS = {"no", "nope", "not", "dont", "stop", "wait", "never", "nevermind", "change", "wrong"}
FILLER_WORDS = {
    "please", "ok", "okay", "sure", "go", "ahead", "do", "it", "that", "thats", "is", "right",
    "the", "my", "this", "i", "want", "to", "seat", "ticket", "booking", "thanks", "thank", "you",
}


def yes_or_no(heard: str, action: str) -> bool | None:
    """True for a clear yes, False for a no, None if it isn't clear.

    A clear yes contains a yes word and nothing unexpected, so "yes, but how much is it?" is unclear.
    """
    words = set(re.findall(r"[a-z]+", heard.lower().replace("'", "").replace("’", "")))
    if words & NO_WORDS or (action == "book" and "cancel" in words):
        return False
    if words & YES_WORDS and words <= YES_WORDS | FILLER_WORDS | {action}:
        return True
    return None


def spell(text: str) -> str:
    return ", ".join(text)


def approval_question(waiting: dict) -> str:
    """Read out the details from the booking system, not the AI's version of them."""
    d = waiting["details"]
    leaves = datetime.fromisoformat(d["departure_time"])
    trip = (
        f"seat {spell(d['seat_no'])}, on {d['operator']}, from {d['from_city']} to {d['to_city']}, "
        f"leaving on {leaves.day} {leaves:%B} at {leaves:%I:%M %p}".replace(" at 0", " at ")
    )
    if waiting["action"] == "book":
        return (
            f"Let me check the details. {trip}. The fare is {d['fare']:g} rupees. "
            f"The passenger is {d['passenger_name']}, phone number {spell(d['phone'])}. "
            "Shall I book it? Please say yes or no."
        )
    return (
        f"You are about to cancel {trip}. You will get back "
        f"{d['refund_if_cancelled_now']:g} rupees. Shall I cancel it? Please say yes or no."
    )
