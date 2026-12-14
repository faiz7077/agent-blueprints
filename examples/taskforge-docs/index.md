# TaskForge documentation

TaskForge generates, validates and calibrates reinforcement learning (RL) coding tasks. Each task is a
prompt, a golden solution and hidden tests, tuned so that a target model solves it only 10 to 30 percent
of the time. Shipped tasks come out as JSONL, Parquet and runnable RL environments.

## Start here

| If you want to... | Read |
|---|---|
| Run TaskForge for the first time, offline, in about five minutes | [Tutorial: your first run](tutorials/first-run.md) |
| Generate real tasks with a hosted model | [How to run a real calibration](how-to/real-run.md) |
| Check that shipped tasks are fair and well made | [How to review task quality](how-to/review-quality.md) |
| Analyze many runs with SQL | [How to analyze runs with SQL](how-to/analyze-with-sql.md) |
| Understand why the pipeline has so many stages | [The pipeline, stage by stage](explanation/pipeline.md) |
| Understand how untrusted code is run | [Running AI-generated code safely](explanation/sandbox.md) |
| Look up a command or flag | [CLI reference](reference/cli.md) (generated from the code) |
| Find a file a run produced | [Output files](reference/output-files.md) |

## About these docs

- [Style guide](STYLE_GUIDE.md): the rules every page follows.
- [How these docs were written](ai-docs-workflow.md): the AI-assisted workflow, where it went wrong and what changed.
- [Changelog](https://github.com/faiz7077/taskforge/blob/main/CHANGELOG.md): what changed in each version.
