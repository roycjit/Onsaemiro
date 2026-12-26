# SPDX-License-Identifier: Apache-2.0
"""Local UI settings for the optional cloud model (LiteLLM proxy or direct API).

Stored next to the Library in cloud-settings.json (local only, chmod 600).
Existing onsaemiro.yaml cloud_api_url/cloud_api_key/cloud_model values act as
defaults when no UI settings file exists yet.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlparse

FILE = "cloud-settings.json"
MASK = "••••••••"
FEATURES = ("ask", "review_compare", "graph_analysis")
PROVIDERS = {
    "litellm": {"label": "LiteLLM proxy", "default_url": "http://127.0.0.1:4000/v1"},
    "deepseek": {"label": "DeepSeek API (direct)", "default_url": "https://api.deepseek.com/v1"},
    "openai_compatible": {"label": "Other OpenAI-compatible API", "default_url": ""},
}


class CloudSettingsError(ValueError):
    pass


def _path(library_dir) -> Path:
    return Path(library_dir) / FILE


def _valid_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _normalise_features(raw) -> dict:
    source = raw if isinstance(raw, dict) else {}
    return {name: bool(source.get(name, True)) for name in FEATURES}


def load(library_dir) -> dict | None:
    path = _path(library_dir)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    provider = str(data.get("provider") or "openai_compatible")
    if provider not in PROVIDERS:
        provider = "openai_compatible"
    api_url = str(data.get("api_url") or "").strip()
    model = str(data.get("model") or "").strip()
    return {
        "provider": provider,
        "api_url": api_url,
        "api_key": str(data.get("api_key") or ""),
        "model": model,
        "enabled": bool(data.get("enabled", bool(api_url and model))),
        "features": _normalise_features(data.get("features")),
    }


def effective(config, library_dir) -> dict:
    stored = load(library_dir)
    if stored is not None:
        return stored
    api_url = str(getattr(config, "cloud_api_url", "") or "").strip()
    model = str(getattr(config, "cloud_model", "") or "").strip()
    return {
        "provider": "openai_compatible",
        "api_url": api_url,
        "api_key": str(getattr(config, "cloud_api_key", "") or ""),
        "model": model,
        "enabled": bool(api_url and model),
        "features": {name: True for name in FEATURES},
    }


def feature_enabled(library_dir, feature: str) -> bool:
    if feature not in FEATURES:
        return True
    stored = load(library_dir)
    if stored is None:
        return True
    return bool(stored["features"].get(feature, True))


def public_view(config, library_dir) -> dict:
    current = effective(config, library_dir)
    return {
        "provider": current["provider"],
        "api_url": current["api_url"],
        "model": current["model"],
        "api_key_set": bool(current["api_key"]),
        "enabled": current["enabled"],
        "features": current["features"],
        "providers": [{"id": key, "label": value["label"], "default_url": value["default_url"]} for key, value in PROVIDERS.items()],
        "settings_file": FILE,
    }


def _candidate(body: dict | None, config, library_dir) -> dict:
    current = effective(config, library_dir)
    data = body if isinstance(body, dict) else {}
    provider = str(data.get("provider", current["provider"]))
    if provider not in PROVIDERS:
        raise CloudSettingsError("provider must be litellm, deepseek or openai_compatible")
    api_url = str(data.get("api_url", current["api_url"]) or "").strip()
    if not api_url and provider in PROVIDERS:
        api_url = PROVIDERS[provider]["default_url"]
    model = str(data.get("model", current["model"]) or "").strip()
    if data.get("clear_key"):
        api_key = ""
    elif str(data.get("api_key") or "").strip() not in ("", MASK):
        api_key = str(data.get("api_key")).strip()
    else:
        api_key = current["api_key"]
    enabled = bool(data.get("enabled", current["enabled"]))
    features = _normalise_features(data.get("features", current["features"]))
    return {
        "provider": provider,
        "api_url": api_url,
        "api_key": api_key,
        "model": model,
        "enabled": enabled,
        "features": features,
    }


def _validate(candidate: dict) -> None:
    if candidate["enabled"]:
        if not candidate["api_url"] or not _valid_url(candidate["api_url"]):
            raise CloudSettingsError("Enter a valid http:// or https:// API base URL (for LiteLLM usually http://127.0.0.1:4000/v1).")
        if not candidate["model"]:
            raise CloudSettingsError("Enter the model name (for example deepseek-chat).")


def save(config, library_dir, body: dict) -> dict:
    candidate = _candidate(body, config, library_dir)
    _validate(candidate)
    path = _path(library_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(candidate, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    tmp.replace(path)
    build_cloud_llm(config, library_dir)
    return public_view(config, library_dir)


def build_cloud_llm(config, library_dir) -> object | None:
    """Apply effective cloud settings to config and return an adapter or None."""
    current = effective(config, library_dir)
    config.cloud_api_url = current["api_url"]
    config.cloud_api_key = current["api_key"]
    config.cloud_model = current["model"]
    if not current["enabled"] or not config.cloud_api_url or not config.cloud_model:
        return None
    from .adapters.openai_compat import OpenAICompatModel

    headers = {"Authorization": f"Bearer {config.cloud_api_key}"} if config.cloud_api_key else None
    return OpenAICompatModel(config.cloud_api_url, config.cloud_model, config.num_ctx,
                             headers=headers, timeout=180)


def build_candidate_llm(config, library_dir, body: dict | None = None):
    """Build a temporary adapter from the form values for Test connection."""
    candidate = _candidate(body, config, library_dir)
    if not candidate["api_url"] or not _valid_url(candidate["api_url"]):
        raise CloudSettingsError("Enter a valid http:// or https:// API base URL (for LiteLLM usually http://127.0.0.1:4000/v1).")
    if not candidate["model"]:
        raise CloudSettingsError("Enter the model name (for example deepseek-chat).")
    from .adapters.openai_compat import OpenAICompatModel

    headers = {"Authorization": f"Bearer {candidate['api_key']}"} if candidate["api_key"] else None
    return OpenAICompatModel(candidate["api_url"], candidate["model"], config.num_ctx,
                             headers=headers, timeout=30)
