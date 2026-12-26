# SPDX-License-Identifier: Apache-2.0
"""The shared model lock lets Ask jump ahead of queued Processing."""

import threading
import time

from onsaemiro.model_lock import ModelLock


def test_an_ask_waiting_for_the_model_goes_before_a_queued_worker():
    lock = ModelLock()
    order: list[str] = []
    worker_started = threading.Event()
    ask_started = threading.Event()

    def worker():
        worker_started.set()
        with lock:
            order.append("worker")

    def ask():
        ask_started.set()
        with lock.ask():
            order.append("ask")

    with lock:
        worker_thread = threading.Thread(target=worker)
        worker_thread.start()
        assert worker_started.wait(timeout=2)
        time.sleep(0.05)
        ask_thread = threading.Thread(target=ask)
        ask_thread.start()
        assert ask_started.wait(timeout=2)
        time.sleep(0.05)

    worker_thread.join(timeout=2)
    ask_thread.join(timeout=2)
    assert order == ["ask", "worker"]
