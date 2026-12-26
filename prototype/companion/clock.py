# SPDX-License-Identifier: Apache-2.0
"""Clocks: the real one and a controllable one for tests."""

from __future__ import annotations

import datetime as dt


class SystemClock:
    def __init__(self, tz: dt.tzinfo):
        self.tz = tz

    def now(self) -> dt.datetime:
        return dt.datetime.now(self.tz)


class FakeClock:
    def __init__(self, start: dt.datetime):
        if start.tzinfo is None:
            raise ValueError("FakeClock needs an aware datetime")
        self._now = start
        self.tz = start.tzinfo

    def now(self) -> dt.datetime:
        return self._now

    def set(self, when: dt.datetime) -> None:
        self._now = when

    def advance(self, **kwargs) -> dt.datetime:
        self._now = self._now + dt.timedelta(**kwargs)
        return self._now
