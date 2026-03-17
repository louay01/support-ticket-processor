from __future__ import annotations

from unittest.mock import MagicMock

from ticket_processor.schemas import ExtractedFields, LLMTicketAnalysis, TicketCategory, TicketSeverity


def _analysis_with(severity: TicketSeverity, confidence: float = 0.9) -> LLMTicketAnalysis:
    return LLMTicketAnalysis(
        category=TicketCategory.TECHNICAL,
        severity=severity,
        confidence=confidence,
        confidence_reasoning="test",
        extracted_fields=ExtractedFields(),
        response_draft="Dear X, " + "a" * 50,
        summary="summary",
    )


def test_full_pipeline_happy_path(classifier, sample_ticket):
    result = classifier.process(sample_ticket)
    assert result.ticket_id == sample_ticket.ticket_id
    assert result.assigned_team
    assert result.assigned_queue
    assert result.processing_duration_ms >= 0


def test_critical_ticket_flagged_for_review(classifier, mock_llm, sample_ticket):
    mock_llm.analyze_ticket.return_value = _analysis_with(
        TicketSeverity.CRITICAL, confidence=0.95
    )
    result = classifier.process(sample_ticket, skip_dedup=True)
    assert result.requires_human_review
    assert "critical_severity" in result.review_reasons


def test_low_confidence_ticket_flagged_for_review(classifier, mock_llm, sample_ticket, settings):
    mock_llm.analyze_ticket.return_value = _analysis_with(
        TicketSeverity.MEDIUM, confidence=settings.confidence_threshold - 0.01
    )
    result = classifier.process(sample_ticket, skip_dedup=True)
    assert result.requires_human_review
    assert "low_confidence" in result.review_reasons


def test_high_confidence_non_critical_not_reviewed(classifier, mock_llm, sample_ticket, settings):
    mock_llm.analyze_ticket.return_value = _analysis_with(
        TicketSeverity.HIGH, confidence=settings.confidence_threshold + 0.1
    )
    result = classifier.process(sample_ticket, skip_dedup=True)
    assert not result.requires_human_review


def test_duplicate_ticket_flagged(classifier, mock_llm, sample_ticket, dedup_store, sample_analysis):
    # Pre-populate the dedup store with the same ticket
    dedup_store.add(sample_ticket, sample_analysis)
    mock_llm.analyze_ticket.return_value = sample_analysis

    result = classifier.process(sample_ticket, skip_dedup=False)
    assert result.is_duplicate
    assert result.duplicate_of == sample_ticket.ticket_id


def test_duplicate_not_added_to_dedup_store(classifier, mock_llm, sample_ticket, dedup_store, sample_analysis):
    dedup_store.add(sample_ticket, sample_analysis)
    initial_count = len(dedup_store._entries)

    mock_llm.analyze_ticket.return_value = sample_analysis
    classifier.process(sample_ticket, skip_dedup=False)

    # Duplicate should not be added again
    assert len(dedup_store._entries) == initial_count


def test_skip_dedup_flag(classifier, mock_llm, sample_ticket, dedup_store, sample_analysis):
    dedup_store.add(sample_ticket, sample_analysis)
    mock_llm.analyze_ticket.return_value = sample_analysis

    result = classifier.process(sample_ticket, skip_dedup=True)
    assert not result.is_duplicate
