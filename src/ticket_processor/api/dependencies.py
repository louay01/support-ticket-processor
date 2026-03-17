from __future__ import annotations

from ticket_processor.batch import BatchProcessor
from ticket_processor.classifier import TicketClassifier
from ticket_processor.config import Settings
from ticket_processor.dedup import DedupStore, create_dedup_store
from ticket_processor.llm_client import LLMClient
from ticket_processor.review_queue import ReviewQueue
from ticket_processor.router import RoutingEngine

# Module-level singletons — set once during app lifespan startup
_settings: Settings | None = None
_classifier: TicketClassifier | None = None
_batch_processor: BatchProcessor | None = None
_review_queue: ReviewQueue | None = None


def init_app_dependencies() -> None:
    global _settings, _classifier, _batch_processor, _review_queue

    settings = Settings()
    llm_client = LLMClient(settings)
    dedup_store: DedupStore = create_dedup_store(settings)  # loads embedding model
    review_queue = ReviewQueue(settings)
    router = RoutingEngine(settings.routing_config_path)
    classifier = TicketClassifier(
        llm_client=llm_client,
        router=router,
        dedup_store=dedup_store,
        review_queue=review_queue,
        settings=settings,
    )

    _settings = settings
    _classifier = classifier
    _batch_processor = BatchProcessor(classifier, settings)
    _review_queue = review_queue


def get_settings() -> Settings:
    assert _settings is not None, "App dependencies not initialised"
    return _settings


def get_classifier() -> TicketClassifier:
    assert _classifier is not None, "App dependencies not initialised"
    return _classifier


def get_batch_processor() -> BatchProcessor:
    assert _batch_processor is not None, "App dependencies not initialised"
    return _batch_processor


def get_review_queue() -> ReviewQueue:
    assert _review_queue is not None, "App dependencies not initialised"
    return _review_queue
