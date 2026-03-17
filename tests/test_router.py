from __future__ import annotations

import pytest

from ticket_processor.router import RoutingEngine
from ticket_processor.schemas import LLMTicketAnalysis, TicketCategory, TicketSeverity


def _analysis(category: TicketCategory, severity: TicketSeverity, confidence: float = 0.9) -> LLMTicketAnalysis:
    from ticket_processor.schemas import ExtractedFields
    return LLMTicketAnalysis(
        category=category,
        severity=severity,
        confidence=confidence,
        confidence_reasoning="test",
        extracted_fields=ExtractedFields(),
        response_draft="Dear X, " + "a" * 50,
        summary="test summary",
    )


def test_critical_billing_routes_to_oncall(router):
    team, queue = router.route(_analysis(TicketCategory.BILLING, TicketSeverity.CRITICAL))
    assert team == "billing-oncall"
    assert queue == "p0-immediate"


def test_high_technical_routes_to_tier2(router):
    team, queue = router.route(_analysis(TicketCategory.TECHNICAL, TicketSeverity.HIGH))
    assert team == "engineering-tier2"
    assert queue == "p1-urgent"


def test_low_billing_routes_to_billing_team(router):
    team, queue = router.route(_analysis(TicketCategory.BILLING, TicketSeverity.LOW))
    assert team == "billing-team"
    assert queue == "p3-low"


def test_fallback_when_no_match(router):
    # general + medium has no specific rule in test config, falls through to catch-all
    team, queue = router.route(_analysis(TicketCategory.GENERAL, TicketSeverity.LOW))
    assert team == "general-support"


def test_higher_priority_rule_wins(router):
    # critical billing (priority 100) should win over catch-all billing (priority 20)
    team, _ = router.route(_analysis(TicketCategory.BILLING, TicketSeverity.CRITICAL))
    assert team == "billing-oncall"


def test_invalid_yaml_raises_on_load(tmp_path):
    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("rules:\n  - category: not_a_valid_category\n    team: x\n    queue: y\n")
    with pytest.raises(Exception):
        RoutingEngine(str(bad_yaml))


def test_reload_picks_up_changes(tmp_path):
    yaml_path = tmp_path / "routing.yaml"
    yaml_path.write_text(
        "version: '1.0'\nfallback:\n  team: 'default-team'\n  queue: 'default'\nrules: []\n"
    )
    engine = RoutingEngine(str(yaml_path))
    team, _ = engine.route(_analysis(TicketCategory.BILLING, TicketSeverity.LOW))
    assert team == "default-team"

    yaml_path.write_text(
        "version: '1.0'\nfallback:\n  team: 'new-team'\n  queue: 'new-queue'\nrules: []\n"
    )
    engine.reload()
    team, _ = engine.route(_analysis(TicketCategory.BILLING, TicketSeverity.LOW))
    assert team == "new-team"
