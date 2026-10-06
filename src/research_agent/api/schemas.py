
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from research_agent.services.runner import RunView

RunState = Literal["running", "awaiting_review", "completed", "failed", "expired"]
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]


class RunRequest(BaseModel):
    question: Question = Field(examples=["What are the major challenges of using AI in healthcare in 2026?"])


class RunCreated(BaseModel):
    run_id: str
    thread_id: str = Field(description="The LangGraph thread id. Always equal to run_id.")
    status: RunState
    status_url: str


class HumanDecision(BaseModel):
    decision: Literal["approve", "redirect"]
    feedback: str | None = Field(
        default=None, max_length=1000, description="Required when the decision is 'redirect'."
    )

    @model_validator(mode="after")
    def redirect_needs_feedback(self) -> "HumanDecision":
        self.feedback = (self.feedback or "").strip() or None
        if self.decision == "redirect" and not self.feedback:
            raise ValueError("feedback is required when the decision is 'redirect'")
        return self


class ApproveResponse(BaseModel):
    run_id: str
    decision: Literal["approve", "redirect"]
    status: RunState
    status_url: str


class Source(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str | None = ""
    url: str | None = ""
    score: float | None = 0.0
    content: str | None = ""


class DecisionRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")
    decision: str
    feedback: str | None = None
    confidence: float | None = None
    at: str = ""


class TraceLink(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: str
    trace_id: str
    url: str | None = None
    status: str | None = None
    at: str = ""

class TokenUsage(BaseModel):
    """Tokens used by one LLM call."""

    model_config = ConfigDict(extra="ignore")
    node: str
    input: int = 0
    output: int = 0
    model: str | None = None

class RunStatus(BaseModel):
    run_id: str
    thread_id: str
    question: str
    status: RunState
    requires_human_input: bool
    current_node: str | None = None
    visited_nodes: list[str] = []
    confidence: float | None = None
    reasoning: str = ""
    resumable: bool = False
    sources: list[Source] = []
    final_answer: str = ""
    decisions: list[DecisionRecord] = []
    error: str | None = None
    created_at: str
    duration_s: float = 0.0
    tokens: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    token_usage: list[TokenUsage] = []
    trace_url: str | None = None
    traces: list[TraceLink] = []
    checkpoint_count: int | None = None
    checkpoint_store: str = ""

    @classmethod
    def from_view(cls, view: RunView) -> "RunStatus":
        return cls(
            run_id=view.thread_id,
            thread_id=view.thread_id,
            question=view.question,
            status=view.status,
            requires_human_input=view.status == "awaiting_review",
            current_node=view.current_node,
            visited_nodes=view.visited,
            confidence=view.confidence,
            reasoning=view.reasoning,
            resumable=view.resumable,
            sources=[Source.model_validate(s) for s in view.sources],
            final_answer=view.final_answer,
            decisions=[DecisionRecord.model_validate(d) for d in view.decisions],
            error=view.error,
            created_at=view.created_at,
            duration_s=view.duration_s,
            tokens=view.tokens,
            tokens_in=view.tokens_in,
            tokens_out=view.tokens_out,
            token_usage=[TokenUsage.model_validate(u) for u in view.token_usage],
            trace_url=view.langsmith_url,
            traces=[TraceLink.model_validate(t) for t in view.traces],
            checkpoint_count=view.checkpoint_count,
            checkpoint_store=view.checkpoint_store,
        )


class RunSummary(BaseModel):
    run_id: str
    question: str
    status: str
    created_at: str


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    database: Literal["ok", "error"]
    tracing: bool
    active_runs: int
    version: str


class ErrorResponse(BaseModel):
    code: str
    detail: str
    errors: list[Any] | None = None
