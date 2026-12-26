# SPDX-License-Identifier: Apache-2.0
"""The one configuration file of the Base service."""

from __future__ import annotations

import datetime as dt
import ipaddress
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

log = logging.getLogger(__name__)


class ConfigError(ValueError):
    pass


@dataclass
class Config:
    library_dir: Path
    token: str
    # Addresses the service listens on: localhost and the laptop's home-network address.
    listen: list[str] = field(default_factory=lambda: ["127.0.0.1"])
    port: int = 8765
    ollama_url: str = "http://127.0.0.1:11434"
    # "ollama" uses ollama_url; "openai" uses api_url, an OpenAI-compatible
    # server on the home network (vLLM, llama.cpp server, LM Studio).
    llm_api: str = "ollama"
    api_url: str = ""
    model: str = "qwen3.5:9b"
    # Optional separate model for filing; empty means reuse `model`.
    filing_model: str = ""
    num_ctx: int = 16000
    whisper_model: str = "large-v3-turbo"
    # Languages the speech-to-text should choose from; empty means auto-detect anything.
    whisper_languages: list[str] = field(default_factory=lambda: ["en", "de"])
    piper_voice_en: str = ""
    piper_voice_de: str = ""
    # When both Kokoro paths are set, English spoken answers use Kokoro (a more
    # natural British voice) and other languages fall back to Piper.
    kokoro_model: str = ""
    kokoro_voices: str = ""
    kokoro_voice: str = "bm_george"
    validation_start: dt.date | None = None
    # A short pause after an Ask or preload before Processing files again.
    ask_idle_seconds: float = 30
    # Calendar days for the report; empty means the laptop's own time zone.
    timezone: str = ""
    # Gaps before retry 1, 2 and 3 of a failed Processing attempt.
    retry_gaps_minutes: list[float] = field(default_factory=lambda: [1, 5, 15])
    # Optional OpenAI-compatible cloud model, only used when a Space opts in.
    cloud_api_url: str = ""
    cloud_api_key: str = ""
    cloud_model: str = ""
    # Optional ICS calendar file for calendar-aware capture context.
    calendar_ics: str = ""
    # HTTPS for the phone app: the Base certificate and key from scripts/make_certs.py.
    tls_cert: str | None = None
    tls_key: str | None = None

    def __post_init__(self):
        self.library_dir = Path(self.library_dir).expanduser()
        token_text = str(self.token).strip() if self.token is not None else ""
        if not token_text:
            raise ConfigError("token must be set")
        if token_text.lower() in {"change-me", "changeme", "replace-me", "replace_me", "example", "token"}:
            raise ConfigError("token still has the example placeholder; generate one with secrets.token_urlsafe(24)")
        self.token = str(self.token)
        if self.validation_start is None or self.validation_start == "":
            self.validation_start = None
        elif isinstance(self.validation_start, str):
            self.validation_start = dt.date.fromisoformat(self.validation_start)
        if self.llm_api not in ("ollama", "openai"):
            raise ConfigError("llm_api must be 'ollama' or 'openai'")
        self.api_url = str(self.api_url or "").strip()
        if self.llm_api == "openai" and not self.api_url:
            raise ConfigError("api_url is required when llm_api is 'openai'")
        for address in self.listen:
            _check_listen_address(address)
        self.whisper_languages = [
            str(lang).strip().lower() for lang in (self.whisper_languages or []) if str(lang).strip()
        ]
        if bool(self.kokoro_model) != bool(self.kokoro_voices):
            raise ConfigError("set both kokoro_model and kokoro_voices, or neither")
        if bool(self.tls_cert) != bool(self.tls_key):
            raise ConfigError("set both tls_cert and tls_key, or neither")
        for attr in ("tls_cert", "tls_key"):
            value = getattr(self, attr)
            if value:
                setattr(self, attr, str(Path(str(value)).expanduser()))
        for path in (self.tls_cert, self.tls_key):
            if path and not Path(path).is_file():
                raise ConfigError(f"TLS file {path} is missing; make it with scripts/make_certs.py")

    @property
    def tls_enabled(self) -> bool:
        return bool(self.tls_cert and self.tls_key)

    @property
    def tz(self) -> dt.tzinfo:
        if self.timezone:
            return ZoneInfo(self.timezone)
        return dt.datetime.now().astimezone().tzinfo

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        config_path = Path(path)
        try:
            if os.name != "nt":
                mode = config_path.stat().st_mode & 0o777
                if mode & 0o077:
                    log.warning("config %s is readable by other users (mode %o); tightening to 600", config_path, mode)
                    os.chmod(config_path, 0o600)
        except OSError:
            pass
        data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        known = set(cls.__dataclass_fields__)
        unknown = set(data) - known
        if unknown:
            raise ConfigError(f"unknown settings in {path}: {', '.join(sorted(unknown))}")
        data["listen"] = [str(a) for a in data.get("listen", ["127.0.0.1"])]
        return cls(**data)


def _check_listen_address(address: str) -> None:
    if address == "auto":
        return
    try:
        ip = ipaddress.ip_address(address)
    except ValueError as e:
        raise ConfigError(f"listen address {address!r} is not an IP address") from e
    if ip.is_unspecified:
        raise ConfigError(f"listen address {address} listens everywhere; use localhost and the home-network address")
    if not (ip.is_loopback or ip.is_private) or ip.is_link_local:
        raise ConfigError(f"listen address {address} is not localhost or a home-network address")
