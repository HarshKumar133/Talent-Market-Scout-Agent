# Talent Market Scout

A LangGraph and LangChain agent turns a role and location into a hiring brief.
Review the search plan, inspect the graph, trace aggregate findings to individual
ads and export Markdown or JSON. The browser and CLI share the same Python graph.

[Engineering note](WRITEUP.md) · [Captioned walkthrough](Talent-Scout-Walkthrough.mp4) · [Recording script](DEMO_SCRIPT.md) · [Mobile view](shots/mobile-390x844.png)

![Offline workspace with the clear request loaded](shots/desktop-1440x900.png)

## Quick start

Use Python 3.11+ (tested on 3.12) and Node 22 with npm. Run from the project root.
Installation downloads packages. After building, the demo runs locally without internet.

```sh
python3.12 -m venv .scout
source .scout/bin/activate
python -m pip install -r requirements-dev.txt
npm ci --prefix frontend
npm run build --prefix frontend
python -m uvicorn scout.api:app --host 127.0.0.1 --port 8000
```

Open [the console](http://127.0.0.1:8000). **Load Ambiguous Demo** starts the real
graph with synthetic postings. Answer Software Engineer and Austin, Texas, review
the plan, then select **Resume Graph**. The chart, evidence and exports reflect the
last completed brief. **Test run** always uses fixtures. **Run live** always uses
the configured providers. Enter uses the mode in the header. Settings can disable
plan approval or change batch size. Memory saves defaults per browser profile
for the lifetime of the server process. Runs keeps the last 15 runs in the current tab.

The two offline examples are **synthetic**. Use them to check routing and arithmetic,
never as market estimates. [Bangalore](samples/01_clear_data_analyst_bangalore/brief.md)
skips both pauses. [Texas](samples/02_ambiguous_engineer_texas/brief.md) records both
pauses and the [answers](samples/02_ambiguous_engineer_texas/clarification_qa.json).
Each trace contains the query history, per-ad evidence and merged statistics.

### Live samples from 13 December 2026

Open **Runs** to inspect these saved Adzuna searches without sending another
request. Each includes the Gemini-assisted brief, source links, posting-level
evidence, queries and validation history. Both searches expanded to 100 km and
90 days. Both missed the target of 100 ads, so confidence is low. The traces
retain the initial synthesis warning and the successful retry on the same ads.

| Search | Ads analysed | Comparable pay | Result |
| --- | ---: | ---: | --- |
| [Data Analyst, Bangalore](samples/live_bangalore/brief.md) · [evidence](samples/live_bangalore/trace.json) | 39 | 4 | Band withheld |
| [Software Engineer, Austin](samples/live_austin/brief.md) · [clarification](samples/live_austin/clarification_qa.json) · [evidence](samples/live_austin/trace.json) | 47 | 19 | USD 149,650–174,800 annual middle 50% |

The Austin sample includes a provider-reported USD 20,800 annual figure. The
brief flags values beyond 1.5 interquartile ranges from either quartile and
retains them. These snapshots describe the returned ads, including nearby
locations and a range of seniorities. Source links may expire.

## CLI

```sh
python -m scout.cli --demo --no-approval "Data Analyst, Bangalore"
python -m scout.cli --demo "Engineer, Texas" --out runs/texas
python -m scout.cli --samples
python -m scout.cli "Senior Data Analyst in Bangalore, hybrid, INR"
```

The final command uses live providers. Omit the request to enter it interactively.
Press Enter to accept the proposed plan or enter a JSON patch such as
`{"target_postings":60,"date_range_days":21}`. Exports default to
`runs/<thread_id>/`. The samples flag regenerates both fixture folders.

## Live configuration

Copy `.env.example` to `.env`, set the keys below and restart the process.
Keep secrets server-side. Only live mode sends requests and ad excerpts to providers.
The jobs source is the [Adzuna search API](https://developer.adzuna.com/docs/search).
The publisher strip is illustrative. No other job platforms are queried.

| Variable | Purpose |
| --- | --- |
| ADZUNA_APP_ID, ADZUNA_APP_KEY | [Adzuna credentials](https://developer.adzuna.com/) for job search |
| SCOUT_MODEL | Provider and model, e.g. `google_genai:gemini-3.1-flash-lite`, `openai:gpt-4.1-mini`, `anthropic:claude-sonnet-4-5` |
| GOOGLE_API_KEY | One Gemini key or a comma-separated list in priority order. Also accepts `GEMINI_API_KEY` if `GOOGLE_API_KEY` is empty. |
| OPENAI_API_KEY, ANTHROPIC_API_KEY | Set the corresponding key if using either provider |
| SCOUT_FALLBACK_MODEL | Optional secondary provider and model in the same format |
| SCOUT_FX | Optional JSON object of units per USD, including source and target rates. USD defaults to 1. Use current positive rates. |
| SCOUT_REPO_URL | Optional public GitHub URL for the footer. When unset the footer explains the local workspace. |

Choose models available to your account with tool calling and structured output.
The graph attempts each structured response twice per model. A bad response falls
back to deterministic extraction or synthesis and adds a warning. Invalid tool
choices fall back to the first approved query. Live failures never substitute demo ads.
Missing credentials return HTTP 503 before any jobs fetch. Live runs can incur charges.

### Gemini key failover

Set `SCOUT_MODEL=google_genai:gemini-3.1-flash-lite` and provide your authorised
keys in one server-side variable, for example `GOOGLE_API_KEY=first,second,third`.
Restart the server after changing keys. On Vercel, use private environment
variables and redeploy. Never use a `VITE_` prefix for credentials.

Scout uses the current key until a Gemini rate limit (429 or RESOURCE_EXHAUSTED).
It retries the same model operation on the next available key, skipping duplicates
and keys in cooldown. Cooldown follows Google’s retry hints or defaults to 60 seconds.
Each key gets at most one attempt per rotation. Once all keys are cooling down,
Scout tries the configured fallback model or continues with deterministic processing.
Authentication failures and validation errors do not rotate keys. Workers share
cooldowns within one server process. Separate serverless instances have separate state.
[Gemini quotas apply per project](https://ai.google.dev/gemini-api/docs/rate-limits),
so keys on the same project share the same limits.

## How to read a brief

- Intake preserves the original request. Clear requests skip clarification. A broad
  occupation or geography triggers a single question round. Vague replies get
  documented defaults for missing fields. An unrecognised location requires a
  supported replacement before any job search. The plan defaults to 30 days,
  20 km and 100 ads.
- Each round allows up to six tool calls, 50 ads per page. Timeouts, 429 and 5xx
  responses get at most two transport retries with 0.5 and 1 second delays.
  Titles must contain the terms of a planned variant. Deduplication uses source ID,
  canonical URL or normalised employer/title/place. If below target, expand up
  to twice by adding titles, 40 km and 30 days per round, capped at 200 km and 180 days.
- Send dispatches batches of 10–50 ads (default 48, up to four simultaneous workers).
  The model sees bounded snippets. Evidence stores a set of canonical skills per ad.
  Postgres, JS and K8s merge into PostgreSQL, JavaScript and Kubernetes.
- Numeric Adzuna pay is treated as annual when flagged as unpredicted. Explicit
  pay in the ad description or title can supply pay when fields are absent or
  predicted. Scout recognises ₹, Rs, INR, Indian digit grouping, K, lakh/lac,
  LPA, crore/Cr, p.a. and p.m. One lakh is 100,000 and one crore is 10,000,000.
  LPA implies annual pay. CTC with lakh/crore units or a six-digit INR figure
  is treated as annual total compensation and may include variable pay. Use range
  midpoints, 2,080 hours, 260 days, 52 weeks or 12 months per year. Convert by
  target rate divided by source rate. Demo FX values are illustrative constants.
  Without a reliable period or conversion, exclude the figure from percentiles.
  Disclosure uses all detected disclosures divided by all unique relevant ads.
  The brief reports numerator and denominator. Analytics also shows usable count.
  Withhold all percentiles and the pay band until at least **10 distinct ads**
  and **10% of the analysed sample** have comparable pay. This heuristic limits
  sensitivity to individual salaries and sparse disclosure. It cannot remove
  selection bias. Interpolate sorted values at index `(n - 1) × percentile / 100`.
- Demand consistency is the share of dated ads. Skill consistency is the share
  mentioning that skill. Pay consistency is the smaller of comparable coverage
  and `1 / (1 + IQR / median)`, so wide dispersion reduces confidence.

| Tag | Supporting ads | Consistency |
| --- | ---: | ---: |
| High | ≥50 | ≥60% |
| Medium | ≥15 | ≥30%, below High |
| Low | Otherwise | Also forced if the target is missed |

Apply the strongest tier satisfying both columns. The cutoffs keep small samples
and isolated mentions from driving confident recommendations. They are heuristics.
Each deduplicated ad votes for the longest complete planned title phrase it
contains after normalising case and punctuation. Ties follow plan order. With
zero matches, the requested title is marked provisional. Search terms influence
these counts, so compare the alternatives in Analytics before deciding.

Outlook uses posting activity as a proxy for competition. Treat **Competitive**
as uncertain below the search target or 15 ads, below 80% dated ads, below five
named employers or with a search window under 14 days. Otherwise compare the
share of dated ads aged 0–7 days with an even flow over the search window
(`8 / days`, since age zero is included).

- **Hard to fill** requires at least 50 recent ads from five or more named
  employers, at least 40% recent and at least 1.5 times that even-flow share.
- **Favourable** requires a recent share below both 15% and 0.6 times the
  even-flow share.
- **Competitive** covers other combinations. Date-sorted results can favour
  recent ads. The search measures neither available candidates nor time to fill.

## HTTP and deployment

See [local API docs](http://127.0.0.1:8000/docs) and [OpenAPI](http://127.0.0.1:8000/openapi.json).

```sh
curl -s http://127.0.0.1:8000/api/runs -H 'Content-Type: application/json' \
  -d '{"raw_request":"Engineer, Texas","mode":"demo","user_id":"demo-user"}'
```

POST to `/api/runs/{thread_id}/resume` with
`{"answers":{"role":"Software Engineer","location":"Austin, Texas"}}`, then
`{"plan": ...}` using the full plan from the interrupt. GET the same run without
`/resume` for its state, brief and trace. An optional UUID ticket on the POST
enables temporary reads at `/api/progress/{ticket}`. GET and PUT
`/api/preferences/{user_id}` manage currency, salary_period and work_mode.
GET `/api/samples` reads the two demos. Add `?include_live=true` to include the saved Adzuna searches.

```sh
docker build -t talent-scout:local .
docker run --rm -p 127.0.0.1:8000:8000 talent-scout:local
# For a configured live instance, replace the preceding run command with
docker run --rm --env-file .env -p 127.0.0.1:8000:8000 talent-scout:local
```

Deploy the image as a single worker listening on 8000. Supply credentials at runtime.
Use GET /api/config for health checks. Keep it private unless you add authentication,
request budgets, HTTPS and retention controls. Runs and preferences are in process
and disappear on restart. Anyone with network access can start a run. Use an
authenticated persistent store and shared checkpointer before scaling out.

### Vercel

Select the repository root and the FastAPI preset. Leave Build Command, Install
Command and Output Directory overrides unset. Vercel loads `scout.api:app` and
runs the Vite build declared in `pyproject.toml`. Keep its dependency pins in
sync with `requirements.txt`. Check `/`, `/api/samples` and `/docs` after deploy.

The offline demo needs no credentials. Keep paid keys off public, unauthenticated
deployments. MemorySaver and InMemoryStore belong to one process. A cold start or
a request routed to another instance can lose paused runs and preferences.
Use shared storage for reliable multi-request sessions.

## Verification

```sh
python -m pytest -q
ruff check scout tests scripts
npm run build --prefix frontend
python -m playwright install chromium
# With the server running in another terminal
python scripts/verify_ui.py
```

For installed Google Chrome use `CHROME_CHANNEL=chrome python scripts/verify_ui.py`.
The check rejects external requests, verifies interactions and writes [desktop](shots/desktop-1440x900.png),
[full-page](shots/full-page-1440.png) and [mobile](shots/mobile-390x844.png) captures.
Local assets include original illustrated plates and Fontsource Latin variable
fonts with their licences. Icons are from Lucide.

## Limits

Coverage depends on Adzuna, title wording and search filters. The supported markets
are US, India, UK, Canada, Australia, France, Germany and the Netherlands. The
offline parser recognises common cities and regions. Include a supported country
for unfamiliar cities. Unsupported or conflicting markets pause for correction.
The city list is not a geocoder, so verify ambiguous place names at approval.
The fixtures illustrate two technical profiles and do not model other occupations.
Location expansion can mix distinct markets. Missing and predicted salaries,
snippet truncation, atypical pay notation, skill ambiguity and collapsed duplicate
vacancies affect estimates. Inspect the evidence before sharing a live recommendation.

