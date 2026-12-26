# SPDX-License-Identifier: Apache-2.0
"""The real language model: Qwen in Ollama on this laptop."""

from __future__ import annotations

import base64
import json

import httpx

from . import LanguageModel, ModelError, Turn


# Repeated after every question: with English turns earlier in a conversation,
# the model otherwise answers a German question in English.
QUESTION_SUFFIX = "\n\n(Answer in the language of this question.)"


class OllamaModel(LanguageModel):
    def __init__(self, url: str, model: str, num_ctx: int, temperature: float = 0.1, timeout: float = 600,
                 file_temperature: float | None = None):
        self.url = url.rstrip("/")
        self.model = model
        self.num_ctx = num_ctx
        self.temperature = temperature
        self.file_temperature = temperature if file_temperature is None else file_temperature
        self.timeout = timeout
        self._http: httpx.Client | None = None

    @property
    def client(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(timeout=self.timeout)
        return self._http

    def _chat(self, messages: list[dict], fmt: dict | None = None, num_predict: int | None = None,
              temperature: float | None = None) -> str:
        options = {"temperature": self.temperature if temperature is None else temperature, "num_ctx": self.num_ctx}
        if num_predict is not None:
            options["num_predict"] = num_predict
        body = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "keep_alive": -1,
            "options": options,
        }
        if fmt is not None:
            body["format"] = fmt
        try:
            r = self.client.post(f"{self.url}/api/chat", json=body, timeout=self.timeout)
            r.raise_for_status()
            return r.json()["message"]["content"]
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise ModelError(f"Ollama call failed: {e}") from e

    @staticmethod
    def _json(content: str) -> dict:
        try:
            value = json.loads(content)
        except ValueError as e:
            raise ModelError(f"the model did not return JSON: {content[:200]!r}") from e
        if not isinstance(value, dict):
            raise ModelError("the model did not return a JSON object")
        return value

    def file(self, system, user, schema):
        content = self._chat(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            fmt=schema,
            temperature=self.file_temperature,
        )
        return self._json(content)

    def file_image(self, system, user, image, filename, schema):
        return self.file_images(system, user, [(image, filename)], schema)

    def file_images(self, system, user, images, schema):
        from .openai_compat import prepare_image

        encoded = []
        for image, filename in images:
            data, _mime = prepare_image(image, filename)
            encoded.append(base64.b64encode(data).decode("ascii"))
        messages = [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": user,
                "images": encoded,
            },
        ]
        content = self._chat(messages, fmt=schema, temperature=self.file_temperature)
        return self._json(content)

    @staticmethod
    def _messages(prefix: str, history: list[Turn]) -> list[dict]:
        messages = [{"role": "system", "content": prefix}]
        for turn in history:
            messages.append({"role": "user", "content": turn.question + QUESTION_SUFFIX})
            messages.append({"role": "assistant", "content": turn.answer})
        return messages

    def preload(self, prefix):
        # The same leading messages as an Ask, so Ollama keeps what it read and
        # reuses it for the first question.
        self._chat(self._messages(prefix, []), num_predict=1)

    def answer(self, prefix, history, question, schema):
        messages = self._messages(prefix, history) + [{"role": "user", "content": question + QUESTION_SUFFIX}]
        return self._json(self._chat(messages, fmt=schema))

    def is_up(self):
        try:
            r = self.client.get(f"{self.url}/api/tags", timeout=3)
            r.raise_for_status()
            return True
        except (httpx.HTTPError, ValueError):
            return False

    def is_loaded(self):
        try:
            r = self.client.get(f"{self.url}/api/ps", timeout=3)
            r.raise_for_status()
            return any(m.get("name") == self.model or m.get("model") == self.model for m in r.json().get("models", []))
        except (httpx.HTTPError, ValueError):
            return False
