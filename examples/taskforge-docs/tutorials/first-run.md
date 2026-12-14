# Tutorial: your first run

In this tutorial you install TaskForge, run the whole pipeline offline and open one of the RL environments
it ships. You need Python 3.11 or later and Git. You don't need an API key or Docker.

## 1. Install

```bash
git clone https://github.com/faiz7077/taskforge.git
cd taskforge
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## 2. Check the install

```bash
.venv/bin/python -m pytest -q
```

All tests pass. They run offline.

## 3. Run the pipeline offline

The `fake` backend replays a hand-written bank of tasks instead of calling a model, so this run is free and
gives the same result every time. Two tasks in the bank are deliberately broken, so you can watch the
repair stage fix them.

```bash
.venv/bin/python -m taskforge run --llm fake --n 8 --attempts 10 --sandbox subprocess --name first-run
```

The summary at the end looks like this (from a real run):

```text
=== taskforge run ===
  output       runs/first-run
  funnel       requested 8 -> generated 8 -> valid 8 (repaired 2) -> unique 6 -> shipped 2
  harden       attempted 3 -> valid & harder 1 -> shipped 1
  rejections   {'duplicate': 2, 'not_harder': 2}
  calibration  {'rewrite_harder': 1, 'drop_unsolved': 2, 'drop_too_easy': 2, 'ship': 2}
     wrap_text              string-parsing-6cffae4c54    solve 0.3   ship
     lru_trace_ttl          string-parsing-2ffdcdbc31    solve 0.2   ship  (hardened from string-parsing-05917bb352)
  ...
  yield        25% of requested tasks shipped, in 2.9s
```

Read it from the top:

- **funnel**: eight tasks were requested. Two failed validation and were repaired, two were duplicates, and
  two were shipped.
- **calibration**: each task gets a label from its solve rate. Only tasks inside the 10 to 30 percent band
  are labeled `ship`.
- **harden**: `lru_trace` was too easy (solve rate 0.9), so the pipeline rewrote it into `lru_trace_ttl`,
  which the model now solves only 20 percent of the time.

## 4. Open a shipped environment

Each shipped task is a self-contained RL environment. Run its tests against the untouched starter code:

```bash
runs/first-run/envs/string-parsing-6cffae4c54/run_tests.sh
```

Every test errors with `NotImplementedError`, and the reward is `0.0`. Now run the same tests against the
golden solution:

```bash
runs/first-run/envs/string-parsing-6cffae4c54/run_tests.sh \
  runs/first-run/envs/string-parsing-6cffae4c54/solution/solution.py
```

Every test passes, and the reward is `1.0`:

```json
{"results": {"test_bad_width": "pass", "test_basic": "pass", "...": "pass"}, "reward": 1.0}
```

## Next steps

- Generate real tasks with a hosted model: [How to run a real calibration](../how-to/real-run.md).
- See every flag `run` accepts: [CLI reference](../reference/cli.md).
