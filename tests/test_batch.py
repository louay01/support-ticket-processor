from __future__ import annotations

import json

import pytest

from ticket_processor.batch import BatchProcessor
from ticket_processor.schemas import BatchOptions, TicketInput


@pytest.fixture
def batch_processor(classifier, settings):
    return BatchProcessor(classifier, settings)


def test_process_batch_all_succeed(batch_processor):
    tickets = [
        TicketInput(subject=f"Issue {i}", body="Body text here.", customer_email=f"u{i}@x.com")
        for i in range(3)
    ]
    result = batch_processor.process_batch(tickets, BatchOptions())
    assert result.total == 3
    assert result.succeeded == 3
    assert result.failed == 0


def test_load_csv(batch_processor, tmp_path):
    csv_path = tmp_path / "tickets.csv"
    csv_path.write_text(
        "ticket_id,subject,body,customer_email\n"
        "t1,Subject one,Body one,one@example.com\n"
        "t2,Subject two,Body two,two@example.com\n"
    )
    result = batch_processor.process_file(str(csv_path), BatchOptions())
    assert result.total == 2
    assert result.succeeded == 2


def test_csv_missing_required_column(batch_processor, tmp_path):
    csv_path = tmp_path / "bad.csv"
    csv_path.write_text("ticket_id,subject\nt1,S\n")
    with pytest.raises(ValueError, match="body"):
        batch_processor.process_file(str(csv_path), BatchOptions())


def test_load_json_array(batch_processor, tmp_path):
    data = [
        {"subject": "S1", "body": "B1", "customer_email": "a@b.com"},
        {"subject": "S2", "body": "B2", "customer_email": "c@d.com"},
    ]
    json_path = tmp_path / "tickets.json"
    json_path.write_text(json.dumps(data))
    result = batch_processor.process_file(str(json_path), BatchOptions())
    assert result.total == 2


def test_load_jsonl(batch_processor, tmp_path):
    lines = [
        json.dumps({"subject": "S1", "body": "B1", "customer_email": "a@b.com"}),
        json.dumps({"subject": "S2", "body": "B2", "customer_email": "c@d.com"}),
    ]
    jsonl_path = tmp_path / "tickets.jsonl"
    jsonl_path.write_text("\n".join(lines))
    result = batch_processor.process_file(str(jsonl_path), BatchOptions())
    assert result.total == 2


def test_unsupported_format_raises(batch_processor, tmp_path):
    f = tmp_path / "tickets.xml"
    f.write_text("<xml/>")
    with pytest.raises(ValueError, match="Unsupported"):
        batch_processor.process_file(str(f), BatchOptions())


def test_partial_failures_collected(batch_processor, mock_llm):
    from ticket_processor.llm_client import LLMParseError

    call_count = 0
    original_return = mock_llm.analyze_ticket.return_value

    def side_effect(ticket):
        nonlocal call_count
        call_count += 1
        if call_count == 2:
            raise LLMParseError("fail", "", 3)
        return original_return

    mock_llm.analyze_ticket.side_effect = side_effect

    tickets = [
        TicketInput(subject=f"S{i}", body="B", customer_email=f"u{i}@x.com")
        for i in range(3)
    ]
    result = batch_processor.process_batch(tickets, BatchOptions(fail_fast=False))
    assert result.failed == 1
    assert result.succeeded == 2
