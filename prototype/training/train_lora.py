# SPDX-License-Identifier: Apache-2.0
"""Run mlx_lm.lora with MLX graph compilation disabled.

On this 36 GB M3 Pro, Qwen3.5's compiled training graph grows per sequence
shape and hits Metal OOM after a few iterations; disabling compilation keeps
memory stable (~24 GB) at similar throughput. Usage is identical to
`mlx_lm.lora`, e.g.:

    python training/train_lora.py --model ... --data ... --train ...
"""

import sys

import mlx.core as mx

mx.disable_compile()
from mlx_lm.lora import main  # noqa: E402

raise SystemExit(main())
