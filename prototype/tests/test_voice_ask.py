# SPDX-License-Identifier: Apache-2.0
"""Ticket 07: spoken Asks, and speech in the answer's language."""

import base64

from onsaemiro.adapters import ModelError, Transcript


def spoken(h, audio=b"webm-question", channel="laptop", conversation="conv-1"):
    return h.client.post(
        "/api/ask",
        data={"space_id": "kitchen-renovation", "conversation_id": conversation, "channel": channel, "mode": "spoken"},
        files={"audio": ("question.webm", audio, "audio/webm")},
    )


def test_an_audio_question_goes_through_transcription(h):
    h.stt.results = [Transcript("What colour are the tiles?", "en")]
    r = spoken(h)
    assert r.status_code == 200
    assert h.stt.calls == [(b"webm-question", "question.webm")]
    assert h.llm.answer_calls[0].question == "What colour are the tiles?"
    assert r.json()["question"] == "What colour are the tiles?"


def test_speech_comes_back_in_the_answers_language_first_sentence_first(h):
    h.stt.results = [Transcript("Welche Farbe haben die Fliesen?", "de")]
    h.llm.answer_results = [{"answer": "Sie sind weiß. Das hast du am Montag entschieden.", "language": "de",
                             "memory_ids": []}]
    speech = spoken(h).json()["speech"]
    assert speech["language"] == "de"
    assert speech["sentences"] == ["Sie sind weiß.", "Das hast du am Montag entschieden."]
    assert base64.b64decode(speech["first_audio"]) == "RIFF-fake-de:Sie sind weiß.".encode()
    assert h.tts.calls == [("Sie sind weiß.", "de")]  # only the first sentence before answering


def test_the_rest_of_the_answer_is_spoken_on_request(h):
    r = h.client.post("/api/speak", json={"text": "Das hast du am Montag entschieden.", "language": "de"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/wav"
    assert r.content == "RIFF-fake-de:Das hast du am Montag entschieden.".encode()


def test_speak_refuses_empty_text(h):
    assert h.client.post("/api/speak", json={"text": " ", "language": "en"}).status_code == 422


def test_spoken_asks_are_logged_with_mode_and_channel(h):
    spoken(h)
    [event] = h.events("ask")
    assert (event["mode"], event["channel"]) == ("spoken", "laptop")


def test_talk_and_type_share_one_conversation(h):
    h.stt.results = [Transcript("What colour are the tiles?", "en")]
    h.llm.answer_results = [{"answer": "White.", "language": "en", "memory_ids": []}]
    spoken(h, conversation="mixed")
    h.client.post("/api/ask", data={"space_id": "kitchen-renovation", "conversation_id": "mixed",
                                    "channel": "laptop", "mode": "typed", "question": "And the grout?"})
    history = h.llm.answer_calls[1].history
    assert [(t.question, t.answer) for t in history] == [("What colour are the tiles?", "White.")]


def test_phone_asks_get_text_only(h):
    body = spoken(h, channel="phone").json()
    assert body["speech"] is None
    assert h.tts.calls == []
    [event] = h.events("ask")
    assert (event["mode"], event["channel"]) == ("spoken", "phone")


def test_a_spoken_ask_without_audio_is_refused(h):
    r = h.client.post("/api/ask", data={"space_id": "kitchen-renovation", "conversation_id": "c",
                                        "channel": "laptop", "mode": "spoken"})
    assert r.status_code == 422


def test_a_transcription_failure_is_reported_and_not_logged(h):
    h.stt.results = [ModelError("no speech")]
    r = spoken(h)
    assert r.status_code == 502
    assert "transcribe" in r.json()["error"]
    assert h.events("ask") == []


def test_ask_page_has_talk_mode_with_silence_detection(h):
    text = h.anon.get("/ask").text
    assert "getUserMedia" in text
    assert "/api/speak" in text
    assert "SILENCE_MS" in text


def test_plain_text_for_speech_removes_markdown_marks_and_urls():
    from onsaemiro.ask import plain_text_for_speech

    text = "**Shut up** and _listen_.\n- Read [the guide](https://example.com).\n1. See `Labels`."
    assert plain_text_for_speech(text) == "Shut up and listen. Read the guide. 1. See Labels."


def test_speak_strips_markdown_before_synthesizing(h):
    r = h.client.post("/api/speak", json={
        "text": "**Hello** _there_. See [notes](https://example.com):\n- Ask what's the matter.",
        "language": "en",
    })
    assert r.status_code == 200
    assert h.tts.calls == [("Hello there. See notes: Ask what's the matter.", "en")]


def test_first_speech_strips_markdown(h):
    h.stt.results = [Transcript("Welche Farbe haben die Fliesen?", "de")]
    h.llm.answer_results = [{"answer": "**Sie sind weiß.** Das hast du am Montag entschieden.", "language": "de",
                             "memory_ids": []}]
    speech = spoken(h).json()["speech"]
    assert speech["sentences"] == ["Sie sind weiß.", "Das hast du am Montag entschieden."]
    assert h.tts.calls[0] == ("Sie sind weiß.", "de")
