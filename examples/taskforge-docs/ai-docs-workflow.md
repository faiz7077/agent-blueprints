# How these docs were written

These docs were written with an AI coding assistant ([Claude Code](https://claude.com/claude-code)) and
checked by a person against the code. This page records the workflow, where it went wrong, and what changed
because of it. The original AI draft is kept unchanged in
[`docs/_workflow/v0-cli-reference-from-readme-only.md`](https://github.com/faiz7077/taskforge/blob/main/docs/_workflow/v0-cli-reference-from-readme-only.md).

## Workflow

1. **Choose the page type first** (tutorial, how-to, explanation or reference; see the
   [style guide](STYLE_GUIDE.md)), and give the AI only the context that page needs.
2. **Draft with AI**, then restructure: one page per reader goal, one content type per page.
3. **Verify every factual statement** against its source of truth: the code, `--help` output, or a real
   run's `report.json`. Run every command in a tutorial and paste the real output.
4. **Automate the checks that failed**, so the same mistake can't come back (below).

## What went wrong, and what changed

### 1. The CLI reference: confident, tidy and mostly wrong

The first draft of the CLI reference was written with the README as the only context. It read well and
looked complete. Checked against `taskforge/cli.py`, it was not:

| Flag | AI draft said | Code says | Why the draft was wrong |
|---|---|---|---|
| `--llm` | `groq` | `fake` | Guessed. The most important error: the real default never calls a paid API. |
| `--n` | `20` | `8` | Copied from a README usage example. |
| `--concurrency` | `2` | `4` | Copied from a README usage example. |
| `--max-harden` | `1` | `2` | Invented: the README never states it. |
| `--max-repairs` | `1` | `2` | Invented: the README never states it. |

The draft also left out 12 of the 22 real options of `run` (for example `--target-effort`, `--no-clarify`, `--band-low`,
`--band-high` and `--timeout`), and said `--sandbox` took `docker|subprocess`, missing the default, `auto`.
Five of the ten defaults it stated were wrong.

**Pattern:** when the context lacks a fact, the model fills the gap with the nearest plausible value, often a
number from an example, and says it with the same confidence as everything else.

**What changed:**

- The CLI reference is no longer written by hand or by AI. `python -m taskforge.docgen` renders
  [`reference/cli.md`](reference/cli.md) from the real argparse parser (`cli.build_parser()`).
- `tests/test_docs.py` fails if that page drifts from the code, if a page links to a missing page, or if a
  page mentions a `taskforge` command that doesn't exist. The docs CI runs it on every push.
- The style guide gained two rules: never copy an example value as a default, and generate reference
  material from code where possible.

### 2. A run statistic that sounded right

While drafting [the pipeline explanation](explanation/pipeline.md), the draft said "13 of 20 generated tasks
had a golden solution that failed its own tests" in the `groq-v3-n20` run. The report does contain
`golden_fails: 13`, but that run generated only 19 tasks and 11 of them passed validation, so 13 cannot
be a count of distinct tasks: it also counts repair and harden attempts. The sentence now says exactly that.

**What changed:** the style guide rule "numbers about results come only from a real run report, with the run
named" now also means reading what the counter counts, not just its value.

### 3. Counting the errors, by hand, was also wrong

The first version of this page said the draft "left out 13 flags" and got "five of nine" defaults wrong.
Both numbers came from reading the two lists by eye. A short script that compares the draft's flags with
`build_parser()` gave 12 missing flags and five wrong out of ten. The table above uses the script's numbers.

**What changed:** counts in these docs are computed, not eyeballed.

### 4. The tutorial output

The tutorial's sample output was not written from memory: the run was executed
(`taskforge run --llm fake --n 8 --attempts 10 --sandbox subprocess`) and the summary was pasted from it, and
both `run_tests.sh` commands were run to confirm the `0.0` and `1.0` rewards.

### 5. "Run the tutorial" on a machine that was already set up

The tutorial's commands were run before publishing, but in a checkout whose virtual environment already
existed. The first CI run of the docs workflow, on a clean machine, failed at step 1:
`pip install -e ".[dev]"` stopped with "Multiple top-level packages discovered" because `pyproject.toml`
never said which folder is the package. Every new reader following the README would have hit this.

**What changed:** `pyproject.toml` now declares the build backend and `packages = ["taskforge"]`, the fix was
checked with a fresh clone and a fresh virtual environment, and the docs CI installs from scratch on every
push, so the install step of the tutorial is tested for real.

## Takeaways

- Give the AI the source of truth, not a summary of it. A README is a summary.
- Treat any default, count or limit in an AI draft as unverified until checked.
- When a check fails once, turn it into a test.
- Test the tutorial on a clean machine, not on the one you built it on.
