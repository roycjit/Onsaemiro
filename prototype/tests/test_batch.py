# SPDX-License-Identifier: Apache-2.0
"""Batch processing: Worker.run_batch(limit) files up to `limit` due Captures."""


def test_run_batch_processes_many_captures(fh):
    for i in range(5):
        fh.hand_off_text(f"c{i}", f"Buy thing {i}")
    assert fh.worker.run_batch(5) == 5
    assert fh.anon.get("/api/health").json()["captures_waiting"] == 0


def test_run_batch_respects_retry_gap(fh):
    fh.hand_off_text("c1", "Buy milk")
    fh.worker.run_once()            # processes c1 once
    assert fh.worker.run_batch(10) == 0   # nothing due again yet (retry gap)
