# SPDX-License-Identifier: Apache-2.0
"""Ticket: phone app. Home certificates and the HTTPS start."""

from __future__ import annotations

import datetime as dt
import importlib.util
import ipaddress
import socket
import ssl
import threading
import time
from pathlib import Path

import httpx
import pytest
from cryptography import x509
from cryptography.x509.oid import ExtendedKeyUsageOID
from fastapi.testclient import TestClient

from companion.__main__ import server_config
from companion.adapters.fakes import FakeLanguageModel, FakeSpeechToText, FakeTextToSpeech
from companion.app import create_app
from companion.clock import FakeClock
from companion.config import Config, ConfigError

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "make_certs.py"


def load_script():
    spec = importlib.util.spec_from_file_location("make_certs", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_cert(path: Path) -> x509.Certificate:
    return x509.load_pem_x509_certificate(path.read_bytes())


def test_make_certs_creates_ca_and_base(tmp_path):
    load_script().make(tmp_path, ["192.168.1.20"])
    ca = read_cert(tmp_path / "companion-ca.pem")
    base = read_cert(tmp_path / "base.pem")
    assert (tmp_path / "base-key.pem").exists() and (tmp_path / "companion-ca-key.pem").exists()

    assert ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is True
    base.verify_directly_issued_by(ca)
    assert x509.load_der_x509_certificate((tmp_path / "companion-ca.cer").read_bytes()) == ca
    names = base.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert ipaddress.ip_address("192.168.1.20") in names.get_values_for_type(x509.IPAddress)
    assert ipaddress.ip_address("127.0.0.1") in names.get_values_for_type(x509.IPAddress)
    assert "localhost" in names.get_values_for_type(x509.DNSName)
    eku = base.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert ExtendedKeyUsageOID.SERVER_AUTH in eku
    days = (base.not_valid_after_utc - base.not_valid_before_utc).days
    assert days == 365
    assert (ca.not_valid_after_utc - ca.not_valid_before_utc).days >= 3650


def test_make_certs_keeps_ca_on_rerun(tmp_path):
    script = load_script()
    script.make(tmp_path, ["192.168.1.20"])
    ca_before = (tmp_path / "companion-ca.pem").read_bytes()
    base_before = (tmp_path / "base.pem").read_bytes()
    script.make(tmp_path, ["192.168.1.21"])
    assert (tmp_path / "companion-ca.pem").read_bytes() == ca_before
    assert (tmp_path / "base.pem").read_bytes() != base_before
    read_cert(tmp_path / "base.pem").verify_directly_issued_by(read_cert(tmp_path / "companion-ca.pem"))


def test_make_certs_refuses_a_bad_address(tmp_path):
    assert load_script().main(["--out", str(tmp_path), "not-an-ip"]) == 2


def test_config_needs_both_tls_fields(tmp_path):
    cert = tmp_path / "c.pem"
    cert.write_text("x")
    with pytest.raises(ConfigError, match="tls_cert and tls_key"):
        Config(library_dir=tmp_path, token="t", tls_cert=str(cert))


def test_config_refuses_missing_tls_file(tmp_path):
    cert = tmp_path / "c.pem"
    cert.write_text("x")
    with pytest.raises(ConfigError, match="missing.pem"):
        Config(library_dir=tmp_path, token="t", tls_cert=str(cert), tls_key=str(tmp_path / "missing.pem"))


def test_config_without_tls_is_plain_http(tmp_path):
    assert Config(library_dir=tmp_path, token="t").tls_enabled is False


def test_https_health_over_tls(tmp_path):
    certs = tmp_path / "certs"
    load_script().make(certs, [])
    config = Config(library_dir=tmp_path / "library", token="t",
                    tls_cert=str(certs / "base.pem"), tls_key=str(certs / "base-key.pem"))
    app = create_app(config, llm=FakeLanguageModel(), stt=FakeSpeechToText(), tts=FakeTextToSpeech(),
                     clock=FakeClock(dt.datetime(2026, 12, 11, 9, tzinfo=dt.timezone.utc)), background=False)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    import uvicorn

    server = uvicorn.Server(server_config(app, config))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.05)
        r = httpx.get(f"https://127.0.0.1:{port}/api/health", verify=ssl.create_default_context(cafile=str(certs / "companion-ca.pem")))
        assert r.status_code == 200
    finally:
        server.should_exit = True
        thread.join(5)


def test_pair_ca_pem_serves_home_ca_without_token(tmp_path):
    certs = tmp_path / "certs"
    load_script().make(certs, ["127.0.0.1"])
    (tmp_path / "library").mkdir()
    config = Config(library_dir=tmp_path / "library", token="t",
                    tls_cert=str(certs / "base.pem"), tls_key=str(certs / "base-key.pem"))
    app = create_app(config, llm=FakeLanguageModel(), stt=FakeSpeechToText(),
                     tts=FakeTextToSpeech(), clock=FakeClock(dt.datetime(2026, 12, 11, 9, tzinfo=dt.timezone.utc)),
                     background=False)
    r = TestClient(app).get("/pair/ca.pem")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/x-pem-file")
    assert r.content == (certs / "companion-ca.pem").read_bytes()
    assert x509.load_pem_x509_certificate(r.content).extensions is not None
