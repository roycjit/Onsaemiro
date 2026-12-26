# SPDX-License-Identifier: Apache-2.0
"""Unit tests for the OpenAI-compatible adapter: what it sends and what it
accepts back, against a stubbed HTTP layer. No server needed."""

from __future__ import annotations

import base64
import json

import httpx
import pytest

from companion.adapters import ModelError, Turn
from companion.adapters.openai_compat import OpenAICompatModel


URL = "http://192.168.1.50:8000/v1"
SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}


def _reply(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


@pytest.fixture
def stub(monkeypatch):
    """Records every request; each call replies with the next queued (status, body)."""
    import companion.adapters.openai_compat as mod

    recorded: list = []
    replies: list = []

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def post(self, url, json=None, timeout=None, **kwargs):
            recorded.append(("post", url, json))
            status, body = replies.pop(0)
            return httpx.Response(status, json=body, request=httpx.Request("POST", url))

        def get(self, url, timeout=None, **kwargs):
            recorded.append(("get", url, None))
            status, body = replies.pop(0)
            return httpx.Response(status, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(mod.httpx, "Client", FakeClient)

    def reject(*args, **kwargs):
        raise AssertionError("adapter must reuse its httpx.Client, not call httpx.post/get")

    monkeypatch.setattr(mod.httpx, "post", reject)
    monkeypatch.setattr(mod.httpx, "get", reject)
    return recorded, replies


def test_file_sends_the_schema_and_parses_the_answer(stub):
    recorded, replies = stub
    replies.append((200, _reply(json.dumps({"answer": "ok"}))))
    out = OpenAICompatModel(URL, "test-model", 16000).file("system", "user", SCHEMA)
    assert out == {"answer": "ok"}
    kind, url, body = recorded[0]
    assert (kind, url) == ("post", f"{URL}/chat/completions")
    assert body["model"] == "test-model"
    assert body["messages"] == [{"role": "system", "content": "system"}, {"role": "user", "content": "user"}]
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA
    assert "num_ctx" not in body  # the context length is a server setting, not sent


def test_answer_repeats_the_language_suffix_on_every_question(stub):
    recorded, replies = stub
    replies.append((200, _reply(json.dumps({"answer": "ok"}))))
    OpenAICompatModel(URL, "test-model", 0).answer("prefix", [Turn("q1", "a1")], "frage", SCHEMA)
    messages = recorded[0][2]["messages"]
    assert messages[0] == {"role": "system", "content": "prefix"}
    assert messages[1]["content"] == "q1\n\n(Answer in the language of this question.)"
    assert messages[2]["content"] == "a1"
    assert messages[3]["content"] == "frage\n\n(Answer in the language of this question.)"


def test_preload_sends_one_token_with_a_minimal_user_turn(stub):
    recorded, replies = stub
    replies.append((200, _reply("")))
    OpenAICompatModel(URL, "test-model", 0).preload("prefix")
    body = recorded[0][2]
    assert body["max_tokens"] == 1
    assert "response_format" not in body
    assert body["messages"][0] == {"role": "system", "content": "prefix"}
    assert body["messages"][1]["role"] == "user"
    assert body["messages"][1]["content"].strip()


def test_file_image_sends_a_downscaled_jpeg_data_url_and_schema(stub, monkeypatch):
    import companion.adapters.openai_compat as mod

    monkeypatch.setattr(mod, "prepare_image", lambda image, filename, max_edge=1024: (b"\xff\xd8jpeg", "image/jpeg"))
    recorded, replies = stub
    replies.append((200, _reply(json.dumps({"summary": "A cat.", "language": "en", "items": []}))))
    out = OpenAICompatModel(URL, "test-model", 16000).file_image("system", "user", b"raw-image", "raw.heic", SCHEMA)
    assert out == {"summary": "A cat.", "language": "en", "items": []}
    body = recorded[0][2]
    assert body["messages"][0] == {"role": "system", "content": "system"}
    parts = body["messages"][1]["content"]
    assert parts[0] == {"type": "text", "text": "user"}
    assert parts[1]["type"] == "image_url"
    assert parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert base64.b64decode(parts[1]["image_url"]["url"].split(",", 1)[1]) == b"\xff\xd8jpeg"
    assert body["response_format"]["type"] == "json_schema"


def _png(width=40, height=20):
    import struct
    import zlib

    raw = b"".join(b"\x00" + b"\x80\x40\x20" * width for _ in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def test_prepare_image_downscales_and_converts_to_jpeg():
    import io
    import shutil

    import av
    import pytest

    from companion.adapters.openai_compat import prepare_image

    if not shutil.which("sips"):
        pytest.skip("sips is only on macOS")
    data, mime = prepare_image(_png(40, 20), "raw.png", max_edge=10)
    assert mime == "image/jpeg"
    assert data[:2] == b"\xff\xd8"
    with av.open(io.BytesIO(data)) as container:
        stream = container.streams.video[0]
        assert max(stream.width, stream.height) <= 10


def test_retries_with_json_object_when_the_server_rejects_the_schema(stub):
    recorded, replies = stub
    replies.append((400, {"error": "unknown response_format"}))
    replies.append((200, _reply(json.dumps({"answer": "ok"}))))
    out = OpenAICompatModel(URL, "test-model", 0).file("system", "user", SCHEMA)
    assert out == {"answer": "ok"}
    assert [r[0] for r in recorded] == ["post", "post"]
    assert recorded[1][2]["response_format"] == {"type": "json_object"}


def test_a_rejected_call_names_the_server_error(stub):
    recorded, replies = stub
    replies.append((404, {"error": "model not found"}))
    replies.append((404, {"error": "model not found"}))
    with pytest.raises(ModelError, match="model not found"):
        OpenAICompatModel(URL, "test-model", 0).file("system", "user", SCHEMA)


def test_content_that_is_not_json_raises_a_model_error(stub):
    recorded, replies = stub
    replies.append((200, _reply("I cannot help with that.")))
    with pytest.raises(ModelError, match="did not return JSON"):
        OpenAICompatModel(URL, "test-model", 0).file("system", "user", SCHEMA)


def test_is_loaded_reads_the_model_list(stub):
    recorded, replies = stub
    replies.append((200, {"data": [{"id": "other"}, {"id": "test-model"}]}))
    assert OpenAICompatModel(URL, "test-model", 0).is_loaded()
    assert recorded[-1] == ("get", f"{URL}/models", None)
    replies.append((200, {"data": [{"id": "other"}]}))
    assert not OpenAICompatModel(URL, "test-model", 0).is_loaded()
    replies.append((500, {"error": "boom"}))
    assert not OpenAICompatModel(URL, "test-model", 0).is_loaded()


def test_a_trailing_slash_in_the_url_is_tolerated(stub):
    recorded, replies = stub
    replies.append((200, _reply(json.dumps({"answer": "ok"}))))
    OpenAICompatModel(URL + "/", "test-model", 0).file("system", "user", SCHEMA)
    assert recorded[0][1] == f"{URL}/chat/completions"

def test_custom_headers_are_forwarded(monkeypatch):
    import companion.adapters.openai_compat as mod

    seen = {}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def post(self, url, json=None, timeout=None, headers=None, **kwargs):
            seen["headers"] = headers
            return httpx.Response(200, json=_reply('{"answer": "ok"}'), request=httpx.Request("POST", url))

    monkeypatch.setattr(mod.httpx, "Client", FakeClient)
    OpenAICompatModel(URL, "test-model", 0, headers={"Authorization": "Bearer k"}).file("s", "u", SCHEMA)
    assert seen["headers"] == {"Authorization": "Bearer k"}


def test_is_up_checks_that_the_server_answers(stub):
    recorded, replies = stub
    replies.append((200, {"data": []}))
    assert OpenAICompatModel(URL, "test-model", 0).is_up()
    replies.append((500, {"error": "boom"}))
    assert not OpenAICompatModel(URL, "test-model", 0).is_up()


def test_file_can_use_a_deterministic_temperature_while_answers_keep_the_default(stub):
    recorded, replies = stub
    model = OpenAICompatModel(URL, "test-model", 0, temperature=0.1, file_temperature=0.0)
    replies.append((200, _reply(json.dumps({"answer": "ok"}))))
    model.file("system", "user", SCHEMA)
    replies.append((200, _reply(json.dumps({"answer": "ok"}))))
    model.answer("prefix", [], "frage", SCHEMA)
    assert recorded[0][2]["temperature"] == 0.0
    assert recorded[1][2]["temperature"] == 0.1
