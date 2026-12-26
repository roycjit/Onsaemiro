# SPDX-License-Identifier: Apache-2.0
import base64

from companion.adapters.ollama import OllamaModel


class _Response:
    def raise_for_status(self):
        return None

    def json(self):
        return {"message": {"content": '{"items": [], "language": "en", "summary": "A page."}'}}


def test_ollama_file_image_sends_images_to_multimodal_models(monkeypatch):
    import companion.adapters.ollama as ollama_mod

    calls = []

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def post(self, url, json=None, timeout=None, **kwargs):
            calls.append((url, json))
            return _Response()

    monkeypatch.setattr(ollama_mod.httpx, "Client", FakeClient)

    def reject(*args, **kwargs):
        raise AssertionError("adapter must reuse its httpx.Client, not call httpx.post")

    monkeypatch.setattr(ollama_mod.httpx, "post", reject)
    model = OllamaModel("http://127.0.0.1:11434", "qwen3.5:9b", 16000)
    out = model.file_image("system prompt", "user prompt", b"\xff\xd8jpeg-bytes", "photo.jpg", {"type": "object"})
    assert out["summary"] == "A page."
    url, body = calls[0]
    assert url == "http://127.0.0.1:11434/api/chat"
    assert body["messages"][0] == {"role": "system", "content": "system prompt"}
    user = body["messages"][1]
    assert user["content"] == "user prompt"
    assert len(user["images"]) == 1
    assert base64.b64decode(user["images"][0])
    assert body["format"] == {"type": "object"}
