"""Code tests for the booking rules. Free to run: they don't use OpenAI.

    .venv/bin/python -m pytest
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from tests import database  # must come before main and agent

import agent
import load_policies
import main
import setup_database
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command
from voice_approval import yes_or_no

api = TestClient(main.app)
PHONE = "9876543210"


@pytest.fixture(autouse=True)
def fresh_database():
    database.reset()


def change(query, *values):
    with main.connect() as db:
        db.execute(query, values)


def seat_status(seat_no="L4"):
    with main.connect() as db:
        return db.execute(
            "SELECT status FROM seats WHERE trip_id = 1 AND seat_no = %s", (seat_no,)
        ).fetchone()["status"]


def hold(seat_no="L4"):
    return api.post("/holds", json={"trip_id": 1, "seat_no": seat_no})


def confirm(hold_code, phone=PHONE):
    return api.post("/bookings", json={"hold_code": hold_code, "passenger_name": "Asha", "phone": phone})


def book():
    return confirm(hold().json()["hold_code"]).json()


def leaves_in(hours):
    """Move trip 1 so that it leaves this many hours from now."""
    change(
        f"UPDATE trips SET departure_time = {main.NOW_IN_INDIA} + make_interval(mins => %s), "
        f"arrival_time = {main.NOW_IN_INDIA} + interval '9 days' WHERE trip_id = 1",
        int(hours * 60),
    )


# ---------- Searching ----------

def test_bangalore_finds_bengaluru_buses():
    with main.connect() as db:
        day = db.execute("SELECT departure_time::date AS day FROM trips WHERE trip_id = 1").fetchone()["day"]
    buses = api.get("/buses", params={"from_city": "Bangalore", "to_city": "madras", "travel_date": day}).json()
    assert [bus["fare"] for bus in buses] == [600, 850]


# ---------- Holding and booking ----------

def test_twenty_people_want_one_seat_and_one_gets_it():
    with ThreadPoolExecutor(20) as people:
        codes = list(people.map(lambda _: hold().status_code, range(20)))
    assert sorted(codes) == [200] + [409] * 19


def test_second_person_waits_while_the_first_is_taking_the_seat():
    """Forces the exact clash: Ravi asks for L4 while Asha's hold is only half finished."""
    with ThreadPoolExecutor(1) as ravi:
        with main.connect() as asha:
            asha.execute("SELECT 1 FROM seats WHERE trip_id = 1 AND seat_no = 'L4' FOR UPDATE")
            ravis_answer = ravi.submit(hold)
            with pytest.raises(TimeoutError):  # Ravi has to wait
                ravis_answer.result(timeout=0.5)
            asha.execute(
                "UPDATE seats SET status = 'held', hold_code = 'asha', held_until = now() + interval '5 minutes' "
                "WHERE trip_id = 1 AND seat_no = 'L4'"
            )
        assert ravis_answer.result(timeout=5).status_code == 409


def test_database_itself_refuses_a_second_booking():
    book()
    with pytest.raises(main.psycopg.errors.UniqueViolation):
        change(
            "INSERT INTO bookings (pnr, seat_id, passenger_name, phone) "
            "SELECT 'BXCHEAT', seat_id, 'Ravi', '9000000000' FROM bookings LIMIT 1"
        )


def test_expired_hold_cannot_be_booked_and_frees_the_seat():
    code = hold().json()["hold_code"]
    change("UPDATE seats SET held_until = now() - interval '1 second' WHERE status = 'held'")
    assert confirm(code).status_code == 409
    assert hold().status_code == 200


def test_released_seat_is_free_again():
    api.post("/holds/release", json={"hold_code": hold().json()["hold_code"]})
    assert seat_status() == "available"


def test_wrong_phone_format_is_refused():
    assert confirm(hold().json()["hold_code"], phone="12345").status_code == 422


def test_bus_that_has_left_cannot_be_booked():
    leaves_in(-1)
    assert hold().status_code == 409


# ---------- Privacy ----------

def test_wrong_phone_and_wrong_pnr_get_the_same_answer():
    pnr = book()["pnr"]
    wrong_phone = api.post("/bookings/status", json={"pnr": pnr, "phone": "9000000000"})
    wrong_pnr = api.post("/bookings/status", json={"pnr": "BXZZZZZZ", "phone": PHONE})
    assert wrong_phone.status_code == wrong_pnr.status_code == 404
    assert wrong_phone.json() == wrong_pnr.json()


# ---------- Cancelling and refunds ----------

