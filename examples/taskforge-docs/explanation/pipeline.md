# The pipeline, stage by stage

A task is only useful for RL training if it is correct, unambiguous and hard enough to teach the target
model something. Each stage below removes one way a task can fail, and the cheap checks run before the
expensive ones, so invalid tasks never reach the target model.

```
seeds ──► GENERATE ──► VALIDATE ──(fail)──► REPAIR ─┐
          (LLM)        (sandbox)    ◄───────────────┘
                          │ pass
                          ▼
                       DEDUPE ──► EVALUATE ──► CALIBRATE ──────────► EXPORT ──► AUDIT / REVIEW / WAREHOUSE
                                  (target model   ship 10–30%        dataset.jsonl     (LLM fairness judge,
                                   × N attempts,  rewrite / drop     dataset.parquet    human vs AI grading,
                                   in sandbox)        │              envs/<task>/       DuckDB + SQL)
                                      ▲               │
                                      │               ├─ too easy ──► HARDEN  (rewrite against the model's own
                                      │               │                        passing solution; it must now fail)
                                      │               └─ unsolved,  ──► CLARIFY (state the rule the tests check;
                                      │                  near-miss               tests and golden unchanged)
                                      └──────── re-evaluate ◄────────┘
```

## What each stage does

| Stage | File | What happens |
|---|---|---|
| Generate | `generate.py` | A strong model (default `openai/gpt-oss-120b` on Groq) writes a task from a seed topic. Output uses XML-style tags, not JSON, because code inside JSON strings breaks easily. |
| Validate | `validate.py` | Cheap checks first: structure, code compiles, ≥5 tests, no network/process/random/time imports. Then sandbox runs: **golden passes**, the **empty patch** (untouched starter) fails, **mutants** (`return None/True/[]/first arg…`) fail, and the result is **deterministic**. |
| Repair | `generate.py` | A failed task goes back to the generator with the exact failure reason, which raises yield. |
| Dedupe | `metrics.py` | Jaccard similarity over word 5-grams of the prompt. |
| Evaluate | `evaluate.py` | The **target model** (default `openai/gpt-oss-20b`) attempts each task N times; each attempt runs in the sandbox. |
| Calibrate | `metrics.py` | Solve rate, unbiased **pass@k**, a **Wilson 95% interval**, then a label: `ship` (10–30%), `rewrite_harder` / `rewrite_easier`, `drop_unsolved` (0%), `drop_too_easy` (≥80%). |
| Clarify | `generate.py` + `pipeline.py` | An **unsolved** task whose attempts nearly pass (≥60% of tests) while failing the **same test** in most attempts usually has a rule its prompt never states. The generator rewrites **only the prompt** to state that rule (tests and golden solution unchanged, no algorithm hints); the clarified task is re-validated and re-evaluated. Lineage: `clarified_from` / `clarified_into`. |
| Harden | `generate.py` + `pipeline.py` | Tasks that are too easy (`rewrite_harder`, `drop_too_easy`) go back to the generator **with one of the target model's passing solutions** and an instruction to add explicitly stated rules that break it. The new version must pass full validation, and **the old passing solution must now fail** (a free sandbox check before any model calls). Then it's re-evaluated and re-calibrated, for up to `--max-harden` rounds. A hardened task that fails validation, or that the old solution still passes, goes back for repair (up to `--max-repairs`) instead of being discarded. Lineage is recorded in `hardened_from` / `hardened_into`. |
| Export | `export.py` | `all_tasks.jsonl` (full audit trail, including rejects and reasons), `dataset.jsonl`, `dataset.parquet` (zstd), and one runnable environment per shipped task. |

## Why the funnel is ordered this way

Static checks cost nothing, sandbox checks are cheap, and target-model attempts are expensive. Ordering the
stages from cheapest to most expensive means most rejected tasks cost almost nothing. In a real Groq run
(`groq-v3-n20`), the validator recorded 13 golden-solution failures (counting repair and harden attempts,
so it is not a count of distinct tasks). Each was caught in the sandbox before any target-model call.

## Performance and cost

- **asyncio everywhere**: LLM calls and sandbox runs overlap; separate semaphores cap in-flight
  API calls (rate limits) and concurrent sandboxes (CPU).
- **Tokens-per-minute budget** (`--tpm-limit`, default 8000 for Groq's free tier): Groq counts prompt + requested completion against the limit, so each request shrinks its completion allowance to fit instead of being refused with HTTP 413.
- **Retries** with exponential backoff, jitter and `Retry-After` for 429/5xx.
- **Content-addressed disk cache** (`.cache/llm`): re-running a batch costs nothing and gives
  identical results. Each solver attempt has its own cache key, so N samples stay independent.
- **Funnel ordering**: static checks (free) → sandbox checks (cheap) → target-model runs (expensive).
  Invalid tasks never reach the expensive stage.

## Scaling to thousands of tasks

- Replace in-process `asyncio.gather` with a **work queue** (Redis/SQS + workers), with checkpointing per stage.
- A **pool of warm containers** (or Firecracker/gVisor) instead of `docker run` per attempt.
- **MinHash-LSH or embedding** dedupe (pgvector) instead of O(n²) Jaccard; add a **contamination check** against public datasets.
- Use **more attempts** for tasks near the band edges: with n=5, a 20% solve rate has a 95% interval of roughly 4–62%.
- **LLM-as-judge / rubric** checks for prompt clarity and "every test follows from the prompt", then **human review** of shipped tasks.

## Known limitations

- Tests run in the same process as the solution, so a determined solution could monkeypatch the tests.
  Mitigation: hidden tests, mutation checks and human review. A stricter runner would run tests in a separate process over RPC.
- `drop_unsolved` may hide good, very hard tasks; in a real pipeline they go to human review instead of being discarded.
