# agent-blueprints

Runnable building blocks for taking an inference API to developers: find the users who are getting
value, unblock the ones who are stuck, and give everyone a working agent to start from.

| Blueprint | What it does |
|---|---|
| [`gtm`](#gtm-product-signals-to-qualified-leads) | Reads product events (PostHog or a file), scores every signup, explains why activation failed, flags accounts ready for dedicated capacity, drafts a specific first message and syncs qualified leads to HubSpot. |
| [`support_router`](#support_router-a-multi-model-support-agent) | A support agent over your Markdown docs that sends easy questions to a cheap model and hard ones to a strong model, hands off when the docs don't cover it, and logs usage for an activation report. |

Both talk to any OpenAI-compatible provider through the OpenAI SDK: Groq, OpenRouter or
Hugging Face Inference Providers. Only the base URL, key and model ids change (`blueprints/providers.py`).

## Quickstart

```bash
git clone https://github.com/faiz7077/agent-blueprints.git
cd agent-blueprints
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -q          # 16 tests, no keys or network needed
```

## gtm: product signals to qualified leads

Try it on seeded demo data, no accounts needed:

```bash
.venv/bin/python -m gtm demo-data                      # 120 synthetic signups over 14 days
.venv/bin/python -m gtm run --events data/demo-events.jsonl --out out/demo
```

It writes four files to `out/demo/`:

| File | Contents |
|---|---|
| `report.md` | Funnel, accounts per tier, why activation failed, top accounts with the next step |
| `accounts.csv` | One row per person: stage, score, tier, diagnosis, next step |
| `outreach.md` | A short first message for every account that needs a human |
| `hubspot_plan.json` | The exact HubSpot requests a live sync would send (dry run) |

Output from the demo data (seed 7):

```text
Funnel: signed up 120 -> created key 90 (75%) -> first call 75 (62%) -> first success 62 (52%) -> repeat usage 35 (29%)
Tiers:  dedicated_candidate 6, pql 33, stuck 28, nurture 23, inactive 30
Stuck:  15 created a key and never called the API; 7 got 401 (key missing); 6 got 404 (wrong model id)
```

### How accounts are scored

Each person gets a funnel stage (`signed_up`, `key_created`, `first_call`, `first_success`,
`repeat_usage` = successful calls on 3 or more days) and a 0-100 score from the stage, active days,
token volume, pricing or dedicated-endpoint page views, a work email and recency. Then one tier:

| Tier | Rule | Next step |
|---|---|---|
| `dedicated_candidate` | Repeat usage and either 1M+ tokens a day over the last week, or 5%+ of calls rate limited on 5+ active days | Founder call to size dedicated capacity on the same API |
| `pql` | First success or more and score 55+ | Discovery call about the workload |
| `stuck` | Key but no call, or calls but no success; the cause is read from the status codes (401 = key, 404 = model id) | A message with the exact fix |
| `nurture` | Succeeded, then went quiet | Ask what they were testing; offer a blueprint |
| `inactive` | Signed up, no key | Leave to onboarding email |

The thresholds are constants at the top of `gtm/scoring.py`, so changing the definition of a
qualified lead is a one-line change that a founder can review.

### Outreach drafts

Drafts are built only from the account row, so they cannot invent a number. `--llm openrouter`
(or `groq`, `huggingface`) rewrites them for tone; a rewrite that drops or changes any number,
model id or HTTP status is thrown away and the original is kept. Tried on 9 drafts with Groq's
`openai/gpt-oss-20b`: all 9 rewrites kept every fact.

### Real data

```bash
export POSTHOG_API_KEY=phx_...  POSTHOG_PROJECT_ID=12345  POSTHOG_HOST=https://us.posthog.com
.venv/bin/python -m gtm run --posthog --days 14 --out out/live          # HubSpot dry run
export HUBSPOT_TOKEN=pat-...    # private app with crm.objects.contacts.write
.venv/bin/python -m gtm run --posthog --days 14 --out out/live --live   # upsert + notes
```

PostHog events are pulled with one HogQL query through the Query API. The expected event names are in
`gtm/events.py`. HubSpot contacts are upserted by email with `hs_lead_status`, and each gets a note with
the tier, the signal, the next step and the draft message. The PostHog and HubSpot clients are tested
against fake HTTP servers (`tests/test_gtm.py`); they have not yet been run against live accounts.

## support_router: a multi-model support agent

```bash
export GROQ_API_KEY=...            # or OPENROUTER_API_KEY with --provider openrouter
.venv/bin/python -m blueprints.support_router ask "How do I install TaskForge?" \
  --docs examples/taskforge-docs --exclude ai-docs-workflow.md --exclude STYLE_GUIDE.md
.venv/bin/python -m blueprints.support_router eval examples/questions.jsonl \
  --docs examples/taskforge-docs --exclude ai-docs-workflow.md --exclude STYLE_GUIDE.md
.venv/bin/python -m blueprints.support_router report usage/<file>.jsonl
```

1. A keyword retriever (no vector database) finds the 4 most relevant doc sections.
2. The cheap model labels the question `simple` or `complex`.
3. Simple questions go to the cheap model; if it can't answer from the docs, the question escalates
   once to the strong model. Complex questions go straight to the strong model.
4. If neither model finds it in the docs, the agent says so and hands off instead of guessing.

Every call and answer is logged as JSONL. `report` turns a log into an activation summary: questions
answered, routes, escalations, tokens and latency per model, and the top error reasons when nothing
succeeded (a missing key, a wrong model id, a rate limit).

### Results on the TaskForge docs (Groq, `gpt-oss-20b` cheap / `gpt-oss-120b` strong)

10 graded questions: 8 answerable, 2 that the docs don't cover and should be handed off.

| Setup | Score | What happened |
|---|---|---|
| All pages | 9/10 | The question about `agreement` retrieved the CLI reference stub instead of the how-to that has the answer, so both models correctly said "not in docs" and handed off. The `--llm` default question was answered from the docs postmortem page, which quotes wrong defaults on purpose. |
| Internal pages excluded (`--exclude`) | 10/10 | 6 questions routed simple, 4 complex; 2 simple questions escalated; 22 model calls, no errors. |

Lesson: keep internal pages (style guides, postmortems) out of a support agent's retrieval; their
wording looks like an answer.

Median time per answer in the second run was 11 s, mostly retry back-off after free-tier rate limits;
in the first run the cheap model's median call took 0.9 s.

## Layout

```text
blueprints/providers.py        OpenAI-compatible providers (Groq, OpenRouter, Hugging Face)
blueprints/usage.py            usage log and activation report
blueprints/support_router/     retriever, routing agent, CLI
gtm/events.py                  event model and seeded demo data
gtm/posthog.py                 HogQL pull from PostHog
gtm/scoring.py                 funnel stage, score, tier, diagnosis
gtm/outreach.py                first-message drafts and fact-checked LLM rewrite
gtm/hubspot.py                 contact upsert and notes (dry run by default)
```

Built with Claude Code.
