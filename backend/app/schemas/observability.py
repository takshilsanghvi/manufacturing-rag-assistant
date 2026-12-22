"""Admin-only metrics contracts; unavailable historical telemetry stays null."""

from pydantic import BaseModel


class LatencyStats(BaseModel):
    samples: int
    average_ms: float | None
    p95_ms: float | None


class UsageStats(BaseModel):
    api_calls: int
    reported_calls: int
    input_tokens: int
    output_tokens: int
    total_tokens: int


class TraceSummary(BaseModel):
    id: int
    created_at: str
    username: str
    machine_id: str
    status: str
    total_ms: float | None
    error_kind: str | None
    document_types: list[str]
    fallback_reason: str | None
    timings_ms: dict[str, float]
    reported_tokens: int | None


class EvaluationSummary(BaseModel):
    name: str
    state: str
    passed: int | None
    total: int | None
    saved_at: str | None


class ObservabilitySummary(BaseModel):
    days: int
    machine_id: str | None
    total_requests: int
    completed_requests: int
    pending_requests: int
    active_users: int
    outcomes: dict[str, int]
    per_machine: dict[str, int]
    routing_observed: int
    fallback_requests: int
    fallback_reasons: dict[str, int]
    categories: dict[str, int]
    error_kinds: dict[str, int]
    telemetry_requests: int
    latency: dict[str, LatencyStats]
    usage: dict[str, UsageStats]
    usage_observed_requests: int
    recent_traces: list[TraceSummary]
    evaluations: list[EvaluationSummary]
