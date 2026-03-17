# Support Ticket Processor

An AI-powered workflow that takes a raw customer support ticket and — in a single LLM call — classifies it, extracts structured fields, drafts a professional response, and routes it to the right team.

## Features

- **Classification** — category (billing, technical, account, general) + severity (critical → low)
- **Field extraction** — product, user ID, error codes, reproduction steps, environment, invoice numbers
- **Response drafting** — professional first-response email ready to send
- **Routing** — maps classification to your team/queue via a config file you control
- **Deduplication** — detects near-duplicate tickets using local embeddings (no extra API call)
- **Human review queue** — automatically holds critical or low-confidence tickets for manual review
- **Batch processing** — process a CSV or JSON file of tickets in parallel
- **REST API** — FastAPI server with full Swagger docs at `/docs`
- **CLI** — terminal interface with color-coded output

## Requirements

- Python 3.11+
- A Google AI Studio API key (free at [aistudio.google.com](https://aistudio.google.com))

## Installation

```bash
# Clone or download the project, then:
cd support-ticket-processor

# Install dependencies
pip install -e ".[dev]"

# Set up environment
cp .env.example .env
# Edit .env and add your GOOGLE_API_KEY
```

## Configuration

### 1. API Key
Add your Google AI Studio key to `.env`:
```bash
GOOGLE_API_KEY=your_key_here
```

### 2. Routing Rules
Edit `config/routing.yaml` to replace the placeholder team/queue names with your real identifiers (Zendesk queue IDs, Jira project keys, Slack channels, etc.):

```yaml
rules:
  - category: billing
    severity: critical
    team: "your-real-team-name"   # ← replace this
    queue: "your-real-queue-id"   # ← replace this
    priority: 100
```

## Usage

### CLI

```bash
# Process a single ticket
ticket-cli process \
  --subject "Cannot login after password reset" \
  --body "I reset my password but still get Invalid credentials. Account: ACC-1234." \
  --email "jane@example.com"

# Process a batch file (CSV or JSON)
ticket-cli batch tickets.csv --output results.json

# Inspect the human review queue
ticket-cli queue list
ticket-cli queue count
ticket-cli queue remove --id "ticket-001"
```

### API Server

```bash
uvicorn ticket_processor.main:app --reload
```

Then open [http://localhost:8000/docs](http://localhost:8000/docs) for the interactive Swagger UI.

**Key endpoints:**

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/v1/tickets/` | Process a single ticket |
| `POST` | `/api/v1/tickets/batch` | Process a list of tickets (max 100) |
| `POST` | `/api/v1/tickets/batch/file` | Upload a CSV or JSON file |
| `GET` | `/api/v1/review-queue/` | List tickets pending human review |
| `DELETE` | `/api/v1/review-queue/{id}` | Remove a reviewed ticket |
| `GET` | `/api/v1/health` | Health check |

**Example request:**
```bash
curl -X POST http://localhost:8000/api/v1/tickets/ \
  -H "Content-Type: application/json" \
  -d '{
    "ticket": {
      "subject": "Charged twice this month",
      "body": "I see two $99 charges on my card for invoice INV-2024-441.",
      "customer_email": "user@example.com"
    }
  }'
```

### Batch File Formats

**CSV** (columns: `subject`, `body`, `customer_email` required; `ticket_id`, `submitted_at`, `attachments` optional):
```
subject,body,customer_email
Cannot login,Password reset not working,user@example.com
API returning 500,All requests fail with 500 error,dev@example.com
```

**JSON array:**
```json
[
  {"subject": "Cannot login", "body": "...", "customer_email": "user@example.com"},
  {"subject": "API errors",   "body": "...", "customer_email": "dev@example.com"}
]
```

## How It Works

```
Ticket in
   │
   ▼
Single LLM call (Gemini) → category, severity, confidence,
                            extracted fields, response draft
   │
   ▼
Deduplication → embedding similarity check against past tickets
   │
   ▼
Routing → match category + severity against routing.yaml rules
   │
   ▼
Review check → flag if critical OR confidence < 0.70
   │
   ▼
ProcessedTicket returned (+ stored in dedup DB)
```

## Configuration Reference

All settings can be overridden in `.env`:

| Variable | Default | Description |
|----------|---------|-------------|
| `GOOGLE_API_KEY` | — | **Required.** From aistudio.google.com |
| `GOOGLE_MODEL` | `gemini-2.0-flash` | Gemini model to use |
| `CONFIDENCE_THRESHOLD` | `0.70` | Below this → human review queue |
| `DEDUP_SIMILARITY_THRESHOLD` | `0.88` | Cosine similarity cutoff for dedup |
| `DEDUP_BACKEND` | `sqlite` | `sqlite` (persistent) or `memory` |
| `BATCH_MAX_WORKERS` | `4` | Parallel workers for batch processing |
| `API_PORT` | `8000` | Port for the API server |

## Running Tests

No API key needed — all LLM calls are mocked.

```bash
# Run all tests
pytest tests/ -v

# With coverage report
pytest tests/ -v --cov=ticket_processor
```

## Project Structure

```
src/ticket_processor/
├── config.py          # Settings (reads .env)
├── schemas.py         # All data models
├── prompts.py         # LLM prompt templates
├── llm_client.py      # Google Gemini API wrapper
├── classifier.py      # Main pipeline orchestrator
├── router.py          # Routing rules engine
├── dedup.py           # Embedding-based deduplication
├── review_queue.py    # Human review queue
├── batch.py           # Batch file processing
├── cli.py             # CLI (Typer + Rich)
├── main.py            # FastAPI app
└── api/
    ├── dependencies.py
    ├── routes_tickets.py
    └── routes_queue.py

config/routing.yaml    # Routing rules — edit this
tests/                 # 56 tests, all mocked
```
