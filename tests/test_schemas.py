from __future__ import annotations

import pytest
from pydantic import ValidationError

from ticket_processor.schemas import (
    BatchInput,
    LLMTicketAnalysis,
    TicketCategory,
    TicketInput,
    TicketSeverity,
)


def test_ticket_input_auto_generates_id():
    t = TicketInput(subject="S", body="B", customer_email="a@b.com")
    assert t.ticket_id


def test_ticket_input_rejects_invalid_email():
    with pytest.raises(ValidationError):
        TicketInput(subject="S", body="B", customer_email="not-an-email")


def test_ticket_input_rejects_empty_subject():
    with pytest.raises(ValidationError):
        TicketInput(subject="", body="B", customer_email="a@b.com")


def test_llm_analysis_confidence_bounds():
    with pytest.raises(ValidationError):
        LLMTicketAnalysis(
            category=TicketCategory.BILLING,
            severity=TicketSeverity.LOW,
            confidence=1.5,
            confidence_reasoning="test",
            extracted_fields={},
            response_draft="Dear X, " + "a" * 50,
            summary="s",
        )


def test_llm_analysis_tags_capped_at_five():
    analysis = LLMTicketAnalysis(
        category=TicketCategory.BILLING,
        severity=TicketSeverity.LOW,
        confidence=0.9,
        confidence_reasoning="test",
        extracted_fields={},
        response_draft="Dear X, " + "a" * 50,
        summary="s",
        tags=["a", "b", "c", "d", "e", "f", "g"],
    )
    assert len(analysis.tags) == 5


def test_batch_input_rejects_over_100():
    tickets = [
        TicketInput(subject="S", body="B", customer_email=f"user{i}@b.com")
        for i in range(101)
    ]
    with pytest.raises(ValidationError, match="100"):
        BatchInput(tickets=tickets)


def test_ticket_category_values():
    assert TicketCategory.BILLING == "billing"
    assert TicketCategory.TECHNICAL == "technical"


def test_ticket_severity_values():
    assert TicketSeverity.CRITICAL == "critical"
    assert TicketSeverity.LOW == "low"
