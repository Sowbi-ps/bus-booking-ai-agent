"""The AI agent.

The agent is a graph with three boxes:

    think  ->  act  ->  (back to think)
                 \\->  approve  ->  (back to think)

think    the AI reads the chat and either replies or picks a tool
act      our code runs that tool by calling the booking API
approve  for booking and cancelling, our code pauses until the customer says yes
"""

import os
import re
from datetime import datetime
from functools import partial
from typing import Annotated, TypedDict
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from langchain_core.messages import SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import interrupt
from pydantic import ValidationError

load_dotenv()  # reads OPENAI_API_KEY from the .env file

MODEL = os.getenv("OPENAI_MODEL", "gpt-6-luna")
booking_api = httpx.Client(base_url=os.getenv("API_URL", "http://127.0.0.1:8000"), timeout=10)

INSTRUCTIONS = """You are a friendly bus booking assistant in India. Today is {today}.

- Get every bus, seat, fare and booking detail from your tools. Never make one up.
- If a detail is missing, ask for it. Keep replies short. Show fares in rupees and times like 9:00 PM.
- To book you need a trip, a seat, the passenger's name and a 10-digit phone number.
- For questions about rules, such as refunds, baggage, boarding, children or pets, call
  search_policies. Answer only from the sections it returns, and name the policy you used. If they
  don't answer the question, say you don't have that information and offer a callback.
- Never work out a refund in rupees yourself. For a real booking, use refund_if_cancelled_now from
  check_booking. Otherwise give the percentage from the policy.
- If the customer wants a person, or you can't help, offer a callback. Ask for their phone number,
  then call request_callback. Don't promise when someone will call.
- To check or cancel a booking you need the PNR and the phone number.
- When you have the details, call book_seat or cancel_booking straight away. The app then shows
  the customer a Yes/No question, so don't ask for confirmation yourself.
- Say something is booked or cancelled only after the tool says so.
- No real money is taken; this is a demo. For anything other than bus travel, politely decline."""


# ---------- Talking to the booking API ----------

class BookingProblem(Exception):
    """Something the customer should hear about, such as 'Seat not available'."""


def call_api(method: str, path: str, **details):
    try:
        response = booking_api.request(method, path, **details)
    except httpx.HTTPError:
        raise BookingProblem("The booking system can't be reached right now")
    if response.status_code >= 500:
        raise BookingProblem("The booking system had an error")
    if response.is_error:
        raise BookingProblem(str(response.json()["detail"]))
    return response.json()


def tidy_phone(phone: str) -> str:
    """'+91 98765 43210' becomes '9876543210'."""
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if not re.fullmatch(r"[6-9][0-9]{9}", digits):
        raise BookingProblem("The phone number must be 10 digits and start with 6, 7, 8 or 9")
    return digits


def tidy_pnr(pnr: str) -> str:
    """'b x a f j 6 s 2' becomes 'BXAFJ6S2'."""
    return re.sub(r"[^A-Za-z0-9]", "", pnr).upper()


# ---------- The tools the AI can pick ----------
# The AI reads each description to decide which tool to use.

@tool
def search_buses(from_city: str, to_city: str, travel_date: str) -> list:
    """Find buses between two cities on a date written as YYYY-MM-DD."""
    return call_api(
        "GET", "/buses",
        params={"from_city": from_city, "to_city": to_city, "travel_date": travel_date},
    )


@tool
def show_free_seats(trip_id: int) -> list:
    """List the free seats on a trip, using the trip_id from search_buses."""
    return call_api("GET", f"/trips/{trip_id}/seats")


@tool
def check_booking(pnr: str, phone: str) -> dict:
    """Look up a booking."""
    return call_api("POST", "/bookings/status", json={"pnr": tidy_pnr(pnr), "phone": tidy_phone(phone)})


@tool
def search_policies(question: str) -> list | str:
    """Look up company rules on refunds, cancelling, baggage, boarding, ID, children and pets."""
    sections = call_api("POST", "/policies/search", json={"question": question})
    return sections or "No policy covers this question"


@tool
def request_callback(phone: str, problem: str) -> dict:
    """Save a request for a human to call the customer back."""
    return call_api("POST", "/support-requests", json={"phone": tidy_phone(phone), "problem": problem[:500]})


