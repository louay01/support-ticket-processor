from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from pydantic import BaseModel, EmailStr, Field, field_validator


# ── Enums ─────────────────────────────────────────────────────────────────────

class TicketCategory(str, Enum):
    BILLING = "billing"
    TECHNICAL = "technical"
    ACCOUNT = "account"
    GENERAL = "general"


class TicketSeverity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


# ── Input ─────────────────────────────────────────────────────────────────────

class TicketInput(BaseModel):
    ticket_id: str = Field(default_factory=lambda: str(uuid4()))
    subject: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=20_000)
    customer_email: EmailStr
    submitted_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    attachments: list[str] = Field(default_factory=list)


# ── LLM output ────────────────────────────────────────────────────────────────

class ExtractedFields(BaseModel):
    affected_product: str | None = None
    user_id: str | None = None
    account_number: str | None = None
    error_codes: list[str] = Field(default_factory=list)
    reproduction_steps: list[str] = Field(default_factory=list)
    environment: str | None = None
    billing_amount: float | None = None
    invoice_number: str | None = None
    urgency_signals: list[str] = Field(default_factory=list)


class LLMTicketAnalysis(BaseModel):
    category: TicketCategory
    severity: TicketSeverity
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_reasoning: str
    extracted_fields: ExtractedFields
    response_draft: str = Field(min_length=50)
    summary: str = Field(max_length=500)
    tags: list[str] = Field(default_factory=list)

    @field_validator("tags")
    @classmethod
    def limit_tags(cls, v: list[str]) -> list[str]:
        return v[:5]


# ── Dedup ─────────────────────────────────────────────────────────────────────

class DedupResult(BaseModel):
    is_duplicate: bool
    duplicate_of: str | None = None
    similarity_score: float | None = None


# ── Pipeline output ───────────────────────────────────────────────────────────

class ProcessedTicket(BaseModel):
    ticket_id: str
    input: TicketInput
    analysis: LLMTicketAnalysis
    assigned_team: str
    assigned_queue: str
    is_duplicate: bool = False
    duplicate_of: str | None = None
    similarity_score: float | None = None
    requires_human_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    processed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    processing_duration_ms: int = 0


# ── Review queue ──────────────────────────────────────────────────────────────

class ReviewQueueItem(BaseModel):
    queued_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    reasons: list[str]
    ticket: ProcessedTicket


class ReviewQueueResponse(BaseModel):
    total: int
    items: list[ReviewQueueItem]


# ── Batch ─────────────────────────────────────────────────────────────────────

class BatchOptions(BaseModel):
    skip_dedup: bool = False
    skip_review_queue_write: bool = False
    fail_fast: bool = False


class BatchInput(BaseModel):
    tickets: list[TicketInput]
    options: BatchOptions = Field(default_factory=BatchOptions)

    @field_validator("tickets")
    @classmethod
    def limit_batch_size(cls, v: list[TicketInput]) -> list[TicketInput]:
        if len(v) > 100:
            raise ValueError("Batch size cannot exceed 100 tickets per call.")
        return v


class BatchError(BaseModel):
    ticket_id: str
    error: str


class BatchResult(BaseModel):
    total: int
    succeeded: int
    failed: int
    results: list[ProcessedTicket]
    errors: list[BatchError]
    duration_ms: int


# ── API wrappers ──────────────────────────────────────────────────────────────

class ProcessTicketRequest(BaseModel):
    ticket: TicketInput
    skip_dedup: bool = False


class ProcessTicketResponse(BaseModel):
    success: bool = True
    data: ProcessedTicket


class ErrorResponse(BaseModel):
    success: bool = False
    error: str
    detail: str | None = None
    ticket_id: str | None = None
