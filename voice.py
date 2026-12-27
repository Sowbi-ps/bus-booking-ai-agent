"""Step 5: talk to the same agent out loud, like a support call.

Keep the booking API running in another Terminal window, then start with:
    .venv-voice/bin/python voice.py console
"""

import asyncio
import logging
import uuid

from langchain_core.messages import HumanMessage
from langgraph.types import Command
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, StopResponse, cli
from livekit.plugins import openai
from openai import OpenAIError

from agent import build_agent
from voice_approval import approval_question, yes_or_no

VOICE_INSTRUCTIONS = """

You are on a phone call, so everything you write is read aloud.
- Use one to three short sentences. No lists, symbols or formatting.
- Ask for one thing at a time. Offer at most three buses or seats, then ask if they want more.
- Say rupees, not the symbol. Never read out a trip_id.
- What you hear may be misheard. Before using a PNR or phone number, read it back one character at
  a time and ask if it is right.
- Read a new PNR slowly, one character at a time, separated by commas."""

GREETING = (
    "Hello, this is the automated bus booking assistant. This is a demo, so please use made-up "
    "details. How can I help?"
)


# ---------- One phone call ----------

class PhoneCall:
    """Passes what the caller said to the agent, and returns what to say back."""

    def __init__(self):
        self.agent = build_agent(VOICE_INSTRUCTIONS)
        self.config = {"configurable": {"thread_id": str(uuid.uuid4())}}
        self.asked_again = False

    def waiting(self) -> dict | None:
        interrupts = self.agent.get_state(self.config).interrupts
        return interrupts[0].value if interrupts else None

    def reply(self, heard: str) -> str:
        step = {"messages": [HumanMessage(heard)]}

        if waiting := self.waiting():
            answer = yes_or_no(heard, waiting["action"])
            if answer is None and not self.asked_again:
                self.asked_again = True
                return "Sorry, I need a clear yes or no. " + approval_question(waiting)
            step = Command(resume=answer is True)  # still unclear the second time counts as no
        self.asked_again = False

        try:
            state = self.agent.invoke(step, self.config)
        except OpenAIError:
            logging.exception("OpenAI had a problem")
            return "Sorry, I'm having a technical problem. Please say that again."

        if waiting := self.waiting():
            return approval_question(waiting)
        return state["messages"][-1].text or "Sorry, could you say that again?"


# ---------- Ears and mouth ----------

class VoiceAgent(Agent):
    def __init__(self):
        super().__init__(instructions="")  # our own agent does the thinking, not LiveKit's
        self.call = PhoneCall()

    async def on_enter(self):
        self.session.say(GREETING)

    async def on_user_turn_completed(self, turn_ctx, new_message):
        """Runs each time the caller finishes speaking."""
        heard = (new_message.text_content or "").strip()
        if heard:
            # In a thread, so the sound keeps flowing while the agent thinks.
            self.session.say(await asyncio.to_thread(self.call.reply, heard))
        raise StopResponse()  # we have replied, so LiveKit shouldn't


server = AgentServer()


@server.rtc_session()
async def start_call(ctx: JobContext):
    session = AgentSession(
        stt=openai.STT(
            model="gpt-transcribe",
            language="en",
            keywords=["Bengaluru", "Bangalore", "Chennai", "Hyderabad", "Coimbatore", "PNR"],
        ),
        tts=openai.TTS(
            model="gpt-4o-mini-tts",
            voice="alloy",
            instructions="Speak clearly and warmly, at a calm pace, like a helpful call centre agent.",
        ),
        turn_handling={
            "turn_detection": "vad",  # a pause means the caller has finished
            "endpointing": {"min_delay": 0.8},
            # The caller can't talk over the agent, so they always hear the details before saying yes.
            "interruption": {"enabled": False},
            "preemptive_generation": {"enabled": False},
        },
    )
    await session.start(agent=VoiceAgent(), room=ctx.room)


if __name__ == "__main__":
    cli.run_app(server)
