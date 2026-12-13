"""The graph's public values. Secrets and model clients never enter checkpoints."""

import operator
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
Currency = Literal["USD", "INR", "GBP", "CAD", "AUD", "EUR"]
Country = Literal["us", "in", "gb", "ca", "au", "de", "fr", "nl"]
Work = Literal["any", "remote", "hybrid", "on-site"]


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, allow_inf_nan=False
    )


class Request(Strict):
    raw_request: str = Field(min_length=1, max_length=500)
    user_id: str = Field(default="local", pattern=r"^[\w-]{1,64}$")
    mode: Literal["live", "demo"] = "live"
    batch_size: int = Field(default=48, ge=10, le=50)
    enable_plan_approval: bool = True


class Preferences(Strict):
    currency: Currency | None = None
    salary_period: Literal["annual", "monthly"] = "annual"
    work_mode: Work = "any"


class Intake(Strict):
    role: str
    location: str
    country: Country | None
    seniority: str | None
    work_mode: Work | None
    currency: Currency | None


class SearchPlan(Strict):
    title_variants: list[Text] = Field(min_length=1, max_length=8)
    location: Text
    country: Country
    date_range_days: int = Field(default=30, ge=1, le=180)
    target_postings: int = Field(default=100, ge=1, le=300)
    radius_km: int = Field(default=20, ge=0, le=200)


class Resume(Strict):
    answers: dict[str, Annotated[str, StringConstraints(max_length=200)]] | None = None
    plan: SearchPlan | None = None


class Posting(Strict):
    id: str
    title: str
    company: str
    location: str
    url: str
    description: str
    age_days: int | None
    currency: str
    low: float | None = None
    high: float | None = None
    period: str = "annual"
    salary_predicted: bool = False


class Extraction(Strict):
    id: str
    skills: list[str]
    pay_quote: str | None


class BatchOutput(Strict):
    records: list[Extraction]


class Evidence(Strict):
    id: str
    title: str = ""
    employer: str
    age_days: int | None
    skills: list[str]
    disclosed: bool
    annual: float | None


class Batch(Strict):
    index: int
    records: list[Evidence]
    warnings: list[str]


class Metrics(Strict):
    count: int
    recency: dict[str, int]
    employers: dict[str, int]
    skills: dict[str, int]
    disclosed: int
    disclosure_pct: float
    paid: int
    pay_required: int = 10
    employer_count: int = 0
    recent_employers: int = 0
    title_counts: dict[str, int] = Field(default_factory=dict)
    percentiles: dict[str, float]
    currency: Currency


class Insight(Strict):
    finding: str
    confidence: Literal["High", "Medium", "Low"]
    posting_count: int = Field(ge=0)


class Recommendation(Strict):
    job_title: str
    salary_band: str
    skills: list[str]


class Outlook(Strict):
    label: Literal["Favourable", "Competitive", "Hard to fill"]
    reason: str = Field(pattern=r"^[^\n]+$")


class MarketBrief(Strict):
    summary: str = Field(min_length=10, max_length=700)
    insights: list[Insight] = Field(min_length=1)
    recommendations: Recommendation
    hiring_outlook: Outlook
    run_notes: list[str]


class Trace(TypedDict):
    node: str
    timestamp: str
    status: str
    count: int


class ScoutState(TypedDict, total=False):
    """One thread per search. Parallel nodes append evidence and trace only."""

    user_id: str  # Namespace for cross-thread defaults.
    raw_request: str  # Verbatim input for the audit.
    mode: Literal["demo", "live"]  # Explicit data source.
    role: str  # Effective occupation.
    location: str  # Effective search area.
    country: Country | None  # Adzuna market code.
    seniority: str | None  # Experience constraint.
    work_mode: Work  # Work arrangement or any.
    currency_explicit: bool  # Request or saved preference overrides market defaults.
    currency: Currency | None  # Annual reporting unit.
    preferences: Preferences  # Snapshot at intake.
    enable_plan_approval: bool  # Whether to interrupt before tool use.
    is_clear: bool  # Gate for the first interrupt.
    clarifying_questions: dict[str, str]  # Missing field to question.
    clarifying_answers: dict[str, str]  # Verbatim field responses.
    assumptions: list[str]  # Disclosed defaults and caveats.
    search_plan: SearchPlan  # Current validated search limits.
    plan_approved: bool  # Human sign-off.
    retry_count: int  # Search expansions consumed, up to two.
    search_history: list[dict]  # Plan and executed queries per round.
    raw_postings: list[Posting]  # All valid provider rows.
    deduped_postings: list[Posting]  # Relevant unique rows.
    api_warnings: list[str]  # Sanitised degradation notices.
    batch_size: int  # Context ceiling in ads.
    posting_batches: list[list[Posting]]  # Chunks for Send.
    batch_analyses: Annotated[list[Batch], operator.add]  # Parallel fan-in.
    merged_analysis: Metrics  # Global statistics over individual ads.
    brief: MarketBrief  # Validated client output.
    brief_markdown: str  # Human-readable export.
    node_trace: Annotated[list[Trace], operator.add]  # Timestamped node completions.
