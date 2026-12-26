# SPDX-License-Identifier: Apache-2.0
"""Small local preferences stored in Library/settings.json."""

from __future__ import annotations

import json
import re
from pathlib import Path

SETTINGS_FILE = "settings.json"
COMMON_LANGUAGES = [
    "en", "de", "fr", "es", "it", "pt", "nl", "pl", "ru", "uk", "tr", "ar",
    "hi", "zh", "ja", "ko", "sv", "no", "da", "fi", "cs", "el", "he", "id", "vi", "th",
]


class PreferenceError(ValueError):
    pass


def _path(library_dir) -> Path:
    return Path(library_dir) / SETTINGS_FILE


def load_settings(library_dir) -> dict:
    path = _path(library_dir)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(library_dir, data: dict) -> None:
    path = _path(library_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def apply_saved(config, stt=None) -> None:
    settings = load_settings(config.library_dir)
    languages = settings.get("whisper_languages")
    if isinstance(languages, list):
        cleaned = [str(x).strip().lower() for x in languages if str(x).strip()]
        config.whisper_languages = cleaned
        if stt is not None and hasattr(stt, "languages"):
            stt.languages = list(cleaned)


def languages(config, library_dir) -> dict:
    return {"languages": list(config.whisper_languages), "common_languages": COMMON_LANGUAGES}


def set_languages(store, clock, config, stt, library_dir, raw) -> dict:
    if isinstance(raw, str):
        raw = [x.strip() for x in raw.split(",") if x.strip()]
    if not isinstance(raw, list):
        raise PreferenceError("languages must be a list of ISO codes (or [] for auto)")
    cleaned: list[str] = []
    for item in raw:
        lang = str(item).strip().lower()
        if not lang:
            continue
        if not re.fullmatch(r"[a-z]{2,3}", lang):
            raise PreferenceError(f"bad language code {item!r}")
        if lang not in cleaned:
            cleaned.append(lang)
    settings = load_settings(library_dir)
    settings["whisper_languages"] = cleaned
    save_settings(library_dir, settings)
    config.whisper_languages = list(cleaned)
    if stt is not None and hasattr(stt, "languages"):
        stt.languages = list(cleaned)
    store.append_event({"type": "languages_changed", "time": clock.now().isoformat(), "languages": cleaned})
    return languages(config, library_dir)
