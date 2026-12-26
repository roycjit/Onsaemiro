# SPDX-License-Identifier: Apache-2.0
"""Security regression tests: pairing idempotency and SSRF protections."""

from __future__ import annotations

import json
import socket

import pytest

from onsaemiro import net_safety, research, sources


def test_claimed_pairing_code_requires_the_valid_code(fh):
    code = fh.client.post("/api/pair/start").json()["code"]
    first = fh.anon.post("/api/pair/claim", json={"code": code})
    assert first.status_code == 200
    token = first.json()["token"]
    # An attacker who does not know the code must not get the same device token
    # just because the pairing code was already claimed once.
    wrong = fh.anon.post("/api/pair/claim", json={"code": "AAAAAAAA"})
    assert wrong.status_code == 400
    assert "token" not in wrong.json()
    # Re-claiming with the valid code remains idempotent for Safari/Home Screen.
    again = fh.anon.post("/api/pair/claim", json={"code": code})
    assert again.status_code == 200
    assert again.json()["token"] == token


def test_pairing_claim_rejects_wrong_code_after_attempt_limit(fh):
    code = fh.client.post("/api/pair/start").json()["code"]
    for _ in range(10):
        r = fh.anon.post("/api/pair/claim", json={"code": "AAAAAAAA"})
        assert r.status_code == 400
    locked = fh.anon.post("/api/pair/claim", json={"code": code})
    assert locked.status_code == 429
    assert "token" not in locked.json()


def test_fetch_blocks_private_loopback_and_metadata_without_network(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("no HTTP client may be called for unsafe URLs")

    monkeypatch.setattr("httpx.get", fail)
    monkeypatch.setattr("httpx.Client", fail)
    for url in [
        "http://127.0.0.1:8765/api/health",
        "http://localhost:11434/api/tags",
        "http://169.254.169.254/latest/meta-data",
        "http://10.0.0.5/",
        "http://192.168.1.1/",
        "http://[::1]:8765/",
        "http://100.64.0.10/",
        "file:///etc/passwd",
        "http://user:pass@example.com/",
    ]:
        with pytest.raises(sources.SourceError):
            sources.fetch_url(url)
    with pytest.raises(research.ResearchError):
        research.fetch_page("http://127.0.0.1:8765/api/health")


def test_hostname_resolving_to_private_ip_is_blocked(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
    ])
    with pytest.raises(net_safety.UnsafeUrlError, match="private"):
        net_safety.validate_public_url("https://internal.example/")
    with pytest.raises(sources.SourceError):
        sources.fetch_url("https://internal.example/")


class FakeResponse:
    def __init__(self, status=200, headers=None, content=b"<html>ok</html>"):
        self.status_code = status
        self.headers = headers or {"content-type": "text/html"}
        self.content = content
        self.text = content.decode("utf-8", errors="replace")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


_WEB_IP = "93.184.216.34"


class _StreamResponse:
    def __init__(self, status=200, headers=None, chunks=(b"<html>ok</html>",)):
        self.status_code = status
        self.headers = headers or {"content-type": "text/html"}
        self._chunks = chunks
        self.request = None

    def iter_bytes(self):
        yield from self._chunks


class _StreamContext:
    def __init__(self, response, on_enter=None):
        self._response = response
        self._on_enter = on_enter

    def __enter__(self):
        if self._on_enter:
            self._on_enter()
        return self._response

    def __exit__(self, *args):
        return False


class _FakeClient:
    def __init__(self, records, response, on_enter=None):
        self._records = records
        self._response = response
        self._on_enter = on_enter

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def stream(self, method, url, **kwargs):
        self._records.append({
            "method": method,
            "url": str(url),
            "headers": dict(kwargs.get("headers") or {}),
            "extensions": kwargs.get("extensions"),
        })
        return _StreamContext(self._response, self._on_enter)


def test_fetch_pins_the_validated_ip_and_keeps_host_and_sni(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (_WEB_IP, 443)),
    ])
    records = []
    response = _StreamResponse()
    monkeypatch.setattr("httpx.Client", lambda *a, **k: _FakeClient(records, response))
    monkeypatch.setattr("httpx.get", lambda *a, **k: FakeResponse())  # old path fails fast, no network
    out = net_safety.fetch_public_get("https://example.com/page")
    assert out.text == "<html>ok</html>"
    assert records[0]["url"] == f"https://{_WEB_IP}/page"
    assert records[0]["headers"]["Host"] == "example.com"
    assert records[0]["extensions"] == {"sni_hostname": "example.com"}


def test_redirect_to_private_address_is_rejected(monkeypatch):
    records = []
    response = _StreamResponse(302, {"location": "http://127.0.0.1:8765/api/health"}, ())
    monkeypatch.setattr("httpx.Client", lambda *a, **k: _FakeClient(records, response))
    monkeypatch.setattr("httpx.get", lambda *a, **k: FakeResponse(
        status=302, headers={"location": "http://127.0.0.1:8765/api/health"}))
    with pytest.raises(net_safety.UnsafeUrlError, match="private"):
        net_safety.fetch_public_get(f"https://{_WEB_IP}/")
    assert [r["url"] for r in records] == [f"https://{_WEB_IP}/"]


