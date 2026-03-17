from __future__ import annotations

import threading

from ticket_processor.review_queue import ReviewQueue
from ticket_processor.schemas import ReviewQueueItem


def test_enqueue_and_list(review_queue, sample_processed):
    item = review_queue.enqueue(sample_processed, ["critical_severity"])
    assert isinstance(item, ReviewQueueItem)

    items = review_queue.list_items()
    assert len(items) == 1
    assert items[0].ticket.ticket_id == sample_processed.ticket_id
    assert "critical_severity" in items[0].reasons


def test_count(review_queue, sample_processed):
    assert review_queue.count() == 0
    review_queue.enqueue(sample_processed, ["low_confidence"])
    assert review_queue.count() == 1


def test_remove_existing(review_queue, sample_processed):
    review_queue.enqueue(sample_processed, ["critical_severity"])
    found = review_queue.remove(sample_processed.ticket_id)
    assert found is True
    assert review_queue.count() == 0


def test_remove_nonexistent(review_queue):
    found = review_queue.remove("does-not-exist")
    assert found is False


def test_list_empty_queue(review_queue):
    assert review_queue.list_items() == []


def test_concurrent_enqueue(review_queue, sample_processed):
    errors = []

    def enqueue():
        try:
            review_queue.enqueue(sample_processed, ["test"])
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=enqueue) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert review_queue.count() == 10
