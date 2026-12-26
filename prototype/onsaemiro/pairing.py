# SPDX-License-Identifier: Apache-2.0
"""Device pairing and per-device tokens for the phone app.

A short one-time code shown by the Mac app (inside a QR's URL fragment) is
exchanged for a long-lived device token. Device tokens are stored hashed in
`Library/devices.json`; the configured main token keeps working for the Mac.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import secrets
import threading
from pathlib import Path

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 8
TTL_SECONDS = 300
MAX_ATTEMPTS = 10
FILE = "devices.json"


class PairingError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _public(device: dict) -> dict:
    return {
        "id": device.get("id"),
        "name": device.get("name"),
        "platform": device.get("platform", ""),
        "created": device.get("created"),
        "last_seen": device.get("last_seen"),
        "installed": bool(device.get("installed")),
        "last_ip": device.get("last_ip", ""),
    }


def device_name(user_agent: str = "", platform: str = "") -> str:
    s = f"{user_agent or ''} {platform or ''}"
    if "iPad" in s:
        return "iPad"
    if "iPhone" in s or "iPod" in s:
        return "iPhone"
    if "Android" in s:
        return "Android phone"
    if "Macintosh" in s or "Mac OS" in s:
        return "Mac"
    return "Phone"


class PairingManager:
    def __init__(self, library_dir, clock):
        self.library_dir = Path(library_dir)
        self.clock = clock
        self._lock = threading.RLock()
        self._pairing: dict | None = None

    # --- Device storage ---------------------------------------------------------------

    def _path(self) -> Path:
        return self.library_dir / FILE

    def _load(self) -> list[dict]:
        path = self._path()
        if not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if isinstance(data, dict):
            data = data.get("devices", [])
        return [d for d in data if isinstance(d, dict) and d.get("id") and d.get("token_hash")]

    def _save(self, devices: list[dict]) -> None:
        path = self._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps({"devices": devices}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(path)
        try:
            path.chmod(0o600)
        except OSError:
            pass

    def _find_token(self, devices: list[dict], token: str) -> dict | None:
        if not token:
            return None
        digest = _hash(token)
        for device in devices:
            if hmac.compare_digest(str(device.get("token_hash", "")), digest):
                return device
        return None

    def authenticate(self, token: str) -> dict | None:
        with self._lock:
            device = self._find_token(self._load(), token)
            return _public(device) if device else None

    def list_devices(self) -> list[dict]:
        with self._lock:
            return [_public(d) for d in self._load()]

    def revoke(self, device_id: str) -> bool:
        with self._lock:
            devices = self._load()
            kept = [d for d in devices if d.get("id") != device_id]
            if len(kept) == len(devices):
                return False
            self._save(kept)
            return True

    # --- Pairing codes ----------------------------------------------------------------

    def start_pairing(self, ttl: int = TTL_SECONDS) -> dict:
        with self._lock:
            code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
            now = self.clock.now()
            expires = now + dt.timedelta(seconds=ttl)
            self._pairing = {
                "code": code,
                "created_at": now,
                "expires_at": expires,
                "attempts": 0,
                "claimed_device_id": None,
            }
            return {
                "code": code,
                "expires_at": expires.isoformat(),
                "expires_in": ttl,
            }

    def cancel_pairing(self) -> None:
        with self._lock:
            self._pairing = None

    @staticmethod
    def _normalize(code: str) -> str:
        return "".join(ch for ch in str(code or "").upper() if ch.isalnum())

    def claim(self, code: str, user_agent: str = "", platform: str = "", ip: str = "",
              standalone: bool = False, name: str = "") -> dict:
        with self._lock:
            p = self._pairing
            now = self.clock.now()
            if not p or now >= p["expires_at"]:
                raise PairingError("pairing code is invalid or expired", 400)
            if p["attempts"] >= MAX_ATTEMPTS:
                self._pairing = None
                raise PairingError("too many attempts; show a new code on the Mac", 429)
            cleaned = self._normalize(code)
            if len(cleaned) != CODE_LENGTH or not hmac.compare_digest(cleaned, p["code"]):
                p["attempts"] += 1
                raise PairingError("pairing code is invalid or expired", 400)
            if p.get("claimed_device_id"):
                # The same *valid* code stays claimable until it expires: iOS gives
                # Safari and the Home Screen app separate storage, so the installed app
                # may need to claim once more and should get the same device token.
                device = next((d for d in self._load() if d.get("id") == p["claimed_device_id"]), None)
                token = p.get("claimed_token")
                if device and token:
                    return {"token": token, "device": _public(device)}
                raise PairingError("pairing code was already used", 400)
            token = "cpd_" + secrets.token_urlsafe(32)
            stamp = self.clock.now().isoformat()
            device = {
                "id": "dev-" + secrets.token_hex(5),
                "name": (name or "").strip()[:80] or device_name(user_agent, platform),
                "platform": (platform or "")[:80],
                "token_hash": _hash(token),
                "created": stamp,
                "last_seen": stamp,
                "installed": bool(standalone),
                "last_ip": str(ip or "")[:64],
            }
            devices = self._load()
            devices.append(device)
            self._save(devices)
            p["claimed_device_id"] = device["id"]
            p["claimed_at"] = stamp
            p["claimed_token"] = token
            return {"token": token, "device": _public(device)}

    def status(self) -> dict:
        with self._lock:
            p = self._pairing
            if not p:
                return {"state": "idle"}
            now = self.clock.now()
            remaining = max(0, int((p["expires_at"] - now).total_seconds()))
            device = None
            if p.get("claimed_device_id"):
                device = next((d for d in self._load() if d.get("id") == p["claimed_device_id"]), None)
                state = "installed" if device and device.get("installed") else "claimed"
                return {"state": state, "device": _public(device) if device else None, "expires_in": remaining}
            if now >= p["expires_at"]:
                return {"state": "expired", "expires_in": 0}
            return {"state": "waiting", "expires_in": remaining}

    def hello(self, token: str, standalone: bool = False, platform: str = "", ip: str = "") -> dict | None:
        """Record a device heartbeat. Returns the device, or None for the main token."""
        with self._lock:
            devices = self._load()
            device = self._find_token(devices, token)
            if not device:
                return None
            now = self.clock.now().isoformat()
            device["last_seen"] = now
            if standalone:
                device["installed"] = True
            if platform:
                device["platform"] = str(platform)[:80]
            if ip:
                device["last_ip"] = str(ip)[:64]
            self._save(devices)
            return _public(device)
