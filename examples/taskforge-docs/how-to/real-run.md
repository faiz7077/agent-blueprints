# How to run a real calibration

Use this guide to generate tasks with a hosted generator model and calibrate them against a target model.

## Before you start

- A Groq API key, saved in a `.env` file in the repository root as `GROQ_API_KEY=...`.
- Optional: Docker running, so attempts run in the locked-down container sandbox. Without Docker, TaskForge
  falls back to a subprocess sandbox, which is fine for development but is not a security boundary.

## Run against a Groq-hosted target

```bash
.venv/bin/python -m taskforge run --llm groq --n 20 --attempts 10 --concurrency 2 --name my-run
```

`--llm groq` is required here: the default backend is `fake`, which never calls a model.
On Groq's free tier, keep `--concurrency` low and leave `--tpm-limit` at its default of `8000`.

## Calibrate against Claude instead

1. Install the Claude extra:

   ```bash
   .venv/bin/pip install -e ".[claude]"
   ```

2. Set `ANTHROPIC_API_KEY`, or sign in with `ant auth login`.
3. Run with a Claude target:

   ```bash
   .venv/bin/python -m taskforge run --llm groq --target-provider claude --target-model claude-opus-5-5 --n 20
   ```

## Check the result

Every run writes `runs/<run>/report.json` with the funnel, rejection reasons, calibration counts, per-task
solve rates, token usage and wall time. See [Output files](../reference/output-files.md).

## Related

- [CLI reference: `run`](../reference/cli.md)
- [The pipeline, stage by stage](../explanation/pipeline.md)