def test_response_size_limit_stops_streaming_early(monkeypatch):
    yielded = {"n": 0}

    def chunks():
        for _ in range(3):
            yielded["n"] += 1
            yield b"x" * 60

    records = []
    response = _StreamResponse(200, {"content-type": "text/html"}, None)
    response.iter_bytes = lambda: chunks()
    monkeypatch.setattr("httpx.Client", lambda *a, **k: _FakeClient(records, response))
    # Guard against the old non-streaming path accidentally reaching the network.
    monkeypatch.setattr("httpx.get", lambda *a, **k: FakeResponse(content=b"x" * 180))
    with pytest.raises(net_safety.UnsafeUrlError, match="larger"):
        net_safety.fetch_public_get(f"https://{_WEB_IP}/", max_bytes=100)
    assert yielded["n"] == 2  # aborted as soon as the limit was crossed


def test_sources_api_refuses_private_url_and_javascript_url(fh, monkeypatch):
    called = []
    def fail(*a, **k):
        called.append(a)
        raise AssertionError("no network for unsafe URL")
    monkeypatch.setattr("httpx.get", fail)
    monkeypatch.setattr("httpx.Client", fail)
    r = fh.client.post("/api/sources", json={"kind": "web", "url": "http://127.0.0.1:8765/api/health"})
    assert r.status_code == 422
    assert called == []
    assert fh.events("outbound_fetch") == []
    r = fh.client.post("/api/sources", json={"kind": "web", "url": "javascript:alert(1)", "text": "hello"})
    assert r.status_code == 422


def test_source_ids_cannot_escape_sources_folder(fh):
    fh.client.post("/api/sources", json={"text": "Keep me", "title": "Safe"})
    with pytest.raises(Exception):
        fh.store.get_source("../spaces")
    with pytest.raises(Exception):
        fh.store.delete_source("../spaces")
    assert (fh.library_dir / "spaces.md").is_file()
    # The API must not allow traversal through a slash-encoded id either.
    r = fh.client.get("/api/sources/..%2Fspaces")
    assert r.status_code in (404, 405)
    r = fh.client.delete("/api/sources/..%2Fspaces")
    assert r.status_code in (404, 405)
    assert (fh.library_dir / "spaces.md").is_file()


def test_paired_device_token_cannot_access_admin_or_secret_routes(fh):
    code = fh.client.post("/api/pair/start").json()["code"]
    device_token = fh.anon.post("/api/pair/claim", json={"code": code}).json()["token"]
    headers = {"X-Onsaemiro-Token": device_token}
    # Normal phone routes work.
    assert fh.anon.get("/api/spaces", headers=headers).status_code == 200
    assert fh.anon.get("/api/review", headers=headers).status_code == 200
    # Main-Mac-only routes reject the paired device token.
    for method, path in [
        ("get", "/api/export"),
        ("get", "/api/cloud/settings"),
        ("put", "/api/cloud/settings"),
        ("post", "/api/cloud/test"),
        ("get", "/api/devices"),
        ("post", "/api/pair/start"),
        ("get", "/api/library/format"),
        ("get", "/api/graph"),
        ("post", "/api/graph/apply"),
        ("post", "/api/captures/c1/cloud-compare"),
    ]:
        r = getattr(fh.anon, method)(path, headers=headers)
        assert r.status_code == 403, (method, path, r.status_code)
    assert fh.client.get("/api/cloud/settings").status_code == 200


def test_export_redacts_cloud_api_key(fh):
    fh.client.put("/api/cloud/settings", json={
        "provider": "deepseek", "api_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat", "api_key": "sk-export-secret", "enabled": True,
        "features": {"ask": True, "review_compare": True, "graph_analysis": True},
    })
    assert "sk-export-secret" in (fh.library_dir / "cloud-settings.json").read_text()
    r = fh.client.get("/api/export")
    assert r.status_code == 200
    import io
    import zipfile
    with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
        settings = json.loads(zf.read("cloud-settings.json"))
        assert settings["api_key"] == ""
        assert settings["model"] == "deepseek-chat"
        assert b"sk-export-secret" not in r.content


def test_research_skips_private_result_urls_and_does_not_log_egress(fh, monkeypatch):
    monkeypatch.setattr(research, "search_web", lambda q, limit=4: [
        {"title": "Local API", "url": "http://127.0.0.1:8765/api/health", "snippet": ""},
    ])
    def fail_fetch(*args, **kwargs):
        raise AssertionError("fetch_page should reject the URL before HTTP")
    monkeypatch.setattr("httpx.get", fail_fetch)
    monkeypatch.setattr("httpx.Client", fail_fetch)
    r = fh.client.post("/api/research", json={"question": "anything useful"})
    assert r.status_code == 422
    assert fh.events("outbound_research") == []
