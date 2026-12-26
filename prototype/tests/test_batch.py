# SPDX-License-Identifier: Apache-2.0
"""Batch processing: Worker.run_batch(limit) files up to `limit` due Captures."""

from onsaemiro.adapters import ModelError


def test_run_batch_processes_many_captures(fh):
    for i in range(5):
        fh.hand_off_text(f"c{i}", f"Buy thing {i}")
    assert fh.worker.run_batch(5) == 5
    assert fh.anon.get("/api/health").json()["captures_waiting"] == 0


def test_run_batch_respects_retry_gap(fh):
    fh.llm.filing_results = [ModelError("down")]   # first attempt fails
    fh.hand_off_text("c1", "Buy milk")
    fh.worker.run_once()                           # fails; c1 stays waiting, gap pending
    assert fh.worker.run_batch(10) == 0            # nothing due yet
    fh.clock.advance(minutes=fh.config.retry_gaps_minutes[0] + 1)
    assert fh.worker.run_batch(10) == 1            # now due, processes again
