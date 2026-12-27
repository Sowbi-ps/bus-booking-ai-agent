"""Ears and mouth for the chat page.

Ears:  a recording is sent to OpenAI, which returns the words.
Mouth: the customer's own browser reads the reply aloud. It is free and exact, and it doesn't
       need OpenAI's text-to-speech models, which shut down on 6 January 2027.
"""

import json
import re
import uuid

from openai import OpenAI

TRANSCRIBE_MODEL = "gpt-transcribe"
KEYWORDS = ["Bengaluru", "Bangalore", "Chennai", "Hyderabad", "Coimbatore", "PNR"]

# The page records 16,000 samples a second, 2 bytes each, so this is about 30 seconds.
MAX_RECORDING_BYTES = 30 * 16_000 * 2 + 1_000


def transcribe(recording: bytes) -> str:
    """Turn a WAV recording into words."""
    result = OpenAI().audio.transcriptions.create(
        model=TRANSCRIBE_MODEL,
        file=("message.wav", recording, "audio/wav"),
        languages=["en"],
        keywords=KEYWORDS,
    )
    return result.text.strip()


def speakable(text: str) -> str:
    """Remove formatting that sounds odd when read aloud."""
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)       # links: keep only the words
    text = re.sub(r"^\s*(?:[-*+]|#+)\s+", "", text, flags=re.M)  # bullets and headings
    text = re.sub(r"[*_`|]+", " ", text)
    text = re.sub(r"₹\s*([\d,]+(?:\.\d+)?)", r"\1 rupees", text)
    text = re.sub(r"\bBX[A-Z0-9]{6}\b", lambda pnr: ", ".join(pnr[0]), text)  # spell out a PNR
    return re.sub(r"[ \t]+", " ", text).strip()


def read_aloud_html(text: str) -> str:
    """A small script that makes the browser speak the text."""
    # json.dumps makes the text safe inside a script. Escaping < stops it from closing the script.
    words = json.dumps(speakable(text)).replace("<", "\\u003c")
    # The new id makes the browser run the script again when the same words are repeated.
    return f"""<div id="speech-{uuid.uuid4().hex}"></div><script>
    if ("speechSynthesis" in window) {{
        speechSynthesis.cancel();
        const speech = new SpeechSynthesisUtterance({words});
        speech.lang = "en-IN";
        speechSynthesis.speak(speech);
    }}
    </script>"""
