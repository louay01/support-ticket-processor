from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from ticket_processor.llm_client import LLMClient, LLMParseError
from ticket_processor.schemas import LLMTicketAnalysis, TicketInput


def _make_client(settings) -> LLMClient:
    client = LLMClient(settings)
    return client


def _valid_json(analysis: LLMTicketAnalysis) -> str:
    return analysis.model_dump_json()


def test_successful_parse(settings, sample_ticket, sample_analysis):
    client = _make_client(settings)
    with patch.object(client, "_call_api", return_value=_valid_json(sample_analysis)):
        result = client.analyze_ticket(sample_ticket)
    assert result.category == sample_analysis.category
    assert result.severity == sample_analysis.severity


def test_json_extraction_from_markdown_fences(settings, sample_ticket, sample_analysis):
    wrapped = f"```json\n{_valid_json(sample_analysis)}\n```"
    client = _make_client(settings)
    with patch.object(client, "_call_api", return_value=wrapped):
        result = client.analyze_ticket(sample_ticket)
    assert result.confidence == sample_analysis.confidence


def test_json_extraction_with_preamble(settings, sample_ticket, sample_analysis):
    with_preamble = f"Here is the analysis:\n{_valid_json(sample_analysis)}"
    client = _make_client(settings)
    with patch.object(client, "_call_api", return_value=with_preamble):
        result = client.analyze_ticket(sample_ticket)
    assert result.category == sample_analysis.category


def test_retry_on_invalid_json(settings, sample_ticket, sample_analysis):
    responses = ["not json at all", _valid_json(sample_analysis)]
    call_count = 0

    def fake_call(user):
        nonlocal call_count
        r = responses[min(call_count, len(responses) - 1)]
        call_count += 1
        return r

    client = _make_client(settings)
    with patch.object(client, "_call_api", side_effect=fake_call):
        result = client.analyze_ticket(sample_ticket)
    assert result.category == sample_analysis.category
    assert call_count == 2


def test_exhausted_retries_raises_llm_parse_error(settings, sample_ticket):
    client = _make_client(settings)
    with patch.object(client, "_call_api", return_value="bad data"):
        with pytest.raises(LLMParseError) as exc_info:
            client.analyze_ticket(sample_ticket)
    assert exc_info.value.attempt == settings.llm_max_retries


def test_retry_prompt_contains_error(settings, sample_ticket, sample_analysis):
    valid = _valid_json(sample_analysis)
    calls: list[tuple] = []

    def fake_call(user):
        calls.append((user,))
        if len(calls) == 1:
            return "bad"
        return valid

    client = _make_client(settings)
    with patch.object(client, "_call_api", side_effect=fake_call):
        client.analyze_ticket(sample_ticket)

    assert len(calls) == 2
    assert "RETRY" in calls[1][0]
