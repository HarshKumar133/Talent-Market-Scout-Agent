# Talent Scout · 2½ minute walkthrough

Use the local app in Offline Demo mode and keep scout/graph.py open beside it.
The [captioned walkthrough](Talent-Scout-Walkthrough.mp4) covers the same workflow.

**0:00–0:25 · Show the canvas.** “A recruiter wants a salary band, a job title and
skills to put first. Here’s Data Analyst in Bangalore. Intake can identify both
fields, so clarification is skipped. This example also disabled approval.
The dashed nodes show the paths we skipped. I’ll use synthetic data throughout
this recording so we can reproduce each number.”

**0:25–0:55 · Select Load Ambiguous Demo.** “Engineer in Texas could describe
different disciplines and labour markets. The graph asks exactly what it needs.”
Enter Software Engineer and Austin, Texas. Show clarify_request in graph.py.
“LangGraph saves the interrupt in MemorySaver. Resume Graph supplies a Command
on the same thread. If the answer is still vague, the agent records its
assumption and moves on.”

**0:55–1:20 · Review the plan.** Change the window to 21 days. “This is the second
pause. The user can edit titles and filters before a jobs call. Live mode binds
the search tool to the chat model, validates its arguments and queries Adzuna.
A thin result broadens up to twice. Then the agent reports what it found with
Low confidence.” Resume and open Builder, then Parallel Send.

**1:20–1:55 · Open Analytics.** “The graph split 124 unique ads into batches of
48, 48 and 28. Send fans these out in parallel. The reducer collects individual
records. Python computes percentiles over all annual salary midpoints. Here 93
ads disclosed pay, which is 75 percent. Postgres and PostgreSQL count once per
posting.” Expand Posting evidence and point out an ad ID and its pay.

**1:55–2:20 · Open Brief and switch between Preview and JSON.** “Each insight
shows its evidence count. High needs 50 supporting ads and 60 percent consistency.
The model returns a validated MarketBrief. If validation fails we retry, then
fall back to the verified figures. The notes expose scope changes and missing
data. Demand is a proxy for competition. We cannot measure candidate supply.”

**2:20–2:30 · Show Memory and the salary curve.** “Currency and work mode can
carry across runs. Here’s the upper quartile. The same evidence is available
in a downloadable Markdown brief or JSON for a downstream system.”

