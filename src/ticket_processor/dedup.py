from __future__ import annotations

import os
import sqlite3
from abc import ABC, abstractmethod
from datetime import datetime

import numpy as np
from sentence_transformers import SentenceTransformer

from ticket_processor.config import Settings
from ticket_processor.schemas import (
    DedupResult,
    LLMTicketAnalysis,
    TicketCategory,
    TicketInput,
)


def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(np.dot(a, b) / (norm_a * norm_b))


def _prepare_embed_text(ticket: TicketInput) -> str:
    # Repeat subject to give it higher weight in mean-pooled embeddings
    return f"{ticket.subject}\n{ticket.subject}\n{ticket.body[:800]}"


# ── Abstract base ─────────────────────────────────────────────────────────────

class DedupStore(ABC):
    def __init__(self, settings: Settings) -> None:
        self._model = SentenceTransformer(settings.dedup_model)
        self._threshold = settings.dedup_similarity_threshold
        self._max_size = settings.dedup_max_store_size

    def _embed(self, text: str) -> np.ndarray:
        return self._model.encode(text, normalize_embeddings=True)

    @abstractmethod
    def find_similar(
        self, ticket: TicketInput, analysis: LLMTicketAnalysis
    ) -> DedupResult: ...

    @abstractmethod
    def add(self, ticket: TicketInput, analysis: LLMTicketAnalysis) -> None: ...


# ── In-memory backend ─────────────────────────────────────────────────────────

class _MemEntry:
    __slots__ = ("ticket_id", "embedding", "category", "submitted_at")

    def __init__(
        self,
        ticket_id: str,
        embedding: np.ndarray,
        category: TicketCategory,
        submitted_at: datetime,
    ) -> None:
        self.ticket_id = ticket_id
        self.embedding = embedding
        self.category = category
        self.submitted_at = submitted_at


class InMemoryDedupStore(DedupStore):
    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self._entries: list[_MemEntry] = []

    def find_similar(
        self, ticket: TicketInput, analysis: LLMTicketAnalysis
    ) -> DedupResult:
        embedding = self._embed(_prepare_embed_text(ticket))
        best_score = 0.0
        best_id: str | None = None

        for entry in self._entries:
            if entry.category != analysis.category:
                continue
            score = _cosine_similarity(embedding, entry.embedding)
            if score > best_score:
                best_score = score
                best_id = entry.ticket_id

        if best_score >= self._threshold:
            return DedupResult(
                is_duplicate=True,
                duplicate_of=best_id,
                similarity_score=round(best_score, 4),
            )
        return DedupResult(is_duplicate=False, similarity_score=round(best_score, 4))

    def add(self, ticket: TicketInput, analysis: LLMTicketAnalysis) -> None:
        embedding = self._embed(_prepare_embed_text(ticket))
        self._entries.append(
            _MemEntry(
                ticket_id=ticket.ticket_id,
                embedding=embedding,
                category=analysis.category,
                submitted_at=ticket.submitted_at,
            )
        )
        self._prune()

    def _prune(self) -> None:
        if len(self._entries) > self._max_size:
            keep = int(self._max_size * 0.9)
            self._entries = sorted(
                self._entries, key=lambda e: e.submitted_at
            )[-keep:]


# ── SQLite backend ────────────────────────────────────────────────────────────

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS dedup_entries (
    ticket_id    TEXT PRIMARY KEY,
    category     TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    embedding    BLOB NOT NULL,
    created_at   TEXT DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_category ON dedup_entries(category);
CREATE INDEX IF NOT EXISTS idx_created_at ON dedup_entries(created_at);
"""


class SQLiteDedupStore(DedupStore):
    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        os.makedirs(os.path.dirname(settings.dedup_db_path) or ".", exist_ok=True)
        self._db_path = settings.dedup_db_path
        with self._connect() as conn:
            conn.executescript(_CREATE_TABLE)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def find_similar(
        self, ticket: TicketInput, analysis: LLMTicketAnalysis
    ) -> DedupResult:
        embedding = self._embed(_prepare_embed_text(ticket))
        best_score = 0.0
        best_id: str | None = None

        with self._connect() as conn:
            rows = conn.execute(
                "SELECT ticket_id, embedding FROM dedup_entries WHERE category = ?",
                (analysis.category.value,),
            ).fetchall()

        for ticket_id, blob in rows:
            stored = np.frombuffer(blob, dtype=np.float32)
            score = _cosine_similarity(embedding, stored)
            if score > best_score:
                best_score = score
                best_id = ticket_id

        if best_score >= self._threshold:
            return DedupResult(
                is_duplicate=True,
                duplicate_of=best_id,
                similarity_score=round(best_score, 4),
            )
        return DedupResult(is_duplicate=False, similarity_score=round(best_score, 4))

    def add(self, ticket: TicketInput, analysis: LLMTicketAnalysis) -> None:
        embedding = self._embed(_prepare_embed_text(ticket))
        blob = embedding.astype(np.float32).tobytes()

        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO dedup_entries (ticket_id, category, submitted_at, embedding) "
                "VALUES (?, ?, ?, ?)",
                (
                    ticket.ticket_id,
                    analysis.category.value,
                    ticket.submitted_at.isoformat(),
                    blob,
                ),
            )
            count = conn.execute(
                "SELECT COUNT(*) FROM dedup_entries"
            ).fetchone()[0]
            if count > self._max_size:
                keep = int(self._max_size * 0.9)
                conn.execute(
                    "DELETE FROM dedup_entries WHERE ticket_id IN ("
                    "  SELECT ticket_id FROM dedup_entries ORDER BY created_at ASC LIMIT ?"
                    ")",
                    (count - keep,),
                )


# ── Factory ───────────────────────────────────────────────────────────────────

def create_dedup_store(settings: Settings) -> DedupStore:
    if settings.dedup_backend == "memory":
        return InMemoryDedupStore(settings)
    return SQLiteDedupStore(settings)
