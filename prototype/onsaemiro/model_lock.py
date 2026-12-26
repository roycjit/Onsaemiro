# SPDX-License-Identifier: Apache-2.0
"""One local model, one request at a time. Ask goes before Processing."""

from __future__ import annotations

import threading
from contextlib import contextmanager


class ModelLock:
    """Serialises calls to the shared language model.

    Ask and preload use `with lock.ask():` so they jump ahead of any queued
    Processing call. Processing uses `with lock:` and waits while an Ask is
    running or waiting.
    """

    def __init__(self):
        self._cond = threading.Condition()
        self._busy = False
        self._waiting_ask = 0

    def _acquire(self, *, ask: bool) -> None:
        with self._cond:
            if ask:
                self._waiting_ask += 1
            try:
                while self._busy or (not ask and self._waiting_ask > 0):
                    self._cond.wait()
                self._busy = True
            finally:
                if ask:
                    self._waiting_ask -= 1

    def _release(self) -> None:
        with self._cond:
            self._busy = False
            self._cond.notify_all()

    def __enter__(self):
        self._acquire(ask=False)
        return self

    def __exit__(self, *exc):
        self._release()
        return False

    @contextmanager
    def ask(self):
        self._acquire(ask=True)
        try:
            yield self
        finally:
            self._release()
