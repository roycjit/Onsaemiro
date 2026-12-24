# Spike: Splash and Mirai as Companion engines

> Status: planned, not started. Run only after Companion is green on oMLX.
> Date: 16 December 2026.

## Question

Can Companion move from oMLX to Splash or Mirai without losing filing quality
or Ask latency, and with less memory/energy use on the 36 GB M3 Pro?

The decision is evidence from Companion's own tasks, not vendor benchmarks:
one filing prompt, one German Ask, one English Ask, measured on the same Mac.
A candidate only replaces oMLX if it returns the same JSON schema, files
correctly, answers from Memories, and does not keep a large model resident
when idle.

## What stays fixed

- Companion's API, Library layout, prompts, and slow tests do not change.
- All calls stay on loopback; no cloud.
- One model server at a time: oMLX on `8080`, Splash on `8000`, Mirai on `8001`.
- Stop the candidate and confirm memory is released after each run.
- Use the same prompts and the same 9B/oMLX baseline for every comparison.

## Splash spike

Splash does not serve Qwen3.5 9B, so this is also a model-choice spike.
Candidates, from most memory-frugal to highest quality:

| Candidate | Why | Watch |
| --- | --- | --- |
| `Inkling-2-Mini-4bit` | Smallest supported Splash family; vision-capable; likely best idle memory | Quality on German filing and Ask |
| `Qwen3.8-27B-4bit` | Strong dense model; likely best answer quality | ~15 GiB weights + draft; reload and memory pressure |
| `Qwen3.6-35B-A3B` GGUF | MoE; high throughput | Larger resident memory; overkill for filing |

Recommended first try: **Inkling-2-Mini-4bit**. It is the only Splash model that
has a chance of fitting Companion's always-available role on a 36 GB Mac
without displacing everything else. If its filing quality is poor, try
Qwen3.8-27B-4bit as the quality reference.

Serve command:

```sh
splash serve \
  --model mlx-community/Inkling-2-Mini-4bit \
  --port 8000 \
  --host 127.0.0.1 \
  --max-memory 24G \
  --max-context 64K \
  --language-only \
  --gpu-share 75 \
  --idle-release 10m \
  --max-cache-disk-writes 25G
```

Measure:

1. `curl http://127.0.0.1:8000/v1/models` and one chat completion.
2. Run Companion's filing schema against the three slow-test captures (English,
   German, mixed) with `COMPANION_LLM_API=openai`,
   `COMPANION_API_URL=http://127.0.0.1:8000/v1`, and the Splash model id.
3. Run the reusable-prefix Ask test in English and German.
4. Record: resident memory after load and after `--idle-release`; first-token
   time cold and warm; filing time; answer quality; fan/power notes.
5. Confirm `/v1/models` and JSON-schema `response_format` work.

Decide: best Splash model for Companion, or "none yet".

## Mirai spike

Run the same task with Mirai's Qwen3.5 9B checkpoint:

```sh
mirai server --model trymirai/Qwen3.5-9B-M --host 127.0.0.1 --port 8001
```

This is the closest apples-to-apples comparison with the oMLX baseline. Also
check `trymirai/Qwen3.5-9B-Mirai-Dash` if it is available and fits the task.

Measure:

1. Whether `response_format: json_schema` is accepted; if not, whether the
   `json_object` fallback still produces valid filing JSON.
2. Filing quality and language handling on the same three captures.
3. English and German Ask answers from the same Memories.
4. Resident memory and whether it releases after idle; if it does not, measure
   a stop/start wrapper as the fallback.
5. Compare all numbers against oMLX `Qwen3.5-9B-4bit`.

Decide: can Mirai replace oMLX for Companion, or is it only a coding-agent
engine? Record the result in `docs/spikes/`.

## Baseline (oMLX)

Record these before the spikes:

- Model: `Qwen3.5-9B-4bit` on oMLX `127.0.0.1:8080`.
- Resident memory when loaded.
- Filing time and Ask first-token time.
- Quality on the three filing captures and both Ask languages.

## Acceptance criteria

A replacement engine must:

- return valid Companion filing JSON without manual repair;
- pass the English/German/mixed filing captures;
- answer the same Ask questions from Memories in the question's language;
- stay within the prototype's timing targets (about 45 s filing, about 10 s
  first spoken answer, seconds for follow-ups);
- release or cap memory when idle, or be stopped by a wrapper;
- keep all traffic on the Mac.
