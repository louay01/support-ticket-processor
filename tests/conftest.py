from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from ticket_processor.classifier import TicketClassifier
from ticket_processor.config import Settings
from ticket_processor.dedup import InMemoryDedupStore
from ticket_processor.llm_client import LLMClient
from ticket_processor.review_queue import ReviewQueue
from ticket_processor.router import RoutingEngine
from ticket_processor.schemas import (
    ExtractedFields,
    LLMTicketAnalysis,
    ProcessedTicket,
    TicketCategory,
    TicketInput,
    TicketSeverity,
)


@pytest.fixture
def settings(tmp_path) -> Settings:
    routing_yaml = tmp_path / "routing.yaml"
    routing_yaml.write_text(
        """
version: "1.0"
fallback:
  team: "general-support"
  queue: "default"
rules:
  - category: billing
    severity: critical
    team: billing-oncall
    queue: p0-immediate
    priority: 100
  - category: technical
    severity: high
    team: engineering-tier2
    queue: p1-urgent
    priority: 80
  - category: billing
    team: billing-team
    queue: p3-low
    priority: 20
  - category: technical
    team: engineering-tier1
    queue: p3-low
    priority: 20
  - category: account
    team: account-management
    queue: p3-low
    priority: 20
  - category: general
    team: general-support
    queue: p3-low
    priority: 20
"""
    )
    review_queue_path = str(tmp_path / "review_queue.jsonl")
    dedup_db = str(tmp_path / "dedup.db")

    return Settings(
        google_api_key="test-key",
        routing_config_path=str(routing_yaml),
        review_queue_path=review_queue_path,
        dedup_backend="memory",
        dedup_db_path=dedup_db,
        confidence_threshold=0.70,
    )


@pytest.fixture
def sample_ticket() -> TicketInput:
    return TicketInput(
        ticket_id="test-001",
        subject="Cannot login after password reset",
        body=(
            "I reset my password yesterday but still get 'Invalid credentials' on login. "
            "Account: ACC-1234. Browser: Chrome 124 on Windows 11."
        ),
        customer_email="jane.smith@example.com",
        submitted_at=datetime(2026, 3, 17, 10, 0, 0),
    )


@pytest.fixture
def sample_analysis() -> LLMTicketAnalysis:
    return LLMTicketAnalysis(
        category=TicketCategory.ACCOUNT,
        severity=TicketSeverity.HIGH,
        confidence=0.92,
        confidence_reasoning="Clear login failure after password reset with account number present.",
        extracted_fields=ExtractedFields(
            account_number="ACC-1234",
            error_codes=["Invalid credentials"],
            environment="Chrome 124 on Windows 11",
        ),
        response_draft=(
            "Dear Jane,\n\nThank you for contacting us. I understand you are experiencing "
            "issues logging in after your password reset (Ticket ID: test-001). "
            "Our [TEAM] team will investigate and respond within [ETA].\n\n"
            "Warm regards,\n[Support Team]"
        ),
        summary="Customer cannot login post-password-reset. Account ACC-1234. Error: Invalid credentials.",
        tags=["login", "password-reset", "account"],
    )


@pytest.fixture
def mock_llm(sample_analysis) -> MagicMock:
    client = MagicMock(spec=LLMClient)
    client.analyze_ticket.return_value = sample_analysis
    return client


@pytest.fixture
def router(settings) -> RoutingEngine:
    return RoutingEngine(settings.routing_config_path)


@pytest.fixture
def dedup_store(settings) -> InMemoryDedupStore:
    return InMemoryDedupStore(settings)


@pytest.fixture
def review_queue(settings, tmp_path) -> ReviewQueue:
    return ReviewQueue(settings)


@pytest.fixture
def classifier(mock_llm, router, dedup_store, review_queue, settings) -> TicketClassifier:
    return TicketClassifier(
        llm_client=mock_llm,
        router=router,
        dedup_store=dedup_store,
        review_queue=review_queue,
        settings=settings,
    )


@pytest.fixture
def sample_processed(sample_ticket, sample_analysis) -> ProcessedTicket:
    return ProcessedTicket(
        ticket_id=sample_ticket.ticket_id,
        input=sample_ticket,
        analysis=sample_analysis,
        assigned_team="account-management",
        assigned_queue="p3-low",
    )


@pytest.fixture
def api_client(classifier, review_queue):
    from ticket_processor.api import dependencies
    from ticket_processor.batch import BatchProcessor
    from fastapi import FastAPI
    from fastapi.middleware.cors import CORSMiddleware
    from ticket_processor.api import routes_tickets, routes_queue

    settings = classifier._settings
    batch_processor = BatchProcessor(classifier, settings)

    dependencies._classifier = classifier
    dependencies._review_queue = review_queue
    dependencies._batch_processor = batch_processor
    dependencies._settings = settings

    # Build app without lifespan (dependencies already injected above)
    app = FastAPI(title="Test App")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    app.include_router(routes_tickets.router, prefix="/api/v1")
    app.include_router(routes_queue.router, prefix="/api/v1")

    @app.get("/api/v1/health", tags=["health"])
    async def health():
        return {"status": "ok", "model": settings.google_model}

    with TestClient(app, raise_server_exceptions=True) as client:
        yield client
