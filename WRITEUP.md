# Talent Market Scout · Engineering note

## A graph with two decisions

Each search gets a UUID. Intake keeps raw_request for audit, user_id for preferences and
mode to isolate fixtures. It snapshots preferences, parses role, location, country,
seniority, work_mode and currency, then routes on is_clear. Missing or broad fields
produce clarifying_questions. The graph records clarifying_answers and turns unresolved
ambiguity into explicit assumptions after one round. Unsupported locations stay
paused until a supported location is supplied. Plan edits recheck the country
and update the default reporting currency.

plan_search builds search_plan with equivalent titles, market, radius, days and target.
enable_plan_approval controls a second pause. plan_approved records actual sign-off.
A LangChain model selects queries and pages through a bound Adzuna tool. We validate
arguments against the plan. search_history preserves each attempt, raw_postings keep
provider evidence and deduped_postings retain relevant unique ads. Below target, broaden_search
widens the plan and increments retry_count up to twice. api_warnings surface degraded results.

dispatch_batches partitions by batch_size. Send gives each worker only its posting_batches
slice. An additive reducer collects batch_analyses. Workers verify model-extracted quotes
and skill mentions against source text. merged_analysis computes percentiles over individual
annual midpoints once ten ads and 10% coverage are available. A title vote
goes to the longest planned phrase in each ad. Posting dates, employer counts
and search scope determine how strongly the brief interprets recent demand. Structured synthesis locks evidence counts
and confidence, retries invalid output and can fall back to a validated deterministic brief.
brief_markdown renders that same object. node_trace records timing, branch outcomes and counts.

## Pause and resume

interrupt() checkpoints the question or editable plan. Command(resume=value) uses the
same thread_id, replaying the interrupted node from its start. The pause comes before
side effects. MemorySaver isolates searches while InMemoryStore indexes preferences by
user across threads. Both live in one process and reset on restart.

## What can go wrong

A posting is a demand signal. It cannot measure candidate supply. Missing salaries bias
quartiles, short descriptions hide skills and inferred rates can be wrong. A company/title/place
fingerprint can collapse separate vacancies. Equivalent titles may drift into adjacent roles,
and geographic expansion changes the population. A single provider skews coverage. An exact
text match still cannot distinguish a required skill from a passing reference.

## Next iteration

Evaluate retrieval and extraction on manually labelled ads across markets. Calibrate
outlook against observed time-to-fill. Add dated exchange rates, authenticated tenancy,
per-user budgets and persistent PostgreSQL checkpoints with retention limits.

