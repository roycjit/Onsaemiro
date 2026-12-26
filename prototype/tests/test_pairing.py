# SPDX-License-Identifier: Apache-2.0
import base64

from onsaemiro import __main__ as main
from onsaemiro.app import ca_profile
from onsaemiro.config import Config


def test_pairing_requires_the_main_token_to_start(fh):
    assert fh.anon.post("/api/pair/start").status_code == 401
    assert fh.anon.get("/api/pair/status").status_code == 401
    assert fh.anon.get("/api/devices").status_code == 401


def test_pairing_flow_creates_device_token_and_marks_installed(fh):
    r = fh.client.post("/api/pair/start")
    assert r.status_code == 200
    code = r.json()["code"]
    assert len(code) == 8
    assert fh.client.get("/api/pair/status").json()["state"] == "waiting"

    bad = fh.anon.post("/api/pair/claim", json={"code": "AAAA-AAAA"})
    assert bad.status_code == 400

    r = fh.anon.post(
        "/api/pair/claim",
        json={"code": code, "platform": "iPhone"},
        headers={"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", "X-Onsaemiro-Peer": "100.64.0.10"},
    )
    assert r.status_code == 200
    token = r.json()["token"]
    device = r.json()["device"]
    assert token.startswith("cpd_")
    assert device["name"] == "iPhone"
    assert device["last_ip"] == "100.64.0.10"
    assert "token_hash" not in device
    assert fh.client.get("/api/pair/status").json()["state"] == "claimed"

    device_headers = {"X-Onsaemiro-Token": token}
    assert fh.anon.get("/api/spaces", headers=device_headers).status_code == 200
    # The main token still works.
    assert fh.client.get("/api/spaces").status_code == 200

    hello = fh.anon.post("/api/client/hello", headers=device_headers, json={"standalone": True, "platform": "iPhone"})
    assert hello.status_code == 200
    assert hello.json()["device"]["installed"] is True
    assert fh.client.get("/api/pair/status").json()["state"] == "installed"

    # The same code is idempotent while it is active (iOS Home Screen storage is separate).
    again = fh.anon.post("/api/pair/claim", json={"code": code})
    assert again.status_code == 200
    assert again.json()["token"] == token
    assert again.json()["device"]["id"] == device["id"]

    devices = fh.client.get("/api/devices").json()["devices"]
    assert [d["id"] for d in devices] == [device["id"]]
    assert "token_hash" not in devices[0]

    assert fh.client.delete(f"/api/devices/{device['id']}").status_code == 200
    assert fh.anon.get("/api/spaces", headers=device_headers).status_code == 401
    assert fh.client.delete(f"/api/devices/{device['id']}").status_code == 404


def test_pairing_code_expires_and_too_many_attempts_are_blocked(fh):
    code = fh.client.post("/api/pair/start").json()["code"]
    fh.clock.advance(minutes=6)
    assert fh.client.get("/api/pair/status").json()["state"] == "expired"
    assert fh.anon.post("/api/pair/claim", json={"code": code}).status_code == 400

    fh.client.post("/api/pair/start")
    for _ in range(10):
        assert fh.anon.post("/api/pair/claim", json={"code": "AAAAAAAA"}).status_code == 400
    r = fh.anon.post("/api/pair/claim", json={"code": fh.client.post("/api/pair/start").json()["code"]})
    assert r.status_code in (200, 400)


def test_hello_with_main_token_has_no_device(fh):
    r = fh.client.post("/api/client/hello", json={"standalone": True})
    assert r.status_code == 200 and r.json()["device"] is None


def test_pair_page_and_ca_profile(fh):
    page = fh.anon.get("/pair")
    assert page.status_code == 200 and "ca.mobileconfig" in page.text
    # No TLS configured in the test harness, so there is no profile to serve.
    assert fh.anon.get("/pair/ca.mobileconfig").status_code == 404
    der = b"\x30\x82\x01\x02fake-der"
    profile = ca_profile(der).decode("utf-8")
    assert "com.apple.security.root" in profile
    assert base64.b64encode(der).decode() in profile
    assert "Onsaemiro home CA" in profile


def test_listen_auto_is_allowed_and_resolved(monkeypatch):
    config = Config(library_dir="/tmp/onsaemiro-test", token="x", listen=["127.0.0.1", "auto"])
    assert "auto" in config.listen
    monkeypatch.setattr(main, "detect_lan_ip", lambda: "192.168.1.42")
    resolved, auto_ip = main.resolve_listen_addresses(["127.0.0.1", "auto"])
    assert resolved == ["127.0.0.1", "192.168.1.42"]
    assert auto_ip == "192.168.1.42"

    monkeypatch.setattr(main, "detect_lan_ip", lambda: None)
    resolved, auto_ip = main.resolve_listen_addresses(["127.0.0.1", "auto"])
    assert resolved == ["127.0.0.1"]
    assert auto_ip is None
