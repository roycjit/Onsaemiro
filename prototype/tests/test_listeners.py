# SPDX-License-Identifier: Apache-2.0
"""The Base keeps running on localhost when the fixed home-network address is not present."""

from onsaemiro.__main__ import open_listeners


def test_an_absent_home_address_is_skipped_while_loopback_still_listens():
    listeners, failed = open_listeners(["127.0.0.1", "192.0.2.123"], 0)
    try:
        assert [address for address, _ in listeners] == ["127.0.0.1"]
        assert [address for address, _ in failed] == ["192.0.2.123"]
    finally:
        for _, sock in listeners:
            sock.close()
