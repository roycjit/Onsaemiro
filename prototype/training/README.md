# Stage B: task-specific LoRA for filing

This directory holds the Stage B pipeline for closing the residual
`Qwen3.5-9B-4bit` filing gap without changing the runtime model family.
All training data is **synthetic only**, generated through OpenRouter with
DeepSeek V4.1 Flash 1214; no Onsaemiro Library content and no golden/dev cases
enter training.

Design notes and Stage A results are kept outside the public repository; this
README and `prototype/evals/CALIBRATION.md` describe the reproducible pipeline.

## 1. Generate a disjoint training split

```sh
cd prototype
export OPENROUTER_API_KEY=...
.venv/bin/python training/generate_filing_data.py \
  --batches 16 --batch-size 12 --workers 4 --teacher-workers 6
```

Outputs under `evals/training/filing/`:

- `train.jsonl`, `valid.jsonl`, `test.jsonl` — MLX-LM chat format:
  `{"messages": [system, user, assistant]}` where the system/user text is
  Onsaemiro's exact filing prompt and the assistant text is canonical
  Onsaemiro `Filing` JSON.
- `summary.json` — generation/filter/split counts and slice coverage.

The script:
1. authors synthetic `FilingCase` labels with
   `evals/DATASET_GENERATION_PROMPT.md` (fixed starter Spaces);
2. asks DeepSeek, using Onsaemiro's exact `FILING_SYSTEM` prompt, to produce
   the `Filing` JSON for each capture;
3. keeps only outputs that pass Onsaemiro's deterministic contract scorer
   against the labels, then deduplicates and excludes any text overlapping
   the frozen golden or dev sets.

## 2. Feasibility checks (done)

MLX-LM is installed in `prototype/.venv` and verified on this 36 GB M3 Pro:

- local base model: `~/.omlx/models/mlx-community/Qwen3.5-9B-4bit`
- `mx.disable_compile()` is required on this 36 GB Mac before `mlx_lm.lora`:
  with MLX graph compilation enabled, the compiled graph grows per sequence
  shape and hits Metal OOM after a few iterations (peak ~33–35 GB).
  `training/train_lora.py` is a thin wrapper that disables compilation;
  memory stays stable (~24 GB) and 4-layer Qwen3.5-9B LoRA runs without OOM.
- `mlx_lm.lora` loads the model, trains a LoRA adapter (4 layers/rank 8 =
  ~2.7M trainable params; 16 layers = ~10.8M), and writes
  `adapters.safetensors`.
- `mlx_lm.generate --adapter-path ...` loads the adapter for generation
- `mlx_lm.fuse` merges a quantized 4-bit model + adapter into a standalone
  local model directory

Before a long training run, stop oMLX if memory pressure appears
(`~/.omlx/bin/omlx stop --timeout 15`; restart with
`~/.omlx/bin/omlx start --timeout 60` when done). Training does not need the
oMLX server.

## 3. Train the filing LoRA

Run from `prototype/` (adjust `--iters` after checking the generated split
size and one-epoch timing):

```sh
.venv/bin/python training/train_lora.py \
  --model "$HOME/.omlx/models/mlx-community/Qwen3.5-9B-4bit" \
  --data evals/training/filing \
  --train \
  --fine-tune-type lora \
  --num-layers 4 \
  --batch-size 1 \
  --grad-accumulation-steps 1 \
  --iters 100 \
  --learning-rate 3e-5 \
  --max-seq-length 1600 \
  --mask-prompt \
  --grad-checkpoint \
  --adapter-path training/adapters/filing-9b-lora \
  --steps-per-report 10 --steps-per-eval 999 --save-every 25 --val-batches 0
```

Notes:
- **Use `training/train_lora.py`, not `.venv/bin/mlx_lm.lora` directly**:
  compiling the training graph hits Metal OOM on this Mac after a few
  iterations; the wrapper calls `mx.disable_compile()` first.
- `--mask-prompt` trains only on the assistant JSON, not on the long system
  prompt.
