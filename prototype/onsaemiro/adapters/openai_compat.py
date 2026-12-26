# SPDX-License-Identifier: Apache-2.0
"""The real language model on an OpenAI-compatible server: vLLM, a llama.cpp
server or LM Studio on the home network. Nothing leaves the LAN.

The context length is a server setting (vLLM's --max-model-len, llama.cpp's
-c, LM Studio's context slider), not a per-request one, so `num_ctx` is
accepted for symmetry with the Ollama adapter but never sent.
"""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePath

import httpx

from . import LanguageModel, ModelError, Turn


# Repeated after every question: with English turns earlier in a conversation,
# the model otherwise answers a German question in English.
QUESTION_SUFFIX = "\n\n(Answer in the language of this question.)"

# An older server build may not know the json_schema response format. Then one
# retry goes out with the plainer json_object format; the prompts ask for JSON
# either way, so the model still has to write it.
_JSON_OBJECT = {"type": "json_object"}

IMAGE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".heic": "image/heic",
    ".heif": "image/heif",
}


def prepare_image(image: bytes, filename: str, max_edge: int = 1024) -> tuple[bytes, str]:
    """Shrink a phone photo and turn it into a JPEG for the vision model.

    Phones send 12 MP photos; the model does not need that many pixels. macOS
    `sips` handles every format phones produce, including HEIC. If it is not
    available or the file cannot be read, the original bytes go through.
    """
    suffix = PurePath(filename or "").suffix.lower() or ".jpg"
    sips = shutil.which("sips")
    if sips:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / f"input{suffix}"
            out = Path(tmp) / "photo.jpg"
            try:
                src.write_bytes(image)
                done = subprocess.run(
                    [sips, "-s", "format", "jpeg", "-Z", str(max_edge), str(src), "--out", str(out)],
                    capture_output=True,
                    timeout=30,
                )
                if done.returncode == 0 and out.is_file() and out.stat().st_size > 0:
                    return out.read_bytes(), "image/jpeg"
            except (OSError, subprocess.SubprocessError):
                pass
    return image, IMAGE_TYPES.get(suffix, "image/jpeg")


class OpenAICompatModel(LanguageModel):
    def __init__(self, url: str, model: str, num_ctx: int = 0, temperature: float = 0.1,
                 timeout: float = 600, headers: dict[str, str] | None = None,
                 file_temperature: float | None = None):
        # url is the base the server documents, e.g. http://192.168.1.50:8000/v1
        self.url = url.rstrip("/")
        self.model = model
        self.num_ctx = num_ctx
        self.temperature = temperature
        self.file_temperature = temperature if file_temperature is None else file_temperature
        self.timeout = timeout
        self.headers = dict(headers) if headers else {}
        self._http: httpx.Client | None = None

    @property
    def client(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(timeout=self.timeout)
        return self._http

    def _chat(self, messages: list[dict], schema: dict | None = None, max_tokens: int | None = None,
              temperature: float | None = None) -> str:
        body: dict = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature if temperature is None else temperature,
            "stream": False,
        }
        if max_tokens is not None:
            body["max_tokens"] = max_tokens
        if schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "response", "schema": schema}}
        try:
            r = self.client.post(f"{self.url}/chat/completions", json=body, timeout=self.timeout,
                                 headers=self.headers or None)
            if schema is not None and r.status_code in (400, 404, 422):
                body["response_format"] = _JSON_OBJECT
                r = self.client.post(f"{self.url}/chat/completions", json=body, timeout=self.timeout,
                                     headers=self.headers or None)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"]
        except httpx.HTTPStatusError as e:
            raise ModelError(f"the model server rejected the call ({e.response.status_code}): {e.response.text[:200]}") from e
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
            raise ModelError(f"the model server call failed: {e}") from e

    @staticmethod
    def _json(content: str) -> dict:
        try:
            value = json.loads(content)
        except ValueError as e:
            raise ModelError(f"the model did not return JSON: {content[:200]!r}") from e
        if not isinstance(value, dict):
            raise ModelError("the model did not return a JSON object")
        return value

    @staticmethod
    def _messages(prefix: str, history: list[Turn]) -> list[dict]:
        messages = [{"role": "system", "content": prefix}]
        for turn in history:
            messages.append({"role": "user", "content": turn.question + QUESTION_SUFFIX})
            messages.append({"role": "assistant", "content": turn.answer})
        return messages

    def file(self, system, user, schema):
        content = self._chat(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            schema=schema,
            temperature=self.file_temperature,
        )
        return self._json(content)

    def file_image(self, system, user, image, filename, schema):
        return self.file_images(system, user, [(image, filename)], schema)

    def file_images(self, system, user, images, schema):
        parts: list[dict] = [{"type": "text", "text": user}]
        for image, filename in images:
            data, mime = prepare_image(image, filename)
            url = f"data:{mime};base64,{base64.b64encode(data).decode()}"
            parts.append({"type": "image_url", "image_url": {"url": url}})
        content = self._chat(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": parts},
            ],
            schema=schema,
            temperature=self.file_temperature,
        )
        return self._json(content)

    def preload(self, prefix):
        # The same leading messages as an Ask, so the server's prompt cache can
        # reuse them for the first question. Qwen's chat template needs at least
        # one user turn, so a tiny one follows the prefix.
        self._chat(self._messages(prefix, []) + [{"role": "user", "content": "Ready."}], max_tokens=1)

    def answer(self, prefix, history, question, schema):
        messages = self._messages(prefix, history) + [{"role": "user", "content": question + QUESTION_SUFFIX}]
        return self._json(self._chat(messages, schema=schema))

    def is_up(self):
        try:
            r = self.client.get(f"{self.url}/models", timeout=3, headers=self.headers or None)
            r.raise_for_status()
            return True
        except (httpx.HTTPError, ValueError):
            return False

    def is_loaded(self):
        # No Ollama-style /api/ps here: the best signal an OpenAI-compatible
        # server gives is its model list. A served model counts as loaded.
        try:
            r = self.client.get(f"{self.url}/models", timeout=3, headers=self.headers or None)
            r.raise_for_status()
            return any(m.get("id") == self.model for m in r.json().get("data", []))
        except (httpx.HTTPError, ValueError):
            return False