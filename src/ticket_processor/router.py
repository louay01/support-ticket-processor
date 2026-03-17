from __future__ import annotations

import yaml
from pydantic import BaseModel

from ticket_processor.schemas import LLMTicketAnalysis, TicketCategory, TicketSeverity


class RoutingRule(BaseModel):
    category: TicketCategory
    severity: TicketSeverity | None = None
    team: str
    queue: str
    priority: int = 0


class RoutingFallback(BaseModel):
    team: str
    queue: str


class RoutingEngine:
    def __init__(self, config_path: str) -> None:
        self._config_path = config_path
        self._rules: list[RoutingRule] = []
        self._fallback = RoutingFallback(team="general-support", queue="default")
        self.load()

    def load(self) -> None:
        with open(self._config_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)

        fallback_data = data.get("fallback", {})
        self._fallback = RoutingFallback(**fallback_data)

        rules = [RoutingRule(**r) for r in data.get("rules", [])]
        # Sort highest priority first; stable sort preserves order for equal priorities
        self._rules = sorted(rules, key=lambda r: r.priority, reverse=True)

    def reload(self) -> None:
        self.load()

    def route(self, analysis: LLMTicketAnalysis) -> tuple[str, str]:
        for rule in self._rules:
            if rule.category != analysis.category:
                continue
            if rule.severity is not None and rule.severity != analysis.severity:
                continue
            return rule.team, rule.queue
        return self._fallback.team, self._fallback.queue
