# SPDX-License-Identifier: Apache-2.0
"""The phone chooses a British TTS voice through /api/tts and per-request /api/speak."""

VOICES = [
    {"id": "bm_george", "name": "George", "gender": "male"},
    {"id": "bm_lewis", "name": "Lewis", "gender": "male"},
    {"id": "bf_emma", "name": "Emma", "gender": "female"},
]


def config_voices(h, voices=VOICES, default="bm_george"):
    h.tts.voice_options = list(voices)
    h.tts.default_voice = default


def test_api_lists_the_available_tts_voices(h):
    config_voices(h)
    r = h.client.get("/api/tts")
    assert r.status_code == 200
    assert r.json() == {"voices": VOICES, "default": "bm_george"}
    assert h.anon.get("/api/tts").status_code == 401  # same token guard as other APIs


def test_api_tts_is_empty_when_the_tts_has_no_voice_choices(h):
    r = h.client.get("/api/tts")
    assert r.status_code == 200
    assert r.json() == {"voices": [], "default": ""}


def test_speak_uses_the_requested_voice(h):
    config_voices(h)
    r = h.client.post("/api/speak", json={"text": "Hello.", "language": "en", "voice": "bf_emma"})
    assert r.status_code == 200
    assert h.tts.calls == [("Hello.", "en", "bf_emma")]


def test_speak_without_a_voice_uses_the_default(h):
    config_voices(h)
    r = h.client.post("/api/speak", json={"text": "Hello.", "language": "en"})
    assert r.status_code == 200
    assert h.tts.calls == [("Hello.", "en")]


def test_speak_rejects_an_unknown_voice(h):
    config_voices(h)
    r = h.client.post("/api/speak", json={"text": "Hello.", "language": "en", "voice": "xx_nope"})
    assert r.status_code == 422
    assert "voice" in r.json()["error"]
    assert h.tts.calls == []


def test_speak_ignores_a_voice_when_the_tts_has_no_voice_choices(h):
    r = h.client.post("/api/speak", json={"text": "Hello.", "language": "en", "voice": "bf_emma"})
    assert r.status_code == 200
    assert h.tts.calls == [("Hello.", "en")]
