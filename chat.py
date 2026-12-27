"""The chat page.

Keep the booking API running in another Terminal window, then start with:
    .venv/bin/python -m streamlit run chat.py
"""

import hmac
import os
import time
import uuid
from datetime import datetime

import streamlit as st
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.types import Command
from openai import AuthenticationError, OpenAIError, RateLimitError

from agent import BookingProblem, build_agent, call_api

st.set_page_config(page_title="Bus booking assistant", page_icon="🚌")
st.title("🚌 Bus booking assistant")
st.caption("Demo with made-up buses. No real tickets or payments.")

if not os.getenv("OPENAI_API_KEY"):
    st.error("No OpenAI key found. Add it to the .env file, then restart this page.")
    st.stop()

# Online, APP_PASSWORD is set so that strangers can't use up the OpenAI credit.
# On your own computer it isn't set, so there is no password.
password = os.getenv("APP_PASSWORD")
if password and not st.session_state.get("signed_in"):
    typed = st.text_input("Demo password", type="password")
    if typed:
        if hmac.compare_digest(typed.encode(), password.encode()):
            st.session_state.signed_in = True
            st.rerun()
        time.sleep(1)  # slows down guessing
        st.error("That password isn't right.")
    st.stop()


@st.cache_resource
def get_agent():
    return build_agent()


agent = get_agent()
if "chat_id" not in st.session_state:
    st.session_state.chat_id = str(uuid.uuid4())
config = {"configurable": {"thread_id": st.session_state.chat_id}}


def run(step):
    """Move the agent forward until it replies or needs a yes/no."""
    st.session_state.error = None
    try:
        # Answering Yes or No (a Command) is always allowed, so a booking is never left half done.
        if os.getenv("DAILY_MESSAGE_LIMIT") and not isinstance(step, Command):
            call_api("POST", "/messages/count")
        with st.spinner("Working on it..."):
            agent.invoke(step, config)
    except BookingProblem as problem:
        st.session_state.error = str(problem)
    except AuthenticationError:
        st.session_state.error = "OpenAI didn't accept the key. Check the .env file, then restart this page."
    except RateLimitError:
        st.session_state.error = "OpenAI refused the request. Check that your account has credit, then try again."
    except OpenAIError as error:
        st.session_state.error = f"OpenAI had a problem: {error}"
    st.rerun()


def nice_time(value):
    return datetime.fromisoformat(value).strftime("%d %b %Y, %I:%M %p")


state = agent.get_state(config)

for message in state.values.get("messages", []):
    if isinstance(message, (HumanMessage, AIMessage)) and message.text:
        with st.chat_message("user" if isinstance(message, HumanMessage) else "assistant"):
            st.markdown(message.text)

waiting = state.interrupts[0].value if state.interrupts else None
stuck = bool(state.next) and not waiting  # the last step failed, for example a wrong key

if waiting:
    d = waiting["details"]
    booking = waiting["action"] == "book"
    with st.container(border=True):
        st.subheader("Book this seat?" if booking else f"Cancel booking {d['pnr']}?")
        st.markdown(
            f"**{d['from_city']} → {d['to_city']}**  \n"
            f"{d['operator']}, {d['bus_type']}, seat **{d['seat_no']}**  \n"
            f"Leaves {nice_time(d['departure_time'])}  \n"
            f"Arrives {nice_time(d['arrival_time'])}  \n"
            f"Fare **₹{d['fare']:,.0f}**"
        )
        if not booking:
            st.markdown(f"You will get back **₹{d['refund_if_cancelled_now']:,.2f}** (demo, no real money)")
        st.text(f"Passenger: {d['passenger_name']}, {d['phone']}")
        yes, no = st.columns(2)
        if yes.button("Yes, book it" if booking else "Yes, cancel it", type="primary", width="stretch"):
            run(Command(resume=True))
        if no.button("No", width="stretch"):
            run(Command(resume=False))

if stuck or st.session_state.get("error"):
    st.error(st.session_state.get("error") or "Something went wrong.")
if stuck and st.button("Try again"):
    run(None)

text = st.chat_input("Where would you like to go?", max_chars=500, disabled=bool(waiting or stuck))
if text:
    with st.chat_message("user"):
        st.markdown(text)
    run({"messages": [HumanMessage(text)]})
