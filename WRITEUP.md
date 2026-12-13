# Talent Market Scout Agent

Scout turns a role and location into a hiring brief. Recruiters can trace the recommended title, skills and pay range back to the job ads behind them.

## Architecture

FastAPI and the command line share one [LangGraph workflow](scout/graph.py). Scout uses Gemini through LangChain to interpret the request and select Adzuna queries. Scout checks each query against the search plan, filters for relevant titles and removes duplicates. If results fall short, it broadens the search up to twice.

LangGraph’s `Send` distributes batches of up to 50 ads across parallel workers. Workers check extracted skills and salary quotes against each ad. Python then pools individual annual pay figures across batches to calculate percentiles. Each ad gets one vote for its longest matching title phrase. Scout validates the model’s final brief against those results before exporting JSON and Markdown.

## Human-in-the-loop

**Clarify the request.** “Engineer, Texas” could describe several professions and markets. Scout paused to ask for a specialty and city. The [saved answers](samples/live_austin/clarification_qa.json) narrowed the search to Software Engineer in Austin. Clear requests skip this step.

**Review the plan.** Before contacting Adzuna, recruiters can optionally edit titles, location, radius, date window and target count. LangGraph saves a checkpoint at each `interrupt()`. A `Command(resume=...)` continues the same thread. A separate store remembers preferences across searches.

## Failure modes

- **Sparse pay data.** A band requires at least 10 comparable salaries covering at least 10% of relevant ads. [Bangalore](samples/live_bangalore/brief.md) had 4 of 39, so Scout withheld the band. [Austin](samples/live_austin/brief.md) had 19 of 47. The middle 50% ranged from **USD 149,650 to 174,800** per year. Both missed the 100-ad target and received low confidence.
- **Search bias.** Wider searches can mix neighbouring markets. Recent postings indicate employer demand, but cannot establish how many candidates are available.
- **Invalid model output.** Scout retries failed validation. If retries fail, it uses a template built from verified figures and records a warning.

## What’s next

First, measure salary parsing errors and missed duplicates against manually labelled ads. Then compare outlook labels with actual time to fill. Before scaling beyond one server process, move checkpoints and preferences to persistent storage so restarts preserve paused searches.
