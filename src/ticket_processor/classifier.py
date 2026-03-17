from __future__ import annotations

import time

from ticket_processor.config import Settings
from ticket_processor.dedup import DedupStore
from ticket_processor.llm_client import LLMClient
from ticket_processor.review_queue import ReviewQueue
from ticket_processor.router import RoutingEngine
from ticket_processor.schemas import (
    LLMTicketAnalysis,
    ProcessedTicket,
    TicketInput,
    TicketSeverity,
)


class TicketClassifier:
    def __init__(
        self,
        llm_client: LLMClient,
        router: RoutingEngine,
        dedup_store: DedupStore,
        review_queue: ReviewQueue,
        settings: Settings,
    ) -> None:
        self._llm = llm_client
        self._router = router
        self._dedup = dedup_store
        self._queue = review_queue
        self._settings = settings

    def process(
        self, ticket: TicketInput, skip_dedup: bool = False
    ) -> ProcessedTicket:
        start_ms = time.monotonic()

        # 1. LLM analysis
        analysis: LLMTicketAnalysis = self._llm.analyze_ticket(ticket)

        # 2. Deduplication
        is_duplicate = False
        duplicate_of: str | None = None
        similarity_score: float | None = None

        if not skip_dedup:
            dedup_result = self._dedup.find_similar(ticket, analysis)
            is_duplicate = dedup_result.is_duplicate
            duplicate_of = dedup_result.duplicate_of
            similarity_score = dedup_result.similarity_score

        # 3. Routing
        team, queue = self._router.route(analysis)

        # 4. Human review check
        requires_review, review_reasons = self._determine_review(analysis)

        # 5. Assemble result
        result = ProcessedTicket(
            ticket_id=ticket.ticket_id,
            input=ticket,
            analysis=analysis,
            assigned_team=team,
            assigned_queue=queue,
            is_duplicate=is_duplicate,
            duplicate_of=duplicate_of,
            similarity_score=similarity_score,
            requires_human_review=requires_review,
            review_reasons=review_reasons,
            processing_duration_ms=int((time.monotonic() - start_ms) * 1000),
        )

        # 6. Enqueue for human review if needed
        if requires_review:
            self._queue.enqueue(result, review_reasons)

        # 7. Add to dedup store (only if not a duplicate, to avoid polluting the store)
        if not is_duplicate:
            self._dedup.add(ticket, analysis)

        return result

    def _determine_review(
        self, analysis: LLMTicketAnalysis
    ) -> tuple[bool, list[str]]:
        reasons: list[str] = []
        if analysis.severity == TicketSeverity.CRITICAL:
            reasons.append("critical_severity")
        if analysis.confidence < self._settings.confidence_threshold:
            reasons.append("low_confidence")
        return len(reasons) > 0, reasons
