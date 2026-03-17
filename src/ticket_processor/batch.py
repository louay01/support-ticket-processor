from __future__ import annotations

import csv
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from ticket_processor.classifier import TicketClassifier
from ticket_processor.config import Settings
from ticket_processor.schemas import (
    BatchError,
    BatchOptions,
    BatchResult,
    ProcessedTicket,
    TicketInput,
)


class BatchProcessor:
    def __init__(self, classifier: TicketClassifier, settings: Settings) -> None:
        self._classifier = classifier
        self._settings = settings

    def process_file(self, path: str, options: BatchOptions) -> BatchResult:
        ext = os.path.splitext(path)[1].lower()
        if ext == ".csv":
            tickets = self._load_csv(path)
        elif ext in (".json", ".jsonl"):
            tickets = self._load_json(path)
        else:
            raise ValueError(f"Unsupported file format: {ext}. Use .csv, .json, or .jsonl")
        return self.process_batch(tickets, options)

    def process_batch(
        self, tickets: list[TicketInput], options: BatchOptions
    ) -> BatchResult:
        start_ms = time.monotonic()
        results: list[ProcessedTicket] = []
        errors: list[BatchError] = []

        with ThreadPoolExecutor(max_workers=self._settings.batch_max_workers) as pool:
            future_to_ticket = {
                pool.submit(
                    self._classifier.process,
                    ticket,
                    options.skip_dedup,
                ): ticket
                for ticket in tickets
            }

            for future in as_completed(future_to_ticket):
                ticket = future_to_ticket[future]
                try:
                    results.append(future.result())
                except Exception as exc:
                    if options.fail_fast:
                        raise
                    errors.append(
                        BatchError(ticket_id=ticket.ticket_id, error=str(exc))
                    )

        return BatchResult(
            total=len(tickets),
            succeeded=len(results),
            failed=len(errors),
            results=results,
            errors=errors,
            duration_ms=int((time.monotonic() - start_ms) * 1000),
        )

    def _load_csv(self, path: str) -> list[TicketInput]:
        required = {"subject", "body", "customer_email"}
        tickets: list[TicketInput] = []

        with open(path, encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames is None:
                raise ValueError("CSV file is empty or has no header row.")
            missing = required - {c.lower() for c in reader.fieldnames}
            if missing:
                raise ValueError(f"CSV missing required columns: {missing}")

            for row in reader:
                kwargs: dict = {
                    "subject": row["subject"],
                    "body": row["body"],
                    "customer_email": row["customer_email"],
                }
                if row.get("ticket_id"):
                    kwargs["ticket_id"] = row["ticket_id"]
                if row.get("submitted_at"):
                    kwargs["submitted_at"] = row["submitted_at"]
                if row.get("attachments"):
                    kwargs["attachments"] = [
                        a.strip() for a in row["attachments"].split(";") if a.strip()
                    ]
                tickets.append(TicketInput(**kwargs))

        return tickets

    def _load_json(self, path: str) -> list[TicketInput]:
        with open(path, encoding="utf-8") as f:
            content = f.read().strip()

        # Try JSON array first
        if content.startswith("["):
            data = json.loads(content)
            return [TicketInput(**item) for item in data]

        # Fall back to JSONL (one object per line)
        tickets: list[TicketInput] = []
        for line in content.splitlines():
            line = line.strip()
            if line:
                tickets.append(TicketInput(**json.loads(line)))
        return tickets
