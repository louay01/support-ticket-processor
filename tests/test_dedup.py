from __future__ import annotations

from ticket_processor.dedup import InMemoryDedupStore, SQLiteDedupStore
from ticket_processor.schemas import LLMTicketAnalysis, TicketCategory, TicketInput, TicketSeverity, ExtractedFields


def _analysis(category: TicketCategory = TicketCategory.TECHNICAL) -> LLMTicketAnalysis:
    return LLMTicketAnalysis(
        category=category,
        severity=TicketSeverity.MEDIUM,
        confidence=0.85,
        confidence_reasoning="test",
        extracted_fields=ExtractedFields(),
        response_draft="Dear X, " + "a" * 50,
        summary="summary",
    )


def _ticket(ticket_id: str, subject: str, body: str = "details here") -> TicketInput:
    return TicketInput(
        ticket_id=ticket_id,
        subject=subject,
        body=body,
        customer_email="user@example.com",
    )


# ── InMemory ──────────────────────────────────────────────────────────────────

def test_identical_tickets_are_deduplicated(settings):
    store = InMemoryDedupStore(settings)
    analysis = _analysis()
    t1 = _ticket("t1", "My payment failed", "I cannot complete my payment.")
    t2 = _ticket("t2", "My payment failed", "I cannot complete my payment.")

    store.add(t1, analysis)
    result = store.find_similar(t2, analysis)

    assert result.is_duplicate
    assert result.duplicate_of == "t1"
    assert result.similarity_score is not None
    assert result.similarity_score >= settings.dedup_similarity_threshold


def test_different_topics_are_not_deduplicated(settings):
    store = InMemoryDedupStore(settings)
    analysis = _analysis()
    t1 = _ticket("t1", "Payment failed on checkout", "Credit card declined.")
    t2 = _ticket("t2", "Cannot reset my password", "Forgot password link not working.")

    store.add(t1, analysis)
    result = store.find_similar(t2, analysis)

    assert not result.is_duplicate


def test_different_category_not_deduplicated(settings):
    store = InMemoryDedupStore(settings)
    t1 = _ticket("t1", "Cannot access account after password reset", "Login fails.")
    t2 = _ticket("t2", "Cannot access account after password reset", "Login fails.")

    billing_analysis = _analysis(TicketCategory.BILLING)
    account_analysis = _analysis(TicketCategory.ACCOUNT)

    store.add(t1, billing_analysis)   # stored as billing
    result = store.find_similar(t2, account_analysis)  # queried as account

    # Should NOT match because different category
    assert not result.is_duplicate


def test_empty_store_returns_no_duplicate(settings):
    store = InMemoryDedupStore(settings)
    t = _ticket("t1", "Some subject", "Some body")
    result = store.find_similar(t, _analysis())
    assert not result.is_duplicate


def test_store_pruning(settings):
    settings.dedup_max_store_size = 5
    store = InMemoryDedupStore(settings)
    analysis = _analysis()

    for i in range(6):
        t = _ticket(f"t{i}", f"Ticket {i} about something unique and different topic {i}")
        store.add(t, analysis)

    # After pruning: should have kept 90% of 5 = ~4 entries
    assert len(store._entries) <= 5


# ── SQLite ────────────────────────────────────────────────────────────────────

def test_sqlite_dedup_basic(settings, tmp_path):
    settings.dedup_backend = "sqlite"
    settings.dedup_db_path = str(tmp_path / "dedup_test.db")

    store = SQLiteDedupStore(settings)
    analysis = _analysis()

    t1 = _ticket("t1", "API returning 500 errors on all endpoints", "Every request fails.")
    t2 = _ticket("t2", "API returning 500 errors on all endpoints", "Every request fails.")

    store.add(t1, analysis)
    result = store.find_similar(t2, analysis)

    assert result.is_duplicate
    assert result.duplicate_of == "t1"
