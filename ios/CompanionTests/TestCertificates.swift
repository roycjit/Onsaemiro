// SPDX-License-Identifier: Apache-2.0
import Foundation

/// Synthetic public certificates used only by unit tests. No private keys are stored here.
///
/// The CA certificates are valid 2026-01-01 to 2036-01-01. Apple's TLS trust policy
/// rejects server certificates whose validity exceeds 398 days, so the leaf is valid
/// 2026-01-01 to 2027-01-01 and tests evaluate it at a fixed date in that window.
enum TestCertificates {
    /// Test-only CA that signed `leafPEM`.
    static let caPEM = """
    -----BEGIN CERTIFICATE-----
    MIIC6TCCAdGgAwIBAgIUDGSdRYYTDMU1QcZ34k3/ptfqQyQwDQYJKoZIhvcNAQEL
    BQAwHDEaMBgGA1UEAwwRQ29tcGFuaW9uIFRlc3QgQ0EwHhcNMjYwMTAxMDAwMDAw
    WhcNMzYwMTAxMDAwMDAwWjAcMRowGAYDVQQDDBFDb21wYW5pb24gVGVzdCBDQTCC
    ASIwDQYJKoZIhvcNAQEBBQADggEPADCCAQoCggEBAOCHK72qVOqquH98xTQfvQmf
    aop91hIUvA0UZckDQM+A1chVIUkE2XNj58ekzWJkwGvWnFiZuQAewTp1O8RXBQY7
    jVl+AGNK9tuvbfotyH2PKuB3OQ3U9HRQ7dj7/Qbi96x2OSQHGM5WZVpUioajARaP
    r7W++TA9s5FpDw5bJmlQrk53Z/f61QGtdO0SOqGWrru9nclHNE6BvhEaI0v6Oc13
    77ytUJ5i7TuMII+ZiypkeHHz+3e+lsQESdwreJERyjNmALrkqYWspTmSDnmrVDnL
    cicaxiBlpoy0qRFBcSjfF2ZBn+58tU/q0Lvv/5hUD65U1oTVeP7SBOmeX+pwnCMC
    AwEAAaMjMCEwDwYDVR0TAQH/BAUwAwEB/zAOBgNVHQ8BAf8EBAMCAYYwDQYJKoZI
    hvcNAQELBQADggEBAIZ/li/vHE74+SI7QQR9VDVxykpE34tkL5OHDgviul7+AX9R
    0gZQjsbPymfdLivvbiagnemF2gq/Qf37Z2QjzX7SMfe8FarEVtDRbzStAKVZow8F
    pdqfgggXZO2Fuffqo2iQzXn10/HTilAOT+B/9WTCeMsqD5b5nG9ImPFECiCAREbC
    mz1j5VUAcUxAs1sOD+R+85PyQBroFLWcBUOUDKCdEK8yFgxl9lLru8GM8ovkKTBd
    47Kdm5HAmnx4zad/uckpg4MT5mFjeXl9dOzczUOke9AwqI/15iGgNGpUK9ku3kfj
    Oj8QyeR5eb9XetzmWtLsHxt/09tPHxEpGRxgQkU=
    -----END CERTIFICATE-----
    """

