# SPDX-License-Identifier: Apache-2.0
"""Start the Base service: python -m onsaemiro [path/to/onsaemiro.yaml]"""

from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import logging
import socket
import sys
from pathlib import Path

import uvicorn

from .config import Config, ConfigError


def build_llm(config: Config, model_name: str):
    if config.llm_api == "openai":
        from .adapters.openai_compat import OpenAICompatModel

        return OpenAICompatModel(config.api_url, model_name, config.num_ctx, file_temperature=0.0)
    from .adapters.ollama import OllamaModel

    return OllamaModel(config.ollama_url, model_name, config.num_ctx, file_temperature=0.0)


def build_filing_llm(config: Config):
    if config.filing_model and config.filing_model != config.model:
        return build_llm(config, config.filing_model)
    return None


def build_adapters(config: Config):
    from .adapters.piper import PiperSpeech
    from .adapters.whisper import WhisperSpeechToText

    llm = build_llm(config, config.model)
    if config.kokoro_model and config.kokoro_voices:
        from .adapters.kokoro import KokoroSpeech

        fallback = PiperSpeech({"de": config.piper_voice_de}) if config.piper_voice_de else None
        tts = KokoroSpeech(
            config.kokoro_model, config.kokoro_voices, voice=config.kokoro_voice, fallback=fallback
        )
    else:
        tts = PiperSpeech({"en": config.piper_voice_en, "de": config.piper_voice_de})
    return llm, WhisperSpeechToText(config.whisper_model, languages=config.whisper_languages), tts


def detect_lan_ip() -> str | None:
    """Best-effort current home-network IPv4 address; never sends a packet."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            ip = sock.getsockname()[0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                return ip
    except OSError:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return None


def resolve_listen_addresses(addresses: list[str]) -> tuple[list[str], str | None]:
    """Expand any "auto" entry to the machine's current LAN address."""
    resolved: list[str] = []
    auto_ip: str | None = None
    for address in addresses:
        if address == "auto":
            if auto_ip is None:
                auto_ip = detect_lan_ip()
            if auto_ip and auto_ip not in resolved:
                resolved.append(auto_ip)
        elif address not in resolved:
            resolved.append(address)
    return resolved, auto_ip


def refresh_certificate_for(config: Config, ip: str) -> bool:
    """If the Base certificate does not cover the current LAN IP (or is close to
    expiry), re-sign it with the existing home CA. The phone needs no new trust."""
    if not config.tls_enabled:
        return False
    cert_path = Path(config.tls_cert)
    key_path = Path(config.tls_key)
    try:
        from cryptography import x509
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        ips = [str(v) for v in san.get_values_for_type(x509.IPAddress)]
        not_after = getattr(cert, "not_valid_after_utc", None)
        if not_after is None:
            not_after = cert.not_valid_after.replace(tzinfo=dt.timezone.utc)
    except Exception as e:
        print(f"Could not read TLS certificate {cert_path}: {e}", file=sys.stderr)
        return False
    now = dt.datetime.now(dt.timezone.utc)
    if ip in ips and not_after > now + dt.timedelta(days=7):
        return False
    cert_dir = cert_path.parent
    if cert_path.name != "base.pem" or key_path.name != "base-key.pem":
        print(f"TLS certificate does not cover {ip}; run scripts/make_certs.py {ip}", file=sys.stderr)
        return False
    if not (cert_dir / "onsaemiro-ca.pem").is_file() or not (cert_dir / "onsaemiro-ca-key.pem").is_file():
        print(f"Cannot renew TLS certificate for {ip}: home CA files are missing in {cert_dir}", file=sys.stderr)
        return False
    try:
        script = Path(__file__).resolve().parents[1] / "scripts" / "make_certs.py"
        spec = importlib.util.spec_from_file_location("onsaemiro_make_certs", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        addresses = sorted(set(ips) | {ip})
        module.make(cert_dir, addresses)
        print(f"Renewed TLS certificate for {', '.join(addresses)}")
        return True
    except Exception as e:
        print(f"Could not renew TLS certificate for {ip}: {e}", file=sys.stderr)
        return False


def open_listeners(addresses: list[str], port: int):
    """Bind every configured address that exists on this machine right now.

    The home-network address is fixed in the config, but the Mac is on other
    networks sometimes. A missing address is reported and skipped so the Base
    still serves localhost (and with it the Tailscale tunnel) there.
    """
    listeners: list[tuple[str, socket.socket]] = []
    failed: list[tuple[str, OSError]] = []
    for address in addresses:
        family = socket.AF_INET6 if ":" in address else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((address, port))
        except OSError as e:
            sock.close()
            failed.append((address, e))
            continue
        listeners.append((address, sock))
    return listeners, failed


def server_config(app, config: Config) -> uvicorn.Config:
    """The uvicorn settings: HTTPS when the config names a certificate, else plain HTTP."""
    if config.tls_enabled:
        return uvicorn.Config(app, log_level="info", ssl_certfile=config.tls_cert, ssl_keyfile=config.tls_key)
    return uvicorn.Config(app, log_level="info")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="onsaemiro")
    parser.add_argument("config", nargs="?", default="onsaemiro.yaml")
    parser.add_argument("--log", help="append all output to this file (needed under pythonw)")
    args = parser.parse_args(argv)
    if args.log or sys.stdout is None:
        out = open(args.log or "onsaemiro.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = out
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    try:
        config = Config.load(args.config)
    except (OSError, ConfigError) as e:
        print(f"Cannot read the configuration {args.config}: {e}", file=sys.stderr)
        return 2

    from .app import create_app
    from . import cloud_settings

    llm, stt, tts = build_adapters(config)
    filing_llm = build_filing_llm(config)
    cloud_llm = cloud_settings.build_cloud_llm(config, config.library_dir)
    app = create_app(config, llm=llm, stt=stt, tts=tts, cloud_llm=cloud_llm, filing_llm=filing_llm)

    # Listen only on localhost and the home-network address; "auto" follows Wi-Fi changes.
    listen_addresses, auto_ip = resolve_listen_addresses(config.listen)
    if "auto" in config.listen and auto_ip is None:
        print("Could not detect a home-network address for 'auto'; using loopback only", file=sys.stderr)
    if auto_ip and config.tls_enabled:
        refresh_certificate_for(config, auto_ip)
    listeners, failed = open_listeners(listen_addresses, config.port)
    if not listeners:
        print("Cannot listen on any configured address", file=sys.stderr)
        return 3
    scheme = "https" if config.tls_enabled else "http"
    for address, _ in listeners:
        print(f"Listening on {scheme}://{address}:{config.port}")
    for address, e in failed:
        print(f"Not listening on {address}:{config.port}: {e} (address not present on this network)", file=sys.stderr)

    server = uvicorn.Server(server_config(app, config))
    server.run(sockets=[sock for _, sock in listeners])
    return 0


if __name__ == "__main__":
    sys.exit(main())