@tool
def book_seat(trip_id: int, seat_no: str, passenger_name: str, phone: str) -> dict:
    """Book one seat. The customer is asked to approve before it is final."""
    phone = tidy_phone(phone)
    hold = call_api("POST", "/holds", json={"trip_id": trip_id, "seat_no": seat_no})
    return {
        "action": "book",
        "hold_code": hold.pop("hold_code"),  # kept by our code, never shown to the AI
        "details": {**hold, "passenger_name": passenger_name, "phone": phone},
    }


@tool
def cancel_booking(pnr: str, phone: str) -> dict:
    """Cancel a booking. The customer is asked to approve before it is final."""
    phone = tidy_phone(phone)
    booking = call_api("POST", "/bookings/status", json={"pnr": tidy_pnr(pnr), "phone": phone})
    if booking["status"] == "cancelled":
        raise BookingProblem("This booking is already cancelled")
    if "refund_if_cancelled_now" not in booking:
        raise BookingProblem("This bus has already left, so the booking can't be cancelled")
    return {"action": "cancel", "details": {**booking, "phone": phone}}


TOOLS = {t.name: t for t in [
    search_buses, show_free_seats, check_booking, search_policies, request_callback,
    book_seat, cancel_booking,
]}
NEEDS_APPROVAL = {"book_seat", "cancel_booking"}


# ---------- The graph ----------

class State(TypedDict):
    messages: Annotated[list, add_messages]  # the whole chat so far
    pending: dict | None                     # a booking or cancellation waiting for a yes


def think(state: State, extra_instructions: str = ""):
    today = datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%A, %d %B %Y")
    model = ChatOpenAI(model=MODEL, use_responses_api=True).bind_tools(
        list(TOOLS.values()), parallel_tool_calls=False
    )
    instructions = INSTRUCTIONS.format(today=today) + extra_instructions
    reply = model.invoke([SystemMessage(instructions), *state["messages"]])
    return {"messages": [reply]}


def act(state: State):
    messages, pending = [], None
    for call in state["messages"][-1].tool_calls:
        try:
            if call["name"] not in TOOLS:
                raise BookingProblem("There is no such tool")
            if pending and call["name"] in NEEDS_APPROVAL:
                raise BookingProblem("Only one booking or cancellation at a time")
            result = TOOLS[call["name"]].invoke(call["args"])
            if call["name"] in NEEDS_APPROVAL:
                pending = {**result, "tool_call_id": call["id"]}
                continue  # the answer is added after the customer decides
        except BookingProblem as problem:
            result = f"Problem: {problem}"
        except ValidationError:
            result = "Problem: some details were missing or in the wrong format"
        messages.append(ToolMessage(str(result), tool_call_id=call["id"]))
    return {"messages": messages, "pending": pending}


def approve(state: State):
    pending = state["pending"]
    details = pending["details"]

    # The graph stops here. It continues only when the app sends True or False.
    said_yes = interrupt({"action": pending["action"], "details": details})

    try:
        if pending["action"] == "book":
            if said_yes is True:
                result = call_api("POST", "/bookings", json={
                    "hold_code": pending["hold_code"],
                    "passenger_name": details["passenger_name"],
                    "phone": details["phone"],
                })
            else:
                call_api("POST", "/holds/release", json={"hold_code": pending["hold_code"]})
                result = "The customer said no. Nothing was booked."
        elif said_yes is True:
            result = call_api("POST", "/bookings/cancel", json={
                "pnr": details["pnr"], "phone": details["phone"],
                "expected_refund": details["refund_if_cancelled_now"],
            })
        else:
            result = "The customer said no. The booking was not cancelled."
    except BookingProblem as problem:
        result = f"Problem: {problem}"

    return {"messages": [ToolMessage(str(result), tool_call_id=pending["tool_call_id"])], "pending": None}


def after_think(state: State):
    return "act" if state["messages"][-1].tool_calls else END


def after_act(state: State):
    return "approve" if state["pending"] else "think"


def build_agent(extra_instructions: str = ""):
    graph = StateGraph(State)
    graph.add_node("think", partial(think, extra_instructions=extra_instructions))
    graph.add_node("act", act)
    graph.add_node("approve", approve)
    graph.add_edge(START, "think")
    graph.add_conditional_edges("think", after_think, ["act", END])
    graph.add_conditional_edges("act", after_act, ["approve", "think"])
    graph.add_edge("approve", "think")
    return graph.compile(checkpointer=InMemorySaver())  # remembers the chat, and allows pausing