    /// Test-only leaf certificate (`CN=base.test`, SAN DNS `base.test`, IP `127.0.0.1`, serverAuth).
    static let leafPEM = """
    -----BEGIN CERTIFICATE-----
    MIIDDzCCAfegAwIBAgIUBf5JvgRJ8K5czR7wW1E+hZoT0howDQYJKoZIhvcNAQEL
    BQAwHDEaMBgGA1UEAwwRQ29tcGFuaW9uIFRlc3QgQ0EwHhcNMjYwMTAxMDAwMDAw
    WhcNMjcwMTAxMDAwMDAwWjAUMRIwEAYDVQQDDAliYXNlLnRlc3QwggEiMA0GCSqG
    SIb3DQEBAQUAA4IBDwAwggEKAoIBAQCIwoSJtMo8jcTlxoX27qP0BIrgWgZ7gZyE
    nkfJZS+0OFUSjjVu+BicnbErU5daZRB65IAxskRCw1BJFXqmUjU6vlaYxsuUoGUx
    FDiGKJZnjI3hFMyE9ajXBIFsaIQCxAw1xY6OucFQAgpMqNY26OQ7t7wharQm3RzQ
    TQxz46IRnkZIGrGV4Uf+DDyN8JVUtyF3ET90zqGT+l94rDZ1k63kkvX78XZqJfrO
    cVkVHbbBX0KdLzSbIQJkPGpuQCN+rHEjiXjHeieLvYfvKnqJ1LsTp6GAGdZscn+5
    taIeMmGHZkuN6640XuOPYiyGdzfJKZnyfe0oYTRizzH7RhIhtX9LAgMBAAGjUTBP
    MAwGA1UdEwEB/wQCMAAwDgYDVR0PAQH/BAQDAgWgMBMGA1UdJQQMMAoGCCsGAQUF
    BwMBMBoGA1UdEQQTMBGCCWJhc2UudGVzdIcEfwAAATANBgkqhkiG9w0BAQsFAAOC
    AQEAm/StL3+xTxyW9HrIrDFiw3d3olEorx410okpbD8zi5qhbpMUbzfdCVfJuI5w
    NMLUl4fCJ7xi3E7g47BuUAQ5e6Uaw37kgtrSA2jlcAqyloxbJ//HKMCaUApX4F7W
    y/Y6cx/ktUmeLfIs1CU8/3jLOCWpt924ZxQKhAySGQ6ZF8HJPDFsvNiRze+nmMr8
    j4hixbGI0nTyAmT/OBlmtw+mgKzzoBVb/7C6KDAU/sWW4ibcunlEocpRHlsYX+wT
    08iBL0l0+CpZkH5sG944QFZXCNrT51oTQNRcriHHKjZYtH0oBYqYAHwM80p1m+Bm
    ktm0ppY/Tr1UpRj/08KoS6zArQ==
    -----END CERTIFICATE-----
    """

    /// Test-only unrelated CA that did not sign `leafPEM`.
    static let otherCAPEM = """
    -----BEGIN CERTIFICATE-----
    MIIC9TCCAd2gAwIBAgIUYwfbeOnJ5ye0wJiXKypmOFVEsykwDQYJKoZIhvcNAQEL
    BQAwIjEgMB4GA1UEAwwXT3RoZXIgVW5yZWxhdGVkIFRlc3QgQ0EwHhcNMjYwMTAx
    MDAwMDAwWhcNMzYwMTAxMDAwMDAwWjAiMSAwHgYDVQQDDBdPdGhlciBVbnJlbGF0
    ZWQgVGVzdCBDQTCCASIwDQYJKoZIhvcNAQEBBQADggEPADCCAQoCggEBAMgsPFUj
    HiDnXXjZn+p8t2m9eWduUZCSw8mGN/0OUekoQiVKgkxeMju5wT99NdQYMXL6SRjT
    4dDTL3LJ+JGUbgl3Ki+9LKMH79tBpPbNyZGgSW8kLmPJm3c9fY+pEIbEnGPT/bml
    IAPQ8Ice7TzLH4/F0UCNFWYDZRWwMf2QxvxWth80dSt6kyFVQzpZBPaZp17R5mh0
    JVHjN6xfIzVzCDooJeYevvSicG7ppenNnWUsPoEambxDQObLsmLf+hgsPbt1oNou
    prA7bkQ+AJIFVLQROjbsWp4AJ5u9uPbOYYw3++m7jAVVeEoP5erEpwPFmfCVoyuH
    8Gyja8aB/y+lOeMCAwEAAaMjMCEwDwYDVR0TAQH/BAUwAwEB/zAOBgNVHQ8BAf8E
    BAMCAYYwDQYJKoZIhvcNAQELBQADggEBAHLJDNhA0tmXPD2XVvMCXt8K5OGCB2/s
    1xHdPgbKnSrfsrgiza9jqdyQr/84pM5P/ya/atcVlEnpWEvyfWAzloqtJMavYl2A
    ZDgUsit06WtLbZQE4VmzttANQ0RjIPUfKUbYsI/4uJBmiKUWi1LK2bMc2tCsfY1q
    FVQv08n1cwXn053EACTuteyezU2+r0KFFD2QGpOAEddLzsX+/dwDgGjXAAgHH71X
    j5z4h1QLBNwaw6cfBnH3ZAGsWIvXVxjvmpFSLB+Vvgaq9R66+P58b/Azo6HSjfr4
    1CTdTWRTdLQu6VyNgvJKUOAdYaECy+OvvamKnrGdpbQMz+7VteyhZ0k=
    -----END CERTIFICATE-----
    """
}
