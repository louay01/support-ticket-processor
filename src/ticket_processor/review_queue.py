from __future__ import annotations

import json
import os
import threading

from ticket_processor.config import Settings
from ticket_processor.schemas import ProcessedTicket, ReviewQueueItem


class ReviewQueue:
    def __init__(self, settings: Settings) -> None:
        self._path = settings.review_queue_path
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)

    def enqueue(self, ticket: ProcessedTicket, reasons: list[str]) -> ReviewQueueItem:
        item = ReviewQueueItem(reasons=reasons, ticket=ticket)
        line = item.model_dump_json() + "\n"
        with self._lock:
            with open(self._path, "a", encoding="utf-8") as f:
                f.write(line)
        return item

    def list_items(self) -> list[ReviewQueueItem]:
        if not os.path.exists(self._path):
            return []
        items: list[ReviewQueueItem] = []
        with self._lock:
            with open(self._path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        items.append(ReviewQueueItem.model_validate_json(line))
        return items

    def remove(self, ticket_id: str) -> bool:
        if not os.path.exists(self._path):
            return False
        with self._lock:
            items = []
            found = False
            with open(self._path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    item = ReviewQueueItem.model_validate_json(line)
                    if item.ticket.ticket_id == ticket_id:
                        found = True
                    else:
                        items.append(item)
            if not found:
                return False
            with open(self._path, "w", encoding="utf-8") as f:
                for item in items:
                    f.write(item.model_dump_json() + "\n")
        return True

    def count(self) -> int:
        if not os.path.exists(self._path):
            return 0
        with self._lock:
            with open(self._path, encoding="utf-8") as f:
                return sum(1 for line in f if line.strip())