@pytest.mark.parametrize("hours, refund", [
    (48, "765.00"), (24, "765.00"), (23.9, "425.00"), (12, "425.00"), (11.9, "0.00"), (1, "0.00"),
])
def test_refund_rules(hours, refund):
    now = datetime(2027, 1, 1)
    assert main.refund_for(Decimal("850"), now + timedelta(hours=hours), now) == Decimal(refund)


def test_refund_rules_match_the_written_policy():
    policy = (database.PROJECT / "policies" / "refunds.md").read_text(encoding="utf-8")
    for hours, percent in main.REFUND_RULES:
        assert any(f"{hours} hours" in line and f"{percent}%" in line for line in policy.splitlines())


def test_cancelling_frees_the_seat_and_works_only_once():
    leaves_in(30)
    details = {"pnr": book()["pnr"], "phone": PHONE}
    assert api.post("/bookings/cancel", json=details).json()["refund_amount"] == 765
    assert seat_status() == "available"
    assert api.post("/bookings/cancel", json=details).status_code == 409


def test_not_cancelled_if_the_refund_has_dropped():
    leaves_in(30)
    pnr = book()["pnr"]
    leaves_in(20)
    answer = api.post("/bookings/cancel", json={"pnr": pnr, "phone": PHONE, "expected_refund": 765})
    assert answer.status_code == 409
    assert seat_status() == "booked"


def test_cannot_cancel_after_departure():
    pnr = book()["pnr"]
    leaves_in(-1)
    assert api.post("/bookings/cancel", json={"pnr": pnr, "phone": PHONE}).status_code == 409


# ---------- The online demo ----------

def test_daily_message_limit(monkeypatch):
    monkeypatch.setenv("DAILY_MESSAGE_LIMIT", "3")
    codes = [api.post("/messages/count").status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def test_restarting_the_app_keeps_bookings(monkeypatch):
    loads = []

    def pretend_embed(texts):
        loads.append(len(texts))
        return [str([1.0] + [0.0] * 1535) for _ in texts]

    monkeypatch.setattr(load_policies, "embed", pretend_embed)
    change("DROP TABLE bookings, seats, trips, buses, policies")  # like a brand new database
    setup_database.setup()
    pnr = book()["pnr"]
    setup_database.setup()  # restart
    assert api.post("/bookings/status", json={"pnr": pnr, "phone": PHONE}).status_code == 200
    assert len(loads) == 1  # policies were loaded once, not on every restart


# ---------- The agent can't book without a yes ----------

class PretendAI:
    """Stands in for OpenAI: asks to book a seat, then repeats the result."""

    def __init__(self, **_):
        pass

    def bind_tools(self, *_, **__):
        return self

    def invoke(self, messages):
        assert "hold_code" not in str(messages)  # the AI must never see it
        if isinstance(messages[-1], HumanMessage):
            details = {"trip_id": 1, "seat_no": "L4", "passenger_name": "Asha", "phone": PHONE}
            return AIMessage("", tool_calls=[{"name": "book_seat", "args": details, "id": "1"}])
        return AIMessage(messages[-1].content)


@pytest.mark.parametrize("answer, status", [(True, "booked"), (False, "available"), ("yes", "available")])
def test_agent_waits_for_approval(monkeypatch, answer, status):
    monkeypatch.setattr(agent, "ChatOpenAI", PretendAI)
    monkeypatch.setattr(agent, "booking_api", api)
    graph, config = agent.build_agent(), {"configurable": {"thread_id": "test"}}

    graph.invoke({"messages": [HumanMessage("Book L4")]}, config)
    assert graph.get_state(config).interrupts  # paused
    assert seat_status() == "held"             # not booked yet

    graph.invoke(Command(resume=answer), config)
    assert seat_status() == status


# ---------- What counts as yes on a call ----------

@pytest.mark.parametrize("heard, action, meaning", [
    ("Yes.", "book", True),
    ("Yes, please book it.", "book", True),
    ("Yes, cancel it", "cancel", True),
    ("No", "book", False),
    ("Yes, no, wait", "book", False),
    ("Don't book it", "book", False),
    ("Yes, cancel it", "book", False),
    ("Yes, but how much is it?", "book", None),
    ("Yes, book seat L5", "book", None),
    ("Okay", "book", None),
])
def test_yes_or_no(heard, action, meaning):
    assert yes_or_no(heard, action) is meaning


def test_phone_and_pnr_are_tidied():
    assert agent.tidy_phone("+91 98765-43210") == PHONE
    assert agent.tidy_pnr("b x, a f j 6 s 2") == "BXAFJ6S2"