- `--grad-checkpoint` reduces memory; `--max-seq-length 1600` fits the
  current compressed filing prompt (~850 tokens including Spaces) plus target
  JSON (~1,080 tokens total).
- `--val-batches 0` skips inline validation (evaluation is done through the
  eval runner after training); it avoids extra memory during training.
- One epoch over the current 100-example train split is 100 iterations.
- Save to `training/adapters/filing-9b-lora` (git-ignored).
- A `Qwen3.5-4B-4bit` base is also available under
  `~/.omlx/models/mlx-community/Qwen3.5-4B-4bit` as a faster fallback; its
  base dev filing strict pass is 58.3% before LoRA.

### Final option-1 test (17 Dec) — closed, not promoted

Option 1 was tested thoroughly across data size, capacity, learning rate and
validation supervision; all runs used `training/train_lora.py` (MLX compile
disabled), mask-prompt, gradient checkpointing, and oMLX stopped. Adapters
were fused into temporary oMLX models, evaluated on dev filing, then removed.

| Run | Training | Dev strict | Mean score | Judge mean |
| --- | --- | ---: | ---: | ---: |
| Qwen3.5-9B base (restored Stage A prompt) | none | **83.3%** | **0.966** | **0.963** |
| v1 | 100 ex, 2L rank8, lr 5e-5, 40 it | 58.3% | 0.910 | 0.902 |
| v2 | 100 ex, 2L rank8, lr 1e-5, 30 it | 66.7% | 0.923 | 0.907 |
| v2b | 100 ex, 2L rank8, lr 5e-6, +70 it | 58.3% | 0.923 | 0.917 |
| thorough - ckpt 10 | **324 ex (272 train)**, 4L rank16, lr 1e-5, 10 it | 66.7% | 0.928 | 0.919 |
| thorough - ckpt 25 | same, 25 it; val loss 0.349→0.063 | 58.3% | 0.921 | 0.913 |

Conclusion: even with 3.2× more data, validation monitoring, rank 16 and 4
LoRA layers, checkpoints that lower validation loss consistently **degrade**
dev filing versus base. LoRA adapters likely memorise teacher JSON/style from
a small narrow set and drift the taxonomy rules; local Qwen3.5 MLX training
is also slow (~13–15 s/iter) and GPU-hang prone. **Option 1 is closed as not
the way; no adapter is used.** The winning local configuration is base
Qwen3.5-9B-4bit + Stage A prompts + the narrow Stage A2 filing guardrails
(`onsaemiro/filing_guard.py`: deterministic anaphora/duplicate merge,
compound-To-do split, conditional mixed-language repair).

## 4. Evaluate the adapter

Run the adapter through `mlx_lm.server` on a separate port so the frozen eval
harness can call it like any other OpenAI-compatible endpoint:

```sh
.venv/bin/mlx_lm.server \
  --model "$HOME/.omlx/models/mlx-community/Qwen3.5-9B-4bit" \
  --adapter-path training/adapters/filing-9b-lora \
  --host 127.0.0.1 --port 8090
```

Then from another terminal:

```sh
export OPENROUTER_API_KEY=...
.venv/bin/python -m evals run \
  --model mlx-lm \
  --api-url http://127.0.0.1:8090/v1 \
  --golden evals/dev \
  --suite filing_text \
  --judge-model anthropic/claude-sonnet-5.5 \
  --judge-api-url https://openrouter.ai/api/v1 \
  --out evals/results/mlx-lora-filing-dev.json \
  --note "Stage B LoRA on Qwen3.5-9B-4bit; synthetic dev-1.0"
```

Only after the dev filing result reaches target (≥95% strict, no residual
language/segmentation failures) run the frozen golden v1.0.4 once for
confirmation.

## 5. Deployment path check

`mlx_lm.fuse` produces a standalone merged model directory. Place/copy it
under `~/.omlx/models/<name>` (oMLX scans `~/.omlx/models`), restart oMLX,
confirm `/v1/models` lists it, and run one case through the eval CLI before
wiring it into Onsaemiro. Keep the original
`Qwen3.5-9B-4bit` model available as fallback.

Do not commit adapter weights or fused model directories.
