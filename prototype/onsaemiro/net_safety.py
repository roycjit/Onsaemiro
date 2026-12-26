# SPDX-License-Identifier: Apache-2.0
"""Public-URL safety checks for Sources and Deep Research fetches.

Blocks loopback, private, link-local, CGNAT/Tailscale, multicast and reserved
destinations, validates every redirect target, pins each request to the
validated IP address (so a DNS answer cannot change between check and fetch),
and streams the response with a hard byte cap.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse, urlunsplit

import httpx

DEFAULT_MAX_BYTES = 2_000_000
DEFAULT_MAX_REDIRECTS = 5

_BLOCKED_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    "0.0.0.0/8",
    "10.0.0.0/8",
    "100.64.0.0/10",
    "127.0.0.0/8",
    "169.254.0.0/16",
    "172.16.0.0/12",
    "192.0.0.0/24",
    "192.168.0.0/16",
    "198.18.0.0/15",
    "224.0.0.0/4",
    "240.0.0.0/4",
    "255.255.255.255/32",
    "::/128",
    "::1/128",
    "fc00::/7",
    "fe80::/10",
    "ff00::/8",
))


class UnsafeUrlError(ValueError):
    """The URL or one of its redirects is not a public internet destination."""


def _ip_is_public(ip: ipaddress._BaseAddress) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if not ip.is_global:
        return False
    return not any(ip in network for network in _BLOCKED_NETWORKS if network.version == ip.version)


def _check_ip(value: str) -> str:
    try:
        ip = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError as e:
        raise UnsafeUrlError(f"not an IP address: {value!r}") from e
    if not _ip_is_public(ip):
        raise UnsafeUrlError("URL resolves to a private, loopback, link-local or reserved address")
    return str(ip)


def _parse_public_url(url: str):
    if not isinstance(url, str) or not url.strip():
        raise UnsafeUrlError("URL is empty")
    try:
        parsed = urlparse(url.strip())
    except ValueError as e:
        raise UnsafeUrlError(f"invalid URL: {e}") from e
    if parsed.scheme.lower() not in ("http", "https"):
        raise UnsafeUrlError("URL must start with http:// or https://")
    if parsed.username or parsed.password:
        raise UnsafeUrlError("URL credentials are not allowed")
    hostname = parsed.hostname
    if not hostname:
        raise UnsafeUrlError("URL needs a hostname")
    try:
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    except ValueError as e:
        raise UnsafeUrlError(f"invalid URL port: {e}") from e
    return parsed, hostname, port


def _resolve_public_ips(hostname: str, port: int) -> list[str]:
    lowered = hostname.rstrip(".").lower()
    if lowered in ("localhost", "localhost.localdomain") or lowered.endswith(".localhost"):
        raise UnsafeUrlError("localhost URLs are not allowed")
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None:
        return [_check_ip(hostname)]
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except OSError as e:
        raise UnsafeUrlError(f"could not resolve host {hostname!r}: {e}") from e
    if not infos:
        raise UnsafeUrlError(f"could not resolve host {hostname!r}")
    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            raise UnsafeUrlError(f"could not resolve host {hostname!r}")
        ips.append(_check_ip(str(sockaddr[0])))
    return ips


def validate_public_url(url: str) -> None:
    """Raise UnsafeUrlError unless url is http(s) and resolves only to public IPs."""
    _parsed, hostname, port = _parse_public_url(url)
    _resolve_public_ips(hostname, port)


def _pinned_url(parsed, ip: str, port: int) -> str:
    host = f"[{ip}]" if ":" in ip else ip
    default_port = 443 if parsed.scheme.lower() == "https" else 80
    netloc = host if port == default_port else f"{host}:{port}"
    path = parsed.path or "/"
    return urlunsplit((parsed.scheme, netloc, path, parsed.query, ""))


def _host_header(hostname: str, port: int, scheme: str) -> str:
    host = f"[{hostname}]" if ":" in hostname and not hostname.startswith("[") else hostname
    default_port = 443 if scheme.lower() == "https" else 80
    return host if port == default_port else f"{host}:{port}"


def _get_stream(url: str, *, params, headers: dict, timeout: float, extensions: dict | None,
                max_bytes: int) -> httpx.Response:
    """Open one GET and stream its body, aborting as soon as max_bytes is crossed."""
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        with client.stream("GET", url, params=params, headers=headers,
                           extensions=extensions or None) as response:
            chunks: list[bytes] = []
            total = 0
            for chunk in response.iter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise UnsafeUrlError(f"response is larger than the {max_bytes} byte limit")
                chunks.append(chunk)
            return httpx.Response(
                response.status_code,
                headers=response.headers,
                content=b"".join(chunks),
                request=getattr(response, "request", None),
            )


def fetch_public_get(url: str, *, params=None, timeout: float = 20.0, headers: dict | None = None,
                     max_bytes: int = DEFAULT_MAX_BYTES, max_redirects: int = DEFAULT_MAX_REDIRECTS) -> httpx.Response:
    """GET a public URL with redirect re-validation, IP pinning and a streaming size cap."""
    current = str(url or "").strip()
    for attempt in range(max_redirects + 1):
        parsed, hostname, port = _parse_public_url(current)
        ip = _resolve_public_ips(hostname, port)[0]
        pinned = _pinned_url(parsed, ip, port)
        request_headers = dict(headers or {})
        request_headers["Host"] = _host_header(hostname, port, parsed.scheme)
        extensions = {"sni_hostname": hostname} if parsed.scheme.lower() == "https" else None
        response = _get_stream(
            pinned,
            params=params if attempt == 0 else None,
            headers=request_headers,
            timeout=timeout,
            extensions=extensions,
            max_bytes=max_bytes,
        )
        if response.status_code in (301, 302, 303, 307, 308):
            location = response.headers.get("location")
            if not location:
                raise UnsafeUrlError("redirect response has no Location header")
            if attempt >= max_redirects:
                raise UnsafeUrlError("too many redirects")
            current = urljoin(current, location)
            continue
        return response
    raise UnsafeUrlError("too many redirects")
