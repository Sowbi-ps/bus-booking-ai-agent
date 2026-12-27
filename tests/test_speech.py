"""Code tests for speaking on the chat page. Free to run: they don't use OpenAI."""

from types import SimpleNamespace

import speech


def test_recording_becomes_words(monkeypatch):
    sent = {}

    def create(**details):
        sent.update(details)
        return SimpleNamespace(text=" Buses to Chennai \n")

    pretend = SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=create)))
    monkeypatch.setattr(speech, "OpenAI", lambda: pretend)
    assert speech.transcribe(b"sound") == "Buses to Chennai"
    assert sent["file"][1] == b"sound"


def test_formatting_is_not_read_aloud():
    assert speech.speakable("- **Night Rider**, ₹1,200") == "Night Rider , 1,200 rupees"
    assert speech.speakable("PNR BXAFJ6S2") == "PNR B, X, A, F, J, 6, S, 2"


def test_reply_cannot_break_out_of_the_script():
    page = speech.read_aloud_html('</script><script>alert("hi")</script>')
    assert page.count("<script>") == page.count("</script>") == 1


def test_same_reply_can_be_spoken_twice():
    assert speech.read_aloud_html("Hello") != speech.read_aloud_html("Hello")
