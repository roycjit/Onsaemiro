# SPDX-License-Identifier: Apache-2.0
"""Make the home certificates for HTTPS: python scripts/make_certs.py <Base address> [...]

Writes into certs/ (or --out):
  companion-ca.pem, companion-ca-key.pem  the home certificate authority (10 years).
  companion-ca.cer                        the same authority for the iPhone (AirDrop it).
  base.pem, base-key.pem                  the Base certificate (365 days) for the given
                                          addresses, 127.0.0.1 and localhost.
Run it again to renew the Base certificate or change the address: it keeps the authority,
so the phone needs no new trust step. Nothing here contacts the internet.
"""

from __future__ import annotations

import argparse
import datetime as dt
import ipaddress
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

CA_DAYS = 3650
BASE_DAYS = 365  # iOS refuses server certificates valid for more than 825 days


def _key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _write_key(path: Path, key) -> None:
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                       serialization.NoEncryption()))
    try:
        path.chmod(0o600)
    except OSError:
        pass


def _ca(out: Path):
    cert_path, key_path = out / "companion-ca.pem", out / "companion-ca-key.pem"
    if cert_path.exists() and key_path.exists():
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        return cert, key
    key = _key()
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Companion home CA")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now - dt.timedelta(minutes=5) + dt.timedelta(days=CA_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                     content_commitment=False, key_encipherment=False, data_encipherment=False,
                                     key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    _write_key(key_path, key)
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    # The same authority in DER form: the file to AirDrop to the iPhone.
    (out / "companion-ca.cer").write_bytes(cert.public_bytes(serialization.Encoding.DER))
    return cert, key


def make(out: Path, addresses: list[str]) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    ips = [ipaddress.ip_address(a) for a in addresses]
    if ipaddress.ip_address("127.0.0.1") not in ips:
        ips.append(ipaddress.ip_address("127.0.0.1"))
    ca_cert, ca_key = _ca(out)
    key = _key()
    now = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Companion Base")]))
        .issuer_name(ca_cert.subject).public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now).not_valid_after(now + dt.timedelta(days=BASE_DAYS))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName(
            [x509.DNSName("localhost")] + [x509.IPAddress(ip) for ip in ips]), critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.KeyUsage(digital_signature=True, key_encipherment=True, content_commitment=False,
                                     data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                     crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    _write_key(out / "base-key.pem", key)
    (out / "base.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="make_certs", description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="certs")
    parser.add_argument("addresses", nargs="*", help="the Base's home-network address, for example 192.168.1.20")
    args = parser.parse_args(argv)
    try:
        for a in args.addresses:
            ipaddress.ip_address(a)
    except ValueError as e:
        print(f"Not an IP address: {e}", file=sys.stderr)
        return 2
    make(Path(args.out), args.addresses)
    out = Path(args.out).resolve()
    print(f"Wrote {out}/base.pem and base-key.pem for {', '.join(args.addresses + ['127.0.0.1', 'localhost'])}.")
    print(f"AirDrop {out}/companion-ca.cer to the iPhone and trust it once. Keep companion-ca-key.pem on this Mac.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
