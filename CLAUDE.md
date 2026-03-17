# Support Ticket Processor

AI-powered support ticket workflow: classifies tickets, extracts fields, drafts responses, and routes to the right team — all in a single LLM call.

## Stack
- Python 3.11+ (currently running 3.13)
- FastAPI + uvicorn — REST API
- Google Gemini (`gemini-2.0-flash`) via `google-generativeai` SDK — LLM
- sentence-transformers (`all-MiniLM-L6-v2`) — local embeddings for dedup
- Pydantic v2 + pydantic-settings — schemas and config
- SQLite — dedup store persistence
- Typer + Rich — CLI
- pytest — all tests are fully mocked (no API key needed to run them)

## Project Structure
```
src/ticket_processor/
  config.py          — all settings via pydantic-settings, reads .env
  schemas.py         — ALL Pydantic models (shared by every module)
  prompts.py         — system + user prompt templates
  llm_client.py      — Google Gemini SDK wrapper, JSON extraction, retry logic
  classifier.py      — main pipeline orchestrator (wires all components)
  router.py          — routing rules engine, reads config/routing.yaml
  dedup.py           — embedding similarity store (InMemory + SQLite backends)
  review_queue.py    — human review queue, JSONL file, thread-safe
  batch.py           — CSV/JSON/JSONL batch processing
  cli.py             — Typer CLI with Rich output
  main.py            — FastAPI app factory + lifespan
  api/
    dependencies.py  — singleton init and FastAPI Depends providers
    routes_tickets.py — POST /api/v1/tickets/, /batch, /batch/file
    routes_queue.py   — GET/DELETE /api/v1/review-queue/

config/routing.yaml  — routing rules (edit this to match your real teams)
tests/               — 56 tests, all mocked, no API key required
data/                — runtime only (gitignored): review_queue.jsonl, dedup_store.db
```

## Pipeline Order (classifier.py)
1. `llm_client.analyze_ticket()` — single LLM call → LLMTicketAnalysis
2. `dedup_store.find_similar()` — embedding similarity check
3. `router.route()` — match category+severity against routing.yaml rules
4. `_determine_review()` — flag if critical severity OR confidence < threshold
5. `review_queue.enqueue()` — if flagged
6. `dedup_store.add()` — if not a duplicate

## Key Design Decisions
- **Single LLM call per ticket** — classification, extraction, draft, and summary all returned in one JSON response. No chained calls.
- **Retry with error feedback** — on malformed JSON, the exact validation error is appended to the next prompt so the model self-corrects (up to 3 retries).
- **Dedup scoped by category** — only compares tickets within the same category to prevent false positives across unrelated topics.
- **Routing is config-driven** — rules live in routing.yaml, no code changes needed to adjust team assignments.

## Environment Variables
```bash
GOOGLE_API_KEY=        # required to run the API/CLI (not needed for tests)
GOOGLE_MODEL=gemini-2.0-flash
CONFIDENCE_THRESHOLD=0.70
DEDUP_SIMILARITY_THRESHOLD=0.88
DEDUP_BACKEND=sqlite   # or memory
ROUTING_CONFIG_PATH=config/routing.yaml
```

## Common Commands
```bash
# Install
pip install -e ".[dev]"

# Run tests (no API key needed)
pytest tests/ -v

# Run tests with coverage
pytest tests/ -v --cov=ticket_processor

# Start API server
uvicorn ticket_processor.main:app --reload

# CLI — process a single ticket
ticket-cli process --subject "..." --body "..." --email "user@example.com"

# CLI — batch process a file
ticket-cli batch tickets.csv --output results.json

# CLI — inspect review queue
ticket-cli queue list
```

## API Endpoints
```
POST   /api/v1/tickets/            — process single ticket
POST   /api/v1/tickets/batch       — process list of tickets (max 100)
POST   /api/v1/tickets/batch/file  — upload CSV or JSON file
GET    /api/v1/review-queue/       — list items pending human review
GET    /api/v1/review-queue/count  — count of queued items
DELETE /api/v1/review-queue/{id}   — remove a reviewed item
GET    /api/v1/health              — health check
```

## What Needs Customization Before Production Use
1. **`config/routing.yaml`** — replace placeholder team/queue names with real identifiers (Zendesk queue IDs, Jira project keys, Slack channels, etc.)
2. **`.env`** — add `GOOGLE_API_KEY` (get from https://aistudio.google.com)
3. **Integration layer** — `classifier.py` returns `assigned_team` and `assigned_queue` as strings. Wiring those to an actual ticketing system (webhook, Zendesk API, Jira SDK, etc.) is the next step.

## Known Issues / Future Work
- Dedup store does a linear scan — fine up to ~10k tickets, swap to ChromaDB for higher volume
- Review queue uses JSONL — consider SQLite with status tracking for production
