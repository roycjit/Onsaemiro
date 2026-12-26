# SPDX-License-Identifier: Apache-2.0
"""Synthetic golden evaluation suite for Companion's model-facing tasks."""

from .datasets import GOLDEN_DIR, GoldenDataset, load_golden

__all__ = ["GOLDEN_DIR", "GoldenDataset", "load_golden"]
